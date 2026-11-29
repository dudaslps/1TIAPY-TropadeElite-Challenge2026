"""
Backend Flask do dashboard SOMPO — versão HÍBRIDA.

O que mudou em relação ao original:
  * As telas de PREVISÃO DE SINISTRO e RELATÓRIOS passam a ser alimentadas por
    dados REAIS que vieram do ESP32 (API da AWS). As demais telas continuam com
    dados prontos, como você pediu.
  * Se a nuvem estiver fora do ar (ou você ainda não subiu a AWS), tudo cai
    automaticamente para os dados de demonstração — o dashboard nunca quebra.
    O campo `origem` de cada resposta diz de onde o dado veio:
       "tempo_real" = ESP32/simulador   |   "demo" = dados prontos
  * O payload de /api/dashboard agora traz clima/previsão/tempo_resposta, que o
    static/script.js já esperava e o backend antigo não mandava (era por isso
    que o console dava "Cannot read properties of undefined").

Configuração — crie um arquivo .env ao lado deste app.py:
    API_BASE=https://xxxxxxxx.execute-api.us-east-1.amazonaws.com
    MODO_AUTH=proprio                 # Learner Lab (sem Cognito)
    SERVICE_EMAIL=admin@sompo.com.br
    SERVICE_PASSWORD=SuaSenha123
    # Na conta pessoal, troque para:
    #   MODO_AUTH=cognito
    #   COGNITO_REGION=us-east-1
    #   COGNITO_CLIENT_ID=xxxxxxxxxxxxx
Sem .env, ele roda 100% offline com os dados prontos.

    pip install -r requirements.txt
    python app.py            ->  http://localhost:5000
"""
import csv
import io
import json
import os
import time
from datetime import datetime, timedelta, timezone

import requests
from flask import Flask, Response, jsonify, render_template, request

import features
import modelo_portatil
from dados_demo import DEMO

try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass

API_BASE = os.getenv("API_BASE", "").rstrip("/")
MODO_AUTH = os.getenv("MODO_AUTH", "proprio")     # "proprio" | "cognito" | "nenhum"
COGNITO_REGION = os.getenv("COGNITO_REGION", "us-east-1")
COGNITO_CLIENT_ID = os.getenv("COGNITO_CLIENT_ID", "")
SERVICE_EMAIL = os.getenv("SERVICE_EMAIL", "")
SERVICE_PASSWORD = os.getenv("SERVICE_PASSWORD", "")
TIMEOUT = float(os.getenv("API_TIMEOUT", "6"))

app = Flask(__name__)

# O modelo do notebook, avaliado aqui em Python puro. É por isso que o modo
# offline não devolve "uma estimativa qualquer": devolve exatamente o mesmo
# número que a nuvem devolveria.
CAMINHO_MODELO = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                              "modelo_export.json")
try:
    MODELO = modelo_portatil.carregar(CAMINHO_MODELO)
    print(f"[modelo] {MODELO['versao']} carregado (AUC holdout {MODELO.get('auc_holdout')})")
except Exception as e:
    MODELO = None
    print("[modelo] não encontrado:", e)

# Fallback para o mapa nome -> id. O mapa de verdade vem do cadastro
# (ver mapa_fazendas()); este aqui só cobre o arranque e o modo offline.
FAZENDAS_FIXAS = {"Fazenda Tropa de Elite": 1, "Fazenda Sompo": 2,
                  "Fazenda Boa Vista": 2}

_token = {"valor": None, "expira": 0}


