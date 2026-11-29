"""
Testes rápidos, sem AWS. Rode:  python tests/test_fluxo.py

1. As regras de alerta do gateway e da Lambda dão o MESMO resultado
   (elas são duplicadas de propósito; este teste impede que divirjam).
2. A normalização aceita payload torto do ESP (DHT mudo, ts ausente, etc.).
3. O modelo exportado é o do notebook e responde de forma monotônica.
4. O ingest grava, alerta e chama o modelo.
5. O login próprio (Learner Lab) emite e valida token, e rejeita adulteração.
"""
import importlib.util
import json
import os
import sys
import time

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_aws
fake_aws.instalar()

os.environ.setdefault("TABELA", "t")
os.environ.setdefault("MODELO_JSON", os.path.join(RAIZ, "ml", "modelo_export.json"))
os.environ.setdefault("ML_FUNCTION", "sompo-ml-local")
os.environ.setdefault("JWT_SECRET", "segredo-de-teste-com-tamanho-ok")
os.environ.setdefault("ADMIN_KEY", "admin-teste")


def carregar(nome, caminho):
    spec = importlib.util.spec_from_file_location(nome, caminho)
    m = importlib.util.module_from_spec(spec)
    sys.modules[nome] = m
    sys.path.insert(0, os.path.dirname(caminho))
    spec.loader.exec_module(m)
    return m


sys.path.insert(0, os.path.join(RAIZ, "gateway"))
gw = carregar("gw", os.path.join(RAIZ, "gateway", "gateway.py"))
ml = carregar("app_ml", os.path.join(RAIZ, "cloud", "lambda_ml", "app.py"))
ing = carregar("app_ingest", os.path.join(RAIZ, "cloud", "lambda_ingest", "app.py"))
aut = carregar("app_auth", os.path.join(RAIZ, "cloud", "lambda_auth", "app.py"))
feat = carregar("features_mod", os.path.join(RAIZ, "cloud", "lambda_ingest", "features.py"))

falhas = []


def checar(cond, msg):
    print(("  ok   " if cond else "  FALHA ") + msg)
    if not cond:
        falhas.append(msg)


print("\n1) Regras do gateway == regras da Lambda")
CENARIOS = [
    {"inclinacao_graus": 30, "temperatura_c": 30, "umidade_pct": 50},
    {"inclinacao_graus": 18, "temperatura_c": 40, "umidade_pct": 25},
    {"inclinacao_graus": 2, "temperatura_c": 22, "umidade_pct": 70, "obstaculo": True},
    {"inclinacao_graus": 0, "temperatura_c": 25, "umidade_pct": 55, "botao_emergencia": True},
    {"inclinacao_graus": 5, "temperatura_c": 28, "umidade_pct": 60},
]
for c in CENARIOS:
    a = sorted(x["tipo"] for x in gw.avaliar_alertas({"leituras": c}))
    b = sorted(x["tipo"] for x in ing.regras.avaliar(c))
    checar(a == b, f"{c} -> {a}")

print("\n2) Normalização de payload torto")
bruto = {"device_id": "ESP32-TE-01", "leituras":
         {"temperatura_c": -1, "umidade_pct": -1, "vibracao": 0.6}}
n = ing.normalizar(bruto)
checar("temperatura_c" not in n["leituras"], "DHT mudo (-1) é descartado")
checar(abs(n["leituras"]["inclinacao_graus"] - 27.0) < 0.01, "inclinação derivada da vibração")
checar(n["ts"] >= int(time.time()) - 2, "ts ausente é carimbado pelo servidor")
checar(n["fazenda_id"] == 1 and n["trator_id"] == 1, "defaults de fazenda/trator")
g = gw.normalizar(bruto)
checar(g["leituras"] == n["leituras"], "gateway e Lambda normalizam igual")

print("\n3) Modelo de sinistro (6 features)")
def score(t, u, pot, incl=None, obst=None):
    leituras = {"temperatura_c": t, "umidade_pct": u, "vibracao": pot}
    if incl is not None:
        leituras["inclinacao_graus"] = incl
    if obst is not None:
        leituras["obstaculo"] = obst
    f = feat.derivar(leituras)
    r = json.loads(ml.handler({"body": json.dumps({"features": f})}, None)["body"])
    return r["score"], r["modelo"]

modelo_esperado = json.load(open(os.path.join(RAIZ, "ml", "modelo_export.json")))
bom, nome = score(26, 62, 0.05)
medio, _ = score(34, 38, 0.45)
ruim, _ = score(41, 18, 0.95)
print(f"  scores: bom={bom} medio={medio} ruim={ruim}  ({nome})")
checar(nome == modelo_esperado["versao"], f"modelo carregado é o esperado ({nome})")
checar(bom < medio < ruim, "monotonicidade do risco")
checar(0 <= bom <= 100 and 0 <= ruim <= 100, "score dentro de 0-100")
checar(len(modelo_esperado["features"]) == 6, "modelo usa as 6 features")
checar("inclinacao_graus" in modelo_esperado["features"]
       and "obstaculo_detectado" in modelo_esperado["features"],
       "inclinação e obstáculo são features do modelo")

