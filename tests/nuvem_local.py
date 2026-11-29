"""
NUVEM LOCAL — sobe as Lambdas reais na sua máquina, sem AWS.

Serve para você testar o fluxo INTEIRO hoje:

    ESP32 (ou simulador) → gateway → [nuvem local] → dashboard Flask

Endpoints (iguais aos da AWS):
    POST /ingest
    GET  /api/dashboard, /api/previsao, /api/relatorio, /api/alertas,
         /api/telemetria/ultima, /api/telemetria/serie, /api/fazendas
    POST /api/predict
    GET  /_dump          (extra: mostra o "DynamoDB" em memória)

Como usar (4 terminais):
    1) python tests/nuvem_local.py                       # porta 9000
    2) cd gateway && AWS_INGEST_URL=http://localhost:9000/ingest python gateway.py
    3) cd gateway && python simulador_esp32.py --url http://localhost:8080/ingest
    4) cd dash_fazenda_sompo && API_BASE=http://localhost:9000 \
         SERVICE_EMAIL=admin@sompo.com.br SERVICE_PASSWORD=Sompo@2026 python app.py

Abra http://localhost:5000 → a aba "Previsão de Sinistros" mostra o selo
"tempo real" e os scores calculados a partir do que o simulador está mandando.

Sem RDS: o db.py levanta DBIndisponivel e as Lambdas caem para o DynamoDB,
exatamente como fariam na AWS.
"""
import json
import os
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fake_aws
fake_aws.instalar()                       # tem que vir ANTES dos imports das Lambdas

os.environ.setdefault("TABELA", "sompo-local-telemetria")
os.environ.setdefault("INGEST_API_KEY", "troque-esta-chave")
os.environ.setdefault("ML_FUNCTION", "sompo-local-ml")
os.environ.setdefault("MODELO_JSON", os.path.join(RAIZ, "ml", "modelo_export.json"))
os.environ.setdefault("DB_HOST", "")      # vazio = sem RDS, cai para o Dynamo
# Login local igual ao do Learner Lab. Deixe JWT_SECRET vazio para testar sem
# autenticação:  JWT_SECRET= python tests/nuvem_local.py
os.environ.setdefault("JWT_SECRET", "segredo-local-so-para-desenvolvimento")
os.environ.setdefault("ADMIN_KEY", "admin-local")

# carrega os três handlers com nomes distintos (são três arquivos app.py)
import importlib.util


def carregar(nome, caminho):
    spec = importlib.util.spec_from_file_location(nome, caminho)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[nome] = mod
    sys.path.insert(0, os.path.dirname(caminho))
    spec.loader.exec_module(mod)
    return mod


ml = carregar("app_ml", os.path.join(RAIZ, "cloud", "lambda_ml", "app.py"))
autenticacao = carregar("app_auth", os.path.join(RAIZ, "cloud", "lambda_auth", "app.py"))
ingest = carregar("app_ingest", os.path.join(RAIZ, "cloud", "lambda_ingest", "app.py"))
api = carregar("app_api", os.path.join(RAIZ, "cloud", "lambda_api", "app.py"))

from flask import Flask, Response, request

app = Flask(__name__)


def evento(caminho):
    return {
        "requestContext": {"http": {"method": request.method, "path": caminho}},
        "rawPath": caminho,
        "headers": {k.lower(): v for k, v in request.headers.items()},
        "queryStringParameters": dict(request.args),
        "body": request.get_data(as_text=True) or None,
        "isBase64Encoded": False,
    }


def responder(r):
    return Response(r.get("body", ""), status=r.get("statusCode", 200),
                    headers=r.get("headers", {}))


@app.route("/ingest", methods=["POST", "OPTIONS"])
def rota_ingest():
    return responder(ingest.handler(evento("/ingest"), None))


@app.route("/auth/<path:resto>", methods=["GET", "POST", "OPTIONS"])
def rota_auth(resto):
    return responder(autenticacao.handler(evento("/auth/" + resto), None))


@app.route("/api/<path:resto>", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
def rota_api(resto):
    return responder(api.handler(evento("/api/" + resto), None))


@app.route("/_dump")
def dump():
    tabela = fake_aws._RecursoDynamo._tabelas.get(os.environ["TABELA"])
    itens = tabela.itens if tabela else []
    return {"total": len(itens),
            "telemetria": sum(1 for i in itens if i.get("tipo_registro") == "TELEMETRIA"),
            "alertas": sum(1 for i in itens if i.get("tipo_registro") == "ALERTA"),
            "ultimos": json.loads(json.dumps(itens[-5:], default=str))}


def criar_usuario_padrao():
    """Cria admin@sompo.com.br / Sompo@2026 na primeira execução, para o
    login funcionar localmente igual funciona na AWS."""
    if not os.environ.get("JWT_SECRET"):
        return
    ev = {"requestContext": {"http": {"method": "POST", "path": "/auth/criar"}},
          "headers": {"x-admin-key": os.environ["ADMIN_KEY"]},
          "body": json.dumps({"email": "admin@sompo.com.br", "senha": "Sompo@2026",
                              "nome": "Administrador", "perfil": "ADMIN"})}
    r = autenticacao.handler(ev, None)
    if r["statusCode"] in (200, 201):
        print("   usuário: admin@sompo.com.br / Sompo@2026")


if __name__ == "__main__":
    porta = int(os.getenv("PORTA", "9000"))
    criar_usuario_padrao()
    print("=" * 66)
    print(" NUVEM LOCAL SOMPO — as Lambdas reais rodando sem AWS")
    print(f"   POST http://localhost:{porta}/ingest")
    print(f"   GET  http://localhost:{porta}/api/dashboard")
    print(f"   POST http://localhost:{porta}/auth/login")
    print(f"   GET  http://localhost:{porta}/_dump")
    print(f"   modelo: {os.environ['MODELO_JSON']}")
    print("=" * 66)
    app.run(host="0.0.0.0", port=porta, debug=False)