# ---------------------------------------------------------------------------
# Conversa com a nuvem
# ---------------------------------------------------------------------------
def token_servico():
    """Login de serviço: o Flask precisa de um token para falar com a API
    protegida. Suporta os dois modos — a Lambda sompo-auth (Learner Lab) e o
    Cognito (conta pessoal). O token vale horas; fica em memória."""
    if _token["valor"] and time.time() < _token["expira"]:
        return _token["valor"]

    if MODO_AUTH == "proprio":
        if not (API_BASE and SERVICE_EMAIL and SERVICE_PASSWORD):
            return None
        try:
            r = requests.post(f"{API_BASE}/auth/login", timeout=TIMEOUT,
                              json={"email": SERVICE_EMAIL, "senha": SERVICE_PASSWORD})
            r.raise_for_status()
            d = r.json()
            _token["valor"] = d["token"]
            _token["expira"] = time.time() + d.get("validade_segundos", 3600) - 120
            return _token["valor"]
        except Exception as e:
            print("[auth] falha no login de serviço:", e)
            return None

    if not (COGNITO_CLIENT_ID and SERVICE_EMAIL and SERVICE_PASSWORD):
        return None
    try:
        r = requests.post(
            f"https://cognito-idp.{COGNITO_REGION}.amazonaws.com/",
            headers={"Content-Type": "application/x-amz-json-1.1",
                     "X-Amz-Target": "AWSCognitoIdentityProviderService.InitiateAuth"},
            json={"AuthFlow": "USER_PASSWORD_AUTH", "ClientId": COGNITO_CLIENT_ID,
                  "AuthParameters": {"USERNAME": SERVICE_EMAIL,
                                     "PASSWORD": SERVICE_PASSWORD}},
            timeout=TIMEOUT)
        r.raise_for_status()
        res = r.json()["AuthenticationResult"]
        _token["valor"] = res["IdToken"]
        _token["expira"] = time.time() + res.get("ExpiresIn", 3600) - 120
        return _token["valor"]
    except Exception as e:
        print("[cognito] falha no login de serviço:", e)
        return None


def nuvem(caminho, params=None):
    """GET na API da AWS. Devolve None em qualquer falha — quem chama decide
    o que fazer (normalmente: usar os dados prontos)."""
    if not API_BASE:
        return None
    headers = {}
    t = token_servico()
    if t:
        headers["Authorization"] = t
    try:
        r = requests.get(f"{API_BASE}{caminho}", params=params or {},
                         headers=headers, timeout=TIMEOUT)
        if r.status_code == 401:
            _token["valor"] = None          # token venceu: força novo login
            return None
        r.raise_for_status()
        return r.json()
    except Exception as e:
        print(f"[nuvem] {caminho} indisponível: {e}")
        return None


def nuvem_escrita(metodo, caminho, corpo):
    """POST/PUT/DELETE na API da AWS. Devolve None em qualquer falha — quem
    chama cai para o arquivo local. Irmão do nuvem(), que só faz GET."""
    if not API_BASE:
        return None
    headers = {"Content-Type": "application/json"}
    t = token_servico()
    if t:
        headers["Authorization"] = t
    try:
        r = requests.request(metodo, f"{API_BASE}{caminho}", json=corpo,
                             headers=headers, timeout=TIMEOUT)
        if r.status_code == 401:
            _token["valor"] = None          # token venceu: força novo login
            return None
        if r.status_code >= 400:
            print(f"[nuvem] {metodo} {caminho} -> HTTP {r.status_code}: {r.text[:200]}")
            return None
        return r.json()
    except Exception as e:
        print(f"[nuvem] {metodo} {caminho} indisponível: {e}")
        return None


def fazenda_id_do_request():
    """Resolve o nome que o <select> manda para o id da fazenda. Consulta o
    cadastro atual, para que fazendas criadas na tela também funcionem."""
    # Quando o front envia o ID do option selecionado, ele é a referência
    # mais confiável. Isso evita que nomes/cadastros em cache mantenham os
    # dados da fazenda anterior após trocar o seletor.
    fid = request.args.get("fazenda_id")
    if fid:
        try:
            return int(fid)
        except (TypeError, ValueError):
            pass
    nome = request.args.get("fazenda", "")
    if not nome:
        return 1
    try:
        mapa = mapa_fazendas()
    except Exception:
        mapa = {}
    mapa = {**FAZENDAS_FIXAS, **mapa}
    return mapa.get(nome, int(request.args.get("fazenda_id", 1)))