print("\n3c) Inclinação e obstáculo movem o score (o que a v1 não fazia)")
plano, _ = score(24.1, 63.5, None, incl=2, obst=False)
meio, _ = score(24.1, 63.5, None, incl=25, obst=False)
ingreme, _ = score(24.1, 63.5, None, incl=45, obst=False)
com_obst, _ = score(24.1, 63.5, None, incl=2, obst=True)
print(f"  plano={plano} 25°={meio} 45°={ingreme} obstáculo={com_obst}")
checar(plano < meio < ingreme, "score cresce com a inclinação")
checar(com_obst > plano + 10, "obstáculo sozinho levanta o score")
checar(plano < 40, "bancada plana e parada fica BAIXO")
checar(meio >= 60, "25° (o ângulo da regra) já está na parte de cima do MÉDIO")
checar(ingreme >= 70, "45° é ALTO sem depender de mais nada")

print("\n3b) Derivações do firmware")
f = feat.derivar({"temperatura_c": 30, "umidade_pct": 40, "vibracao": 0.0})
checar(abs(f["vibracao_magnitude"] - 9.80665) < 1e-9, "pot em 0 = repouso (9,80665 m/s²)")
checar(abs(f["indice_poeira"] - 68.0) < 1e-9, "poeira = 120 - 1,3*40 = 68")
f = feat.derivar({"temperatura_c": 30, "umidade_pct": 95, "vibracao": 1.0})
checar(abs(f["vibracao_magnitude"] - 19.80665) < 1e-9, "pot no máximo = 19,81 m/s²")
checar(f["indice_poeira"] == 0.0, "poeira nunca fica negativa")
f = feat.derivar({"temperatura_c": 30, "umidade_pct": 40, "vibracao_magnitude": 15.2})
checar(f["vibracao_magnitude"] == 15.2, "MPU6050 (magnitude direta) tem prioridade sobre o pot")

print("\n4) Ingest grava e devolve alertas")
os.environ["INGEST_API_KEY"] = "k"
ing.API_KEY = "k"
ev = {"headers": {"x-api-key": "k"},
      "requestContext": {"http": {"method": "POST", "path": "/ingest"}},
      "body": json.dumps({"device_id": "ESP32-TE-09", "fazenda_id": 1, "trator_id": 9,
                          "leituras": {"temperatura_c": 41, "umidade_pct": 20,
                                       "vibracao": 0.9}})}
r = json.loads(ing.handler(ev, None)["body"])
checar(r["ok"] is True, "ingest respondeu ok")
checar(len(r["alertas"]) >= 2, f"alertas gerados: {[a['tipo'] for a in r['alertas']]}")
checar(r["risco"] and r["risco"]["score"] > 50, f"risco calculado: {r['risco']['score'] if r['risco'] else None}")

ev["headers"]["x-api-key"] = "errada"
checar(ing.handler(ev, None)["statusCode"] == 401, "api key errada é rejeitada")

print("\n5) Login próprio (o do Learner Lab, sem Cognito)")
ev_criar = {"requestContext": {"http": {"method": "POST", "path": "/auth/criar"}},
            "headers": {"x-admin-key": os.environ["ADMIN_KEY"]},
            "body": json.dumps({"email": "teste@sompo.com.br", "senha": "Sompo@2026",
                                "nome": "Teste", "perfil": "ANALISTA"})}
checar(aut.handler(ev_criar, None)["statusCode"] in (201, 409), "cria usuário")

ev_criar["headers"]["x-admin-key"] = "errada"
checar(aut.handler(ev_criar, None)["statusCode"] == 403, "admin key errada é rejeitada")

def logar(senha):
    ev = {"requestContext": {"http": {"method": "POST", "path": "/auth/login"}},
          "headers": {}, "body": json.dumps({"email": "teste@sompo.com.br", "senha": senha})}
    return aut.handler(ev, None)

r = logar("Sompo@2026")
checar(r["statusCode"] == 200, "login com senha certa")
token = json.loads(r["body"])["token"]
checar(logar("errada")["statusCode"] == 401, "login com senha errada")
checar(aut.auth.validar_token(token)["perfil"] == "ANALISTA", "token carrega o perfil")
try:
    aut.auth.validar_token(token[:-4] + "aaaa")
    checar(False, "token adulterado deveria ser rejeitado")
except ValueError:
    checar(True, "token adulterado é rejeitado")

print("\n" + ("TODOS OS TESTES PASSARAM" if not falhas else f"{len(falhas)} FALHA(S)"))
sys.exit(1 if falhas else 0)