def demo(fid):
    return json.loads(json.dumps(DEMO.get(str(fid), DEMO["1"])))


# ---------------------------------------------------------------------------
# Páginas
# ---------------------------------------------------------------------------
@app.route("/")
def index():
    return render_template("index.html")


@app.route("/login")
def login():
    """Tela de login servida pelo Flask. É a MESMA tela do site estático da AWS
    (web/login.html) — lá ela roda sem Python nenhum."""
    return render_template("login.html")


@app.post("/auth/<acao>")
def auth_proxy(acao):
    """Repassa o login para a Lambda sompo-auth.

    Existe só para a tela de login funcionar igual nos dois modos: servida
    pelo Flask (desenvolvimento) ou direto do S3 (produção). No S3 o
    navegador chama a API sem passar por aqui."""
    if acao not in ("login", "trocar-senha"):
        return jsonify({"erro": "rota não encontrada"}), 404
    if not API_BASE:
        return jsonify({"erro": "API_BASE não configurada — rodando offline. "
                                "Use o modo demonstração na tela de login."}), 503
    try:
        r = requests.post(f"{API_BASE}/auth/{acao}", json=request.get_json(silent=True) or {},
                          timeout=TIMEOUT)
        return Response(r.content, status=r.status_code, mimetype="application/json")
    except Exception as e:
        return jsonify({"erro": f"não foi possível falar com a API: {e}"}), 502


# ---------------------------------------------------------------------------
# Perfis
#
# Na nuvem o perfil vem assinado dentro do JWT, então o navegador não consegue
# mentir sobre ele — quem barra é a Lambda. Aqui no modo local NÃO existe
# camada de autenticação nenhuma, então isto é só coerência de comportamento:
# a tela se comporta igual nos dois modos. Não trate como segurança.
# ---------------------------------------------------------------------------
PERFIS_QUE_ESCREVEM_CADASTRO = ("ADMIN", "ANALISTA")


def perfil_do_request():
    return (request.headers.get("X-Perfil") or "ADMIN").strip().upper()


@app.before_request
def barrar_cadastro_por_perfil():
    if request.method not in ("POST", "PUT", "PATCH", "DELETE"):
        return None
    caminho = request.path or ""
    if "/api/fazendas" not in caminho and "/api/equipamentos" not in caminho:
        return None
    if perfil_do_request() in PERFIS_QUE_ESCREVEM_CADASTRO:
        return None
    return jsonify({"erro": "Seu perfil pode consultar o cadastro, mas não alterá-lo.",
                    "perfil": perfil_do_request()}), 403


@app.get("/api/config")
def api_config():
    """O front pergunta em que modo estamos, para mostrar o selo certo."""
    return jsonify({
        "modo": "nuvem" if API_BASE else "offline",
        "api_base": API_BASE or None,
        "modo_auth": MODO_AUTH,
        "autenticado": bool(token_servico()),
        "modelo": (MODELO or {}).get("versao"),
        "atualizado_em": datetime.now(timezone(timedelta(hours=-3))).isoformat(),
    })


# ---------------------------------------------------------------------------
# 1) DASHBOARD e telas gerais — dados prontos (com upgrade automático se a
#    nuvem estiver no ar)
# ---------------------------------------------------------------------------
@app.get("/api/dashboard")
def api_dashboard():
    fid = fazenda_id_do_request()
    dados = nuvem("/api/dashboard", {"fazenda_id": fid})
    if dados:
        return jsonify(dados)
    d = demo(fid)
    d["origem"] = "demo"
    d["fonte"] = "local"
    return jsonify(d)


@app.get("/api/lista-fazendas")
def api_lista_fazendas():
    itens, _ = lista_fazendas()
    return jsonify([f["nome"] for f in itens])


# ---------------------------------------------------------------------------
# 2) PREVISÃO DE SINISTROS — SEMPRE tenta tempo real (é o coração do projeto)
# ---------------------------------------------------------------------------
@app.get("/api/previsao")
def api_previsao():
    fid = fazenda_id_do_request()
    dados = nuvem("/api/previsao", {"fazenda_id": fid})
    if dados and dados.get("itens"):
        return jsonify(dados)

    # Sem nuvem: calcula o mesmo score com a regra local, em cima do demo.
    d = demo(fid)
    itens = []
    for t in d["tratores"]:
        # Inclinação e obstáculo entraram no modelo v2. Aqui, no modo demo,
        # eles não vêm de sensor nenhum: são valores fixos por trator, só
        # para a tela não ficar com dois fatores imputados antes de o ESP32
        # conectar. Determinísticos de propósito — o mesmo trator mostra
        # sempre o mesmo número, para ninguém achar que é leitura ao vivo.
        leitura = {
            "temperatura_c": d["resumo"]["temperatura_max"],
            "umidade_pct": d["resumo"]["umidade_solo"],
            "vibracao": min(1.0, t["velocidade"] / 20),
            "inclinacao_graus": [3, 6, 10, 16][t["id"] % 4],
            "obstaculo": t["id"] % 5 == 0,
        }
        entrada = features.derivar(leitura)
        p = score_local(entrada)
        itens.append({"device_id": f"DEMO-{t['id']:02d}", "trator": t["nome"],
                      "atualizado_em": int(time.time()), "features": entrada, **p})
    media = round(sum(i["score"] for i in itens) / len(itens)) if itens else 0
    return jsonify({"origem": "demo", "itens": sorted(itens, key=lambda x: -x["score"]),
                    "media_score": media,
                    "classe_geral": "ALTO" if media >= 70 else "MEDIO" if media >= 40 else "BAIXO",
                    "aviso": "Nuvem indisponível — exibindo estimativa local sobre dados de demonstração."})


@app.post("/api/predict")
def api_predict():
    """Permite testar o modelo com valores digitados na tela."""
    entrada = (request.get_json(silent=True) or {}).get("features", {})
    if "vibracao_magnitude" not in entrada or "indice_poeira" not in entrada:
        entrada = features.derivar(entrada)
    if API_BASE:
        try:
            headers = {"Content-Type": "application/json"}
            t = token_servico()
            if t:
                headers["Authorization"] = t
            r = requests.post(f"{API_BASE}/api/predict", json={"features": entrada},
                              headers=headers, timeout=TIMEOUT)
            if r.ok:
                return jsonify(r.json())
        except Exception as e:
            print("[predict] nuvem indisponível:", e)
    return jsonify(score_local(entrada))


def score_local(entrada):
    """Avalia o modelo do notebook localmente (mesma matemática da Lambda)."""
    if MODELO:
        return {**modelo_portatil.prever(MODELO, entrada), "origem": "flask-local"}
    return {"probabilidade_sinistro": 0, "score": 0, "classe": "BAIXO",
            "modelo": "indisponivel", "origem": "flask", "fatores": [],
            "recomendacao": "modelo_export.json não encontrado — rode "
                            "python ml/reproduzir_modelo_colab.py"}


# ---------------------------------------------------------------------------
# 3) RELATÓRIOS — também alimentados por dados reais
# ---------------------------------------------------------------------------
@app.get("/api/relatorio")
def api_relatorio():
    fid = fazenda_id_do_request()
    dias = int(request.args.get("dias", 30))
    dados = nuvem("/api/relatorio", {"fazenda_id": fid, "dias": dias})
    if not dados:
        d = demo(fid)
        dados = {"fazenda_id": fid, "dias": dias, "origem": "demo",
                 "gerado_em": datetime.now(timezone(timedelta(hours=-3))).isoformat(),
                 "sinistros": [], "apolices": [],
                 "alertas_recentes": d["alertas"],
                 "telemetria_24h": {"leituras": 0, "devices": 0,
                                    "temperatura_media": d["resumo"]["temperatura_media"],
                                    "temperatura_max": d["resumo"]["temperatura_max"],
                                    "inclinacao_max": None,
                                    "eventos_inclinacao_critica": 0},
                 "aviso": "Nuvem indisponível — relatório gerado com dados de demonstração."}
    dados["fazenda"] = demo(fid)["fazenda"]
    return jsonify(dados)


@app.get("/api/relatorio.csv")
def api_relatorio_csv():
    fid = fazenda_id_do_request()
    dados = json.loads(api_relatorio().get_data())
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["RELATÓRIO SOMPO", dados.get("fazenda", "")])
    w.writerow(["Gerado em", dados.get("gerado_em", "")])
    w.writerow(["Origem dos dados", dados.get("origem", "")])
    w.writerow([])
    t = dados.get("telemetria_24h") or {}
    w.writerow(["TELEMETRIA (24h)"])
    w.writerow(["Leituras recebidas", t.get("leituras")])
    w.writerow(["Dispositivos ativos", t.get("devices")])
    w.writerow(["Temperatura média (°C)", t.get("temperatura_media")])
    w.writerow(["Temperatura máxima (°C)", t.get("temperatura_max")])
    w.writerow(["Inclinação máxima (°)", t.get("inclinacao_max")])
    w.writerow(["Eventos de inclinação crítica", t.get("eventos_inclinacao_critica")])
    w.writerow([])
    w.writerow(["ALERTAS"])
    w.writerow(["Hora", "Tipo", "Nível", "Descrição", "Dispositivo"])
    for a in dados.get("alertas_recentes", []):
        w.writerow([a.get("hora"), a.get("tipo"), a.get("nivel"),
                    a.get("descricao"), a.get("device_id", "")])
    w.writerow([])
    w.writerow(["SINISTROS"])
    w.writerow(["Número", "Tipo", "Status", "Ocorrido em", "Estimado", "Indenizado", "Equipamento"])
    for s in dados.get("sinistros", []):
        w.writerow([s.get("numero"), s.get("tipo"), s.get("status"), s.get("ocorrido_em"),
                    s.get("valor_estimado"), s.get("valor_indenizado"), s.get("equipamento")])

    nome = f"relatorio_sompo_{datetime.now():%Y%m%d_%H%M}.csv"
    return Response("﻿" + buf.getvalue(), mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{nome}"'})


# ---------------------------------------------------------------------------
# 4) Telemetria bruta (para depuração e para a tela de Monitoramento)
# ---------------------------------------------------------------------------
@app.get("/api/telemetria/ultima")
def api_ultima():
    d = nuvem("/api/telemetria/ultima", {"device_id": request.args.get("device_id", "ESP32-TE-01")})
    return jsonify(d or {"aviso": "sem dados — a nuvem não respondeu"})


@app.get("/api/telemetria/serie")
def api_serie():
    d = nuvem("/api/telemetria/serie", {"device_id": request.args.get("device_id", "ESP32-TE-01"),
                                        "horas": request.args.get("horas", 6)})
    return jsonify(d or [])


@app.get("/api/alertas")
def api_alertas():
    fid = fazenda_id_do_request()
    d = nuvem("/api/alertas", {"fazenda_id": fid})
    return jsonify(d if d is not None else demo(fid)["alertas"])


# ---------------------------------------------------------------------------
# Cadastro de fazendas
#
# Três camadas, igual ao resto do projeto:
#   1. a nuvem (Lambda sompo-api), que grava no RDS ou no DynamoDB
#   2. um arquivo JSON local (fazendas_local.json), quando não há nuvem
#   3. as duas fazendas de demonstração, quando não há nem arquivo
# Assim a tela de cadastro é funcional mesmo com o Learner Lab desligado.
# ---------------------------------------------------------------------------
ARQ_FAZENDAS = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "fazendas_local.json")

FAZENDAS_DEMO = [
    {"fazenda_id": 1, "nome": "Fazenda Tropa de Elite", "cidade": "Sorriso",
     "uf": "MT", "cultura": "Soja", "area_total_ha": 1250.0,
     "area_monit_ha": 980.0, "latitude": -12.5453, "longitude": -55.7111},
    {"fazenda_id": 2, "nome": "Fazenda Sompo", "cidade": "Rio Verde",
     "uf": "GO", "cultura": "Milho", "area_total_ha": 860.0,
     "area_monit_ha": 640.0, "latitude": -17.7972, "longitude": -50.9189},
]


def _ler_fazendas_local():
    try:
        with open(ARQ_FAZENDAS, encoding="utf-8") as f:
            dados = json.load(f)
        if isinstance(dados, list) and dados:
            return dados
    except FileNotFoundError:
        pass
    except Exception as e:
        print("[fazendas] arquivo local ilegível, recriando:", e)
    return [dict(f) for f in FAZENDAS_DEMO]


def _gravar_fazendas_local(lista):
    tmp = ARQ_FAZENDAS + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(lista, f, ensure_ascii=False, indent=2)
    os.replace(tmp, ARQ_FAZENDAS)      # troca atômica: nunca deixa meio arquivo


def _validar_fazenda(corpo):
    nome = (corpo.get("nome") or "").strip()
    if not nome:
        raise ValueError("o nome da fazenda é obrigatório")

    def num(campo, padrao=None):
        v = corpo.get(campo)
        if v is None or v == "":
            return padrao
        try:
            return float(v)
        except (TypeError, ValueError):
            raise ValueError(f"{campo} precisa ser um número")

    return {
        "nome": nome[:120],
        "cidade": (corpo.get("cidade") or "").strip()[:100] or None,
        "uf": (corpo.get("uf") or "").strip().upper()[:2] or None,
        "cultura": (corpo.get("cultura") or "").strip()[:60] or None,
        "area_total_ha": num("area_total_ha", 0.0),
        "area_monit_ha": num("area_monit_ha", 0.0),
        "latitude": num("latitude"),
        "longitude": num("longitude"),
    }


def lista_fazendas():
    """Devolve (itens, origem). Nunca levanta exceção."""
    dados = nuvem("/api/fazendas")
    if isinstance(dados, list) and dados:
        return dados, "nuvem"
    return _ler_fazendas_local(), "local"


def mapa_fazendas():
    """nome -> fazenda_id, sempre atualizado. Substitui o dicionário fixo."""
    itens, _ = lista_fazendas()
    return {f["nome"]: int(f.get("fazenda_id") or 1) for f in itens if f.get("nome")}


@app.get("/api/fazendas")
def api_fazendas_listar():
    itens, origem = lista_fazendas()
    return jsonify({"itens": itens, "origem": origem})


@app.post("/api/fazendas")
def api_fazendas_criar():
    corpo = request.get_json(silent=True) or {}
    try:
        d = _validar_fazenda(corpo)
    except ValueError as e:
        return jsonify({"erro": str(e)}), 400

    r = nuvem_escrita("POST", "/api/fazendas", d)
    if r is not None:
        return jsonify(r), 201

    itens = _ler_fazendas_local()
    if any((f.get("nome") or "").lower() == d["nome"].lower() for f in itens):
        return jsonify({"erro": "já existe uma fazenda com esse nome"}), 409
    d["fazenda_id"] = max([int(f.get("fazenda_id") or 0) for f in itens] + [2]) + 1
    itens.append(d)
    _gravar_fazendas_local(itens)
    return jsonify({"ok": True, "origem": "local", "fazenda": d}), 201


@app.put("/api/fazendas/<int:fid>")
def api_fazendas_atualizar(fid):
    corpo = request.get_json(silent=True) or {}
    try:
        d = _validar_fazenda(corpo)
    except ValueError as e:
        return jsonify({"erro": str(e)}), 400
    d["fazenda_id"] = fid

    r = nuvem_escrita("PUT", f"/api/fazendas/{fid}", d)
    if r is not None:
        return jsonify(r)

    itens = _ler_fazendas_local()
    for i, f in enumerate(itens):
        if int(f.get("fazenda_id") or 0) == fid:
            itens[i] = d
            _gravar_fazendas_local(itens)
            return jsonify({"ok": True, "origem": "local", "fazenda": d})
    return jsonify({"erro": "fazenda não encontrada"}), 404


@app.delete("/api/fazendas/<int:fid>")
def api_fazendas_remover(fid):
    if fid in (1, 2):
        return jsonify({"erro": "as fazendas 1 e 2 são usadas na demonstração "
                                "e não podem ser removidas"}), 400

    r = nuvem_escrita("DELETE", f"/api/fazendas/{fid}", None)
    if r is not None:
        return jsonify(r)

    itens = _ler_fazendas_local()
    restantes = [f for f in itens if int(f.get("fazenda_id") or 0) != fid]
    if len(restantes) == len(itens):
        return jsonify({"erro": "fazenda não encontrada"}), 404
    _gravar_fazendas_local(restantes)
    return jsonify({"ok": True, "origem": "local", "fazenda_id": fid})


# ---------------------------------------------------------------------------
# Cadastro de equipamentos (tratores, colheitadeiras...)
#
# Mesmas três camadas do cadastro de fazendas. Este cadastro é SEPARADO da
# lista operacional que aparece na aba Tratores: aquela vem da telemetria e
# continua intocada. Cadastrar um equipamento não altera KPI, mapa nem
# dashboard — é registro patrimonial, como uma seguradora faria.
# ---------------------------------------------------------------------------
ARQ_EQUIPAMENTOS = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "equipamentos_local.json")

STATUS_EQUIP = ("Em operação", "Parado", "Manutenção", "Inativo")


def _ler_equipamentos_local():
    try:
        with open(ARQ_EQUIPAMENTOS, encoding="utf-8") as f:
            dados = json.load(f)
        if isinstance(dados, list):
            return dados
    except FileNotFoundError:
        pass
    except Exception as e:
        print("[equipamentos] arquivo local ilegível, recriando:", e)
    return []


def _gravar_equipamentos_local(lista):
    tmp = ARQ_EQUIPAMENTOS + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(lista, f, ensure_ascii=False, indent=2)
    os.replace(tmp, ARQ_EQUIPAMENTOS)


def _validar_equipamento(corpo):
    codigo = (corpo.get("codigo") or "").strip()
    if not codigo:
        raise ValueError("o código do equipamento é obrigatório")

    def num(campo, padrao=None):
        v = corpo.get(campo)
        if v is None or v == "":
            return padrao
        try:
            return float(v)
        except (TypeError, ValueError):
            raise ValueError(f"{campo} precisa ser um número")

    status = (corpo.get("status") or "Parado").strip()
    if status not in STATUS_EQUIP:
        raise ValueError("status inválido — use: " + ", ".join(STATUS_EQUIP))

    ano = corpo.get("ano_fabricacao")
    if ano not in (None, ""):
        try:
            ano = int(ano)
        except (TypeError, ValueError):
            raise ValueError("ano de fabricação precisa ser um número")
        if ano < 1950 or ano > 2100:
            raise ValueError("ano de fabricação fora do intervalo esperado")
    else:
        ano = None

    return {
        "fazenda_id": int(corpo.get("fazenda_id") or 1),
        "codigo": codigo[:30],
        "tipo": (corpo.get("tipo") or "Trator").strip()[:40],
        "marca": (corpo.get("marca") or "").strip()[:60] or None,
        "modelo": (corpo.get("modelo") or "").strip()[:60] or None,
        "ano_fabricacao": ano,
        "chassi": (corpo.get("chassi") or "").strip()[:40] or None,
        "valor_segurado": num("valor_segurado"),
        "horimetro": num("horimetro", 0.0),
        "status": status,
    }


@app.get("/api/equipamentos")
def api_equipamentos_listar():
    fid = request.args.get("fazenda_id") or fazenda_id_do_request()
    dados = nuvem("/api/equipamentos", {"fazenda_id": fid})
    if isinstance(dados, list):
        return jsonify({"itens": dados, "origem": "nuvem"})
    itens = [e for e in _ler_equipamentos_local()
             if int(e.get("fazenda_id") or 1) == int(fid)]
    return jsonify({"itens": itens, "origem": "local"})


@app.post("/api/equipamentos")
def api_equipamentos_criar():
    corpo = request.get_json(silent=True) or {}
    try:
        d = _validar_equipamento(corpo)
    except ValueError as e:
        return jsonify({"erro": str(e)}), 400

    r = nuvem_escrita("POST", "/api/equipamentos", d)
    if r is not None:
        return jsonify(r), 201

    itens = _ler_equipamentos_local()
    if any((e.get("codigo") or "").lower() == d["codigo"].lower() for e in itens):
        return jsonify({"erro": f"já existe um equipamento com o código "
                                f"{d['codigo']}"}), 409
    d["equipamento_id"] = max([int(e.get("equipamento_id") or 0)
                               for e in itens] + [100]) + 1
    itens.append(d)
    _gravar_equipamentos_local(itens)
    return jsonify({"ok": True, "origem": "local", "equipamento": d}), 201


@app.put("/api/equipamentos/<int:eid>")
def api_equipamentos_atualizar(eid):
    corpo = request.get_json(silent=True) or {}
    try:
        d = _validar_equipamento(corpo)
    except ValueError as e:
        return jsonify({"erro": str(e)}), 400
    d["equipamento_id"] = eid

    r = nuvem_escrita("PUT", f"/api/equipamentos/{eid}", d)
    if r is not None:
        return jsonify(r)

    itens = _ler_equipamentos_local()
    for i, e in enumerate(itens):
        if int(e.get("equipamento_id") or 0) == eid:
            itens[i] = d
            _gravar_equipamentos_local(itens)
            return jsonify({"ok": True, "origem": "local", "equipamento": d})
    return jsonify({"erro": "equipamento não encontrado"}), 404


@app.delete("/api/equipamentos/<int:eid>")
def api_equipamentos_remover(eid):
    r = nuvem_escrita("DELETE", f"/api/equipamentos/{eid}", None)
    if r is not None:
        return jsonify(r)

    itens = _ler_equipamentos_local()
    restantes = [e for e in itens if int(e.get("equipamento_id") or 0) != eid]
    if len(restantes) == len(itens):
        return jsonify({"erro": "equipamento não encontrado"}), 404
    _gravar_equipamentos_local(restantes)
    return jsonify({"ok": True, "origem": "local", "equipamento_id": eid})


if __name__ == "__main__":
    print(f"[flask] modo: {'NUVEM (' + API_BASE + ')' if API_BASE else 'OFFLINE (dados prontos)'}")
    if not API_BASE:
        print("[flask] AVISO: API_BASE vazia. O dashboard vai mostrar sempre "
              "'dados de demonstração'.\n"
              "        Use  python iniciar_local.py  na pasta do projeto, "
              "que ele configura isso sozinho.")
    # o recarregador automático duplica o processo e atrapalha o Ctrl+C quando
    # o app é iniciado pelo iniciar_local.py
    depurar = os.getenv("FLASK_DEBUG", "1") == "1"
    app.run(debug=depurar, use_reloader=depurar, port=int(os.getenv("PORT", "5000")))
