"""
Lambda sompo-api — tudo que o dashboard consome.

Rotas (HTTP API v2, atrás do authorizer JWT do Cognito):
  GET  /api/fazendas
  GET  /api/dashboard?fazenda_id=1
  GET  /api/telemetria/ultima?device_id=ESP32-TE-01
  GET  /api/telemetria/serie?device_id=...&horas=6
  GET  /api/alertas?fazenda_id=1
  GET  /api/previsao?fazenda_id=1          <- tela "Previsão de Sinistros"
  GET  /api/relatorio?fazenda_id=1&dias=30 <- base do relatório
  POST /api/predict                        <- repassa para a Lambda de ML

REGRA DE OURO DA RESILIÊNCIA
  Cada rota tenta, nesta ordem:
    1. RDS  (verdade histórica, agregações)
    2. DynamoDB (últimos minutos, sempre disponível)
    3. DEMO  (dados prontos do dicionário DEMO)
  e devolve `origem` dizendo de onde veio. O dashboard NUNCA fica em branco,
  e você consegue apresentar o projeto mesmo com o RDS desligado.
"""
import json
import os
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Key

import auth
import db
import features
import modelo_portatil
from demo import DEMO

TABELA = os.environ.get("TABELA", "sompo_telemetria")
ML_FUNCTION = os.environ.get("ML_FUNCTION", "").strip()
MODELO_JSON = os.environ.get("MODELO_JSON", "modelo_export.json")

# o mesmo modelo do notebook, carregado aqui também: se a Lambda de ML estiver
# fora do ar, a API continua devolvendo o NÚMERO CERTO, não uma regra inventada
try:
    _MODELO = modelo_portatil.carregar(MODELO_JSON)
except Exception as _e:                                    # pragma: no cover
    print("[ml] modelo local indisponível:", _e)
    _MODELO = None

_ddb = boto3.resource("dynamodb")
_tabela = _ddb.Table(TABELA)
_lambda = boto3.client("lambda")

# Modo de autenticação:
#   JWT_SECRET vazio  -> quem valida é o authorizer JWT do API Gateway (Cognito)
#   JWT_SECRET setado -> não há Cognito (Learner Lab): esta Lambda valida o
#                        token emitido pela sompo-auth
VALIDAR_AQUI = bool(os.environ.get("JWT_SECRET", "").strip())

CORS = {"Access-Control-Allow-Origin": "*",
        "Access-Control-Allow-Headers": "content-type,authorization",
        "Access-Control-Allow-Methods": "GET,POST,PUT,PATCH,DELETE,OPTIONS",
        "Content-Type": "application/json"}


def _json_default(o):
    """boto3 devolve Decimal. Sem isto, o JSON sai com numero entre aspas e o
    front quebra em (x).toFixed(...). Converte para int/float de verdade."""
    from decimal import Decimal
    if isinstance(o, Decimal):
        return int(o) if o == o.to_integral_value() else float(o)
    return str(o)


def _resp(status, corpo):
    return {"statusCode": status, "headers": CORS,
            "body": json.dumps(corpo, ensure_ascii=False, default=_json_default)}


def _num(v, padrao=0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return padrao


# ---------------------------------------------------------------- DynamoDB
def ultima_leitura(device_id):
    r = _tabela.query(KeyConditionExpression=Key("pk").eq(f"DEV#{device_id}")
                      & Key("sk").begins_with("TS#"),
                      ScanIndexForward=False, Limit=1)
    itens = r.get("Items") or []
    return itens[0] if itens else None


def serie(device_id, horas=6, limite=500):
    corte = int(time.time()) - horas * 3600
    r = _tabela.query(KeyConditionExpression=Key("pk").eq(f"DEV#{device_id}")
                      & Key("sk").gte(f"TS#{corte:012d}"),
                      ScanIndexForward=True, Limit=limite)
    return r.get("Items") or []


def leituras_da_fazenda(fazenda_id, horas=1):
    """GSI1 = todas as leituras de uma fazenda por tempo."""
    corte = int(time.time()) - horas * 3600
    r = _tabela.query(IndexName="gsi1",
                      KeyConditionExpression=Key("gsi1pk").eq(f"FAZ#{fazenda_id}")
                      & Key("gsi1sk").gte(f"TS#{corte:012d}"),
                      ScanIndexForward=False, Limit=300)
    return [i for i in (r.get("Items") or []) if i.get("tipo_registro") == "TELEMETRIA"]


def alertas_da_fazenda(fazenda_id, limite=20):
    r = _tabela.query(KeyConditionExpression=Key("pk").eq(f"ALERTA#{fazenda_id}")
                      & Key("sk").begins_with("TS#"),
                      ScanIndexForward=False, Limit=limite)
    saida = []
    for i in r.get("Items") or []:
        hora = datetime.fromtimestamp(int(i.get("ts", 0)), timezone(timedelta(hours=-3)))
        saida.append({"tipo": i.get("tipo"), "descricao": i.get("descricao"),
                      "nivel": i.get("nivel"), "hora": hora.strftime("%H:%M"),
                      "device_id": i.get("device_id")})
    return saida


# ---------------------------------------------------------------- Dashboard
def montar_dashboard(fazenda_id):
    fazenda_id = int(fazenda_id)
    base = json.loads(json.dumps(DEMO.get(str(fazenda_id), DEMO["1"])))   # cópia
    base["origem"] = "demo"

    # Fazenda cadastrada na tela mas sem bloco de demonstração próprio: usa o
    # bloco da fazenda 1 como forma, mas com o nome e a área REAIS do cadastro.
    # Sem isso, escolher uma fazenda nova no filtro mostrava o nome de outra.
    if str(fazenda_id) not in DEMO:
        try:
            cad = next((f for f in listar_fazendas()["itens"]
                        if int(f.get("fazenda_id") or 0) == fazenda_id), None)
            if cad:
                base["fazenda"] = cad.get("nome") or base.get("fazenda")
                if cad.get("area_monit_ha"):
                    base["resumo"]["area_monitorada"] = round(float(cad["area_monit_ha"]))
                if cad.get("area_total_ha"):
                    base["resumo"]["area_total"] = round(float(cad["area_total_ha"]))
        except Exception as e:
            print("[dashboard] cadastro indisponível:", e)

    # --- camada 1: RDS -----------------------------------------------------
    try:
        r = db.um("SELECT * FROM sompo.vw_resumo_fazenda WHERE fazenda_id=%s", (fazenda_id,))
        if r and r.get("ultima_leitura"):
            base["fazenda"] = r["fazenda"]
            base["resumo"].update({
                "tratores_ativos": int(r["tratores_ativos"] or 0),
                "tratores_total": int(r["tratores_total"] or 0),
                "temperatura_media": round(_num(r["temperatura_media"]), 1),
                "temperatura_max": round(_num(r["temperatura_max"]), 1),
                "temperatura_min": round(_num(r["temperatura_min"]), 1),
                "umidade_solo": round(_num(r["umidade_solo"])),
                "area_monitorada": round(_num(r["area_monitorada"])),
                "area_total": round(_num(r["area_total"])),
                "alertas_ativos": int(r["alertas_ativos"] or 0),
            })
            tratores = db.buscar("""
                SELECT e.equipamento_id AS id, e.codigo AS nome, e.status,
                       COALESCE(o.nome,'Não informado') AS operador,
                       ROUND(COALESCE(u.vibracao,0)*20,0) AS velocidade,
                       68 AS combustivel, 18.6 AS distancia, 24.3 AS area_trabalhada
                FROM sompo.equipamento e
                LEFT JOIN sompo.dispositivo d ON d.equipamento_id = e.equipamento_id
                LEFT JOIN sompo.vw_ultima_leitura u ON u.device_id = d.device_id
                LEFT JOIN sompo.operador o ON o.operador_id = 1
                WHERE e.fazenda_id = %s ORDER BY e.codigo""", (fazenda_id,))
            if tratores:
                base["tratores"] = tratores
            alertas = db.buscar("""
                SELECT tipo, descricao, nivel,
                       to_char(gerado_em AT TIME ZONE 'America/Sao_Paulo','HH24:MI') AS hora
                FROM sompo.alerta WHERE fazenda_id=%s AND resolvido_em IS NULL
                ORDER BY gerado_em DESC LIMIT 10""", (fazenda_id,))
            if alertas:
                base["alertas"] = alertas
            base["origem"] = "tempo_real"
            base["fonte"] = "rds"
            return base
    except db.DBIndisponivel:
        pass
    except Exception as e:
        print("[rds] indisponível, caindo para Dynamo:", e)

    # --- camada 2: DynamoDB ------------------------------------------------
    try:
        leituras = leituras_da_fazenda(fazenda_id, horas=2)
        if leituras:
            temps = [_num(i["leituras"].get("temperatura_c")) for i in leituras
                     if i.get("leituras", {}).get("temperatura_c") is not None]
            umids = [_num(i["leituras"].get("umidade_pct")) for i in leituras
                     if i.get("leituras", {}).get("umidade_pct") is not None]
            devices = {i["device_id"] for i in leituras}
            ativos = {i["device_id"] for i in leituras
                      if _num(i["leituras"].get("vibracao")) > 0.05}
            if temps:
                base["resumo"].update({
                    "temperatura_media": round(sum(temps) / len(temps), 1),
                    "temperatura_max": round(max(temps), 1),
                    "temperatura_min": round(min(temps), 1),
                })
            if umids:
                base["resumo"]["umidade_solo"] = round(sum(umids) / len(umids))
            base["resumo"]["tratores_ativos"] = len(ativos)
            base["resumo"]["tratores_total"] = max(len(devices),
                                                   base["resumo"]["tratores_total"])
            al = alertas_da_fazenda(fazenda_id)
            if al:
                base["alertas"] = al
                base["resumo"]["alertas_ativos"] = len(al)

            # tratores a partir da última leitura de cada device
            vistos, tratores = {}, []
            for i in leituras:
                if i["device_id"] in vistos:
                    continue
                vistos[i["device_id"]] = True
                L = i.get("leituras", {})
                vib = _num(L.get("vibracao"))
                tratores.append({
                    "id": int(_num(i.get("trator_id"), 0)),
                    "nome": f"Trator {int(_num(i.get('trator_id'),0)):02d}",
                    "status": "Em operação" if vib > 0.05 else "Parado",
                    "velocidade": round(vib * 20),
                    "operador": "—",
                    "combustivel": 68, "distancia": 18.6, "area_trabalhada": 24.3,
                    "device_id": i["device_id"],
                    "temperatura": _num(L.get("temperatura_c")),
                    "inclinacao": _num(L.get("inclinacao_graus")),
                })
            if tratores:
                base["tratores"] = tratores
            base["origem"] = "tempo_real"
            base["fonte"] = "dynamodb"
            base["ultima_leitura_em"] = int(_num(leituras[0].get("ts")))
    except Exception as e:
        print("[dynamo] falhou, ficando no demo:", e)

    return base


# ---------------------------------------------------------------- Previsão
def prever(entrada):
    """Prioriza a Lambda de ML; se ela não responder, avalia o MESMO modelo
    aqui dentro. Nos dois caminhos o número é idêntico — o que muda é só quem
    calculou."""
    if ML_FUNCTION:
        try:
            r = _lambda.invoke(FunctionName=ML_FUNCTION, InvocationType="RequestResponse",
                               Payload=json.dumps({"body": json.dumps({"features": entrada})}))
            c = json.loads(r["Payload"].read())
            return json.loads(c["body"]) if "body" in c else c
        except Exception as e:
            print("[ml] Lambda indisponível, avaliando o modelo localmente:", e)
    if _MODELO:
        return {**modelo_portatil.prever(_MODELO, entrada), "origem": "api-local"}
    return {"probabilidade_sinistro": 0, "score": 0, "classe": "BAIXO",
            "modelo": "indisponivel", "origem": "api", "fatores": [],
            "recomendacao": "Modelo indisponível."}


def previsao_fazenda(fazenda_id):
    """Tela 'Previsão de Sinistros' — um card por trator, alimentado pelo ESP."""
    leituras = []
    try:
        leituras = leituras_da_fazenda(fazenda_id, horas=2)
    except Exception as e:
        print("[dynamo]", e)

    vistos, itens = set(), []
    for i in leituras:
        if i["device_id"] in vistos:
            continue
        vistos.add(i["device_id"])
        L = {k: _num(v) if isinstance(v, (int, float, Decimal)) else v
             for k, v in (i.get("leituras") or {}).items()}
        entrada = features.derivar(L)
        p = i.get("risco") or prever(entrada)      # reaproveita o score do ingest
        itens.append({"device_id": i["device_id"],
                      "trator": f"Trator {int(_num(i.get('trator_id'),0)):02d}",
                      "atualizado_em": int(_num(i.get("ts"))),
                      "features": entrada, **p})

    if not itens:                                   # nenhum ESP mandou nada ainda
        return {"origem": "demo", "itens": [], "media_score": 0,
                "aviso": "Nenhuma leitura recebida nas últimas 2 horas. "
                         "Ligue o ESP32 ou rode o simulador."}

    media = round(sum(i["score"] for i in itens) / len(itens))
    return {"origem": "tempo_real", "itens": sorted(itens, key=lambda x: -x["score"]),
            "media_score": media,
            "classe_geral": "ALTO" if media >= 70 else "MEDIO" if media >= 40 else "BAIXO"}


# ---------------------------------------------------------------- Relatório
def relatorio(fazenda_id, dias=30):
    saida = {"fazenda_id": int(fazenda_id), "dias": dias,
             "gerado_em": datetime.now(timezone(timedelta(hours=-3))).isoformat(),
             "origem": "demo"}

    try:
        saida["sinistros"] = db.buscar("""
            SELECT s.numero, s.tipo, s.status, s.ocorrido_em,
                   s.valor_estimado, s.valor_indenizado, e.codigo AS equipamento
            FROM sompo.sinistro s
            JOIN sompo.equipamento e ON e.equipamento_id = s.equipamento_id
            WHERE e.fazenda_id=%s AND s.ocorrido_em > now() - (%s || ' days')::interval
            ORDER BY s.ocorrido_em DESC""", (int(fazenda_id), dias))
        saida["alertas_por_dia"] = db.buscar(
            "SELECT * FROM sompo.vw_relatorio_mensal WHERE fazenda_id=%s", (int(fazenda_id),))
        saida["apolices"] = db.buscar("""
            SELECT a.numero, p.nome AS produto, a.premio_mensal, a.franquia,
                   a.fator_risco, a.status
            FROM sompo.apolice a
            JOIN sompo.produto_seguro p ON p.produto_id = a.produto_id
            JOIN sompo.cliente c ON c.cliente_id = a.cliente_id
            JOIN sompo.fazenda f ON f.cliente_id = c.cliente_id
            WHERE f.fazenda_id=%s""", (int(fazenda_id),))
        saida["origem"] = "tempo_real"
        saida["fonte"] = "rds"
    except Exception as e:
        print("[rds] relatório em modo demo:", e)
        saida.update(DEMO_RELATORIO)

    # a parte de telemetria vem do Dynamo mesmo sem RDS
    try:
        leituras = leituras_da_fazenda(fazenda_id, horas=24)
        temps = [_num(i["leituras"].get("temperatura_c")) for i in leituras
                 if i.get("leituras", {}).get("temperatura_c") is not None]
        incls = [_num(i["leituras"].get("inclinacao_graus")) for i in leituras]
        saida["telemetria_24h"] = {
            "leituras": len(leituras),
            "devices": len({i["device_id"] for i in leituras}),
            "temperatura_media": round(sum(temps) / len(temps), 1) if temps else None,
            "temperatura_max": round(max(temps), 1) if temps else None,
            "inclinacao_max": round(max(incls), 1) if incls else None,
            "eventos_inclinacao_critica": sum(1 for v in incls if v >= 25),
        }
        saida["alertas_recentes"] = alertas_da_fazenda(fazenda_id, 50)
        if leituras:
            saida["origem"] = "tempo_real"
    except Exception as e:
        print("[dynamo] relatório sem telemetria:", e)

    return saida


DEMO_RELATORIO = {
    "sinistros": [
        {"numero": "SIN-2026-0001", "tipo": "Tombamento", "status": "PAGO",
         "ocorrido_em": "2026-08-14T09:30:00-03:00", "valor_estimado": 58000.0,
         "valor_indenizado": 46000.0, "equipamento": "Trator 02"},
        {"numero": "SIN-2026-0002", "tipo": "Colisão", "status": "EM_ANALISE",
         "ocorrido_em": "2026-08-27T15:10:00-03:00", "valor_estimado": 21000.0,
         "valor_indenizado": None, "equipamento": "Trator 01"},
    ],
    "apolices": [
        {"numero": "AP-2026-000101", "produto": "Seguro de Máquinas Agrícolas",
         "premio_mensal": 4850.0, "franquia": 12000.0, "fator_risco": 1.15,
         "status": "ATIVA"}],
    "alertas_por_dia": [],
}


# ------------------------------------------------------------------ CADASTRO
# Cadastro de fazendas — CRUD com a mesma resiliência do resto da API:
#   1. RDS (tabela sompo.fazenda) quando o banco está no ar
#   2. DynamoDB (pk=CADASTRO#FAZENDA) quando não está
# Os itens do DynamoDB NÃO levam expira_em: cadastro não pode ter TTL.
CAD_PK = "CADASTRO#FAZENDA"

CAMPOS_FAZENDA = ["nome", "cidade", "uf", "cultura",
                  "area_total_ha", "area_monit_ha", "latitude", "longitude"]


def _limpar_fazenda(corpo):
    """Normaliza o que veio do formulário. Levanta ValueError se faltar nome."""
    nome = (corpo.get("nome") or "").strip()
    if not nome:
        raise ValueError("o nome da fazenda é obrigatório")
    if len(nome) > 120:
        raise ValueError("o nome da fazenda deve ter no máximo 120 caracteres")

    def num(campo, padrao=None):
        v = corpo.get(campo)
        if v is None or v == "":
            return padrao
        try:
            return float(v)
        except (TypeError, ValueError):
            raise ValueError(f"{campo} precisa ser um número")

    uf = (corpo.get("uf") or "").strip().upper()[:2]
    return {
        "nome": nome,
        "cidade": (corpo.get("cidade") or "").strip()[:100] or None,
        "uf": uf or None,
        "cultura": (corpo.get("cultura") or "").strip()[:60] or None,
        "area_total_ha": num("area_total_ha", 0.0),
        "area_monit_ha": num("area_monit_ha", 0.0),
        "latitude": num("latitude"),
        "longitude": num("longitude"),
    }


def _fazendas_dynamo():
    r = _tabela.query(KeyConditionExpression=Key("pk").eq(CAD_PK))
    saida = []
    for it in r.get("Items", []):
        d = {c: it.get(c) for c in CAMPOS_FAZENDA}
        d["fazenda_id"] = int(it.get("fazenda_id", 0))
        saida.append(d)
    return sorted(saida, key=lambda f: f["nome"].lower())


def _proximo_id_dynamo():
    existentes = [f["fazenda_id"] for f in _fazendas_dynamo()]
    return max(existentes + [2]) + 1     # 1 e 2 são as fazendas de demonstração


FAZENDAS_DEMO = [
    {"fazenda_id": 1, "nome": "Fazenda Tropa de Elite", "cidade": "Sorriso",
     "uf": "MT", "cultura": "Soja", "area_total_ha": 1250.0,
     "area_monit_ha": 980.0, "latitude": -12.5453, "longitude": -55.7111},
    {"fazenda_id": 2, "nome": "Fazenda Sompo", "cidade": "Rio Verde",
     "uf": "GO", "cultura": "Milho", "area_total_ha": 860.0,
     "area_monit_ha": 640.0, "latitude": -17.7972, "longitude": -50.9189},
]


def listar_fazendas():
    """RDS -> DynamoDB + demo -> demo. Sempre devolve lista, nunca erro."""
    try:
        linhas = db.buscar(
            "SELECT fazenda_id, nome, cidade, uf, cultura, area_total_ha, "
            "       area_monit_ha, latitude, longitude "
            "FROM sompo.fazenda ORDER BY nome")
        if linhas:
            return {"origem": "rds", "itens": linhas}
    except Exception:
        pass

    # Sem RDS: as duas fazendas de demonstração são a base, e o que está no
    # DynamoDB entra por cima (mesmo id = registro editado na tela).
    base = {int(f["fazenda_id"]): dict(f) for f in FAZENDAS_DEMO}
    origem = "demo"
    try:
        for f in _fazendas_dynamo():
            base[int(f["fazenda_id"])] = f
        origem = "dynamo"
    except Exception as e:
        print("[fazendas] dynamo indisponível:", e)
    itens = sorted(base.values(), key=lambda f: (f.get("nome") or "").lower())
    return {"origem": origem, "itens": itens}


def criar_fazenda(corpo):
    d = _limpar_fazenda(corpo)
    cliente_id = int(corpo.get("cliente_id") or 1)
    try:
        cx = db.conectar()
        cur = db.executar(
            cx,
            "INSERT INTO sompo.fazenda (cliente_id, nome, area_total_ha, area_monit_ha,"
            " latitude, longitude, cidade, uf, cultura)"
            " VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING fazenda_id",
            (cliente_id, d["nome"], d["area_total_ha"], d["area_monit_ha"],
             d["latitude"], d["longitude"], d["cidade"], d["uf"], d["cultura"]))
        novo = cur.fetchone()[0]
        cur.close()
        cx.commit()
        d["fazenda_id"] = int(novo)
        return {"ok": True, "origem": "rds", "fazenda": d}
    except Exception as e:
        print("[fazendas] RDS indisponível para gravar, usando DynamoDB:", e)

    novo = _proximo_id_dynamo()
    d["fazenda_id"] = novo
    item = {"pk": CAD_PK, "sk": f"FAZ#{novo:06d}", "tipo_registro": "FAZENDA",
            "fazenda_id": novo, "criado_em": int(time.time())}
    item.update({k: (Decimal(str(v)) if isinstance(v, float) else v)
                 for k, v in d.items() if v is not None})
    _tabela.put_item(Item=item)
    return {"ok": True, "origem": "dynamo", "fazenda": d}


def atualizar_fazenda(fazenda_id, corpo):
    fid = int(fazenda_id)
    d = _limpar_fazenda(corpo)
    d["fazenda_id"] = fid
    try:
        cx = db.conectar()
        cur = db.executar(
            cx,
            "UPDATE sompo.fazenda SET nome=%s, area_total_ha=%s, area_monit_ha=%s,"
            " latitude=%s, longitude=%s, cidade=%s, uf=%s, cultura=%s"
            " WHERE fazenda_id=%s",
            (d["nome"], d["area_total_ha"], d["area_monit_ha"], d["latitude"],
             d["longitude"], d["cidade"], d["uf"], d["cultura"], fid))
        afetadas = cur.rowcount
        cur.close()
        cx.commit()
        if afetadas:
            return {"ok": True, "origem": "rds", "fazenda": d}
    except Exception as e:
        print("[fazendas] RDS indisponível para atualizar, usando DynamoDB:", e)

    item = {"pk": CAD_PK, "sk": f"FAZ#{fid:06d}", "tipo_registro": "FAZENDA",
            "fazenda_id": fid, "atualizado_em": int(time.time())}
    item.update({k: (Decimal(str(v)) if isinstance(v, float) else v)
                 for k, v in d.items() if v is not None and k != "fazenda_id"})
    _tabela.put_item(Item=item)
    return {"ok": True, "origem": "dynamo", "fazenda": d}


def remover_fazenda(fazenda_id):
    fid = int(fazenda_id)
    if fid in (1, 2):
        raise ValueError("as fazendas 1 e 2 são usadas na demonstração e não "
                         "podem ser removidas")
    apagou = False
    try:
        cx = db.conectar()
        cur = db.executar(cx, "DELETE FROM sompo.fazenda WHERE fazenda_id=%s", (fid,))
        apagou = cur.rowcount > 0
        cur.close()
        cx.commit()
    except Exception as e:
        print("[fazendas] RDS indisponível para remover:", e)
    try:
        _tabela.delete_item(Key={"pk": CAD_PK, "sk": f"FAZ#{fid:06d}"})
        apagou = True
    except Exception as e:
        print("[fazendas] dynamo indisponível para remover:", e)
    if not apagou:
        raise ValueError("fazenda não encontrada")
    return {"ok": True, "fazenda_id": fid}


# --------------------------------------------------- CADASTRO DE EQUIPAMENTOS
# Mesma lógica do cadastro de fazendas: RDS quando existe, DynamoDB quando não.
# Fica SEPARADO da lista operacional de tratores (que vem da telemetria) —
# cadastrar um equipamento não mexe em KPI, mapa nem no dashboard.
CAD_PK_EQUIP = "CADASTRO#EQUIPAMENTO"

STATUS_EQUIP = ("Em operação", "Parado", "Manutenção", "Inativo")


def _limpar_equipamento(corpo):
    codigo = (corpo.get("codigo") or "").strip()
    if not codigo:
        raise ValueError("o código do equipamento é obrigatório")
    if len(codigo) > 30:
        raise ValueError("o código deve ter no máximo 30 caracteres")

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
        "codigo": codigo,
        "tipo": (corpo.get("tipo") or "Trator").strip()[:40],
        "marca": (corpo.get("marca") or "").strip()[:60] or None,
        "modelo": (corpo.get("modelo") or "").strip()[:60] or None,
        "ano_fabricacao": ano,
        "chassi": (corpo.get("chassi") or "").strip()[:40] or None,
        "valor_segurado": num("valor_segurado"),
        "horimetro": num("horimetro", 0.0),
        "status": status,
    }


def _equipamentos_dynamo(fazenda_id=None):
    r = _tabela.query(KeyConditionExpression=Key("pk").eq(CAD_PK_EQUIP))
    saida = []
    for it in r.get("Items", []):
        d = {c: it.get(c) for c in ("codigo", "tipo", "marca", "modelo",
                                    "chassi", "status")}
        d["equipamento_id"] = int(it.get("equipamento_id", 0))
        d["fazenda_id"] = int(it.get("fazenda_id", 1))
        d["ano_fabricacao"] = (int(it["ano_fabricacao"])
                               if it.get("ano_fabricacao") is not None else None)
        for c in ("valor_segurado", "horimetro"):
            d[c] = float(it[c]) if it.get(c) is not None else None
        if fazenda_id is None or d["fazenda_id"] == int(fazenda_id):
            saida.append(d)
    return sorted(saida, key=lambda e: (e.get("codigo") or "").lower())


def _proximo_id_equip():
    todos = [e["equipamento_id"] for e in _equipamentos_dynamo()]
    return max(todos + [100]) + 1     # 100+ para não colidir com o seed do RDS


def listar_equipamentos(fazenda_id=None):
    colunas = ("equipamento_id, fazenda_id, codigo, tipo, marca, modelo,"
               " ano_fabricacao, chassi, valor_segurado, horimetro, status")
    try:
        if fazenda_id:
            linhas = db.buscar(f"SELECT {colunas} FROM sompo.equipamento"
                               " WHERE fazenda_id=%s ORDER BY codigo",
                               (int(fazenda_id),))
        else:
            linhas = db.buscar(f"SELECT {colunas} FROM sompo.equipamento"
                               " ORDER BY codigo")
        if linhas:
            return {"origem": "rds", "itens": linhas}
    except Exception:
        pass
    try:
        return {"origem": "dynamo", "itens": _equipamentos_dynamo(fazenda_id)}
    except Exception as e:
        print("[equipamentos] dynamo indisponível:", e)
    return {"origem": "demo", "itens": []}


def criar_equipamento(corpo):
    d = _limpar_equipamento(corpo)
    try:
        cx = db.conectar()
        cur = db.executar(
            cx,
            "INSERT INTO sompo.equipamento (fazenda_id, codigo, tipo, marca, modelo,"
            " ano_fabricacao, chassi, valor_segurado, horimetro, status)"
            " VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING equipamento_id",
            (d["fazenda_id"], d["codigo"], d["tipo"], d["marca"], d["modelo"],
             d["ano_fabricacao"], d["chassi"], d["valor_segurado"],
             d["horimetro"], d["status"]))
        novo = cur.fetchone()[0]
        cur.close()
        cx.commit()
        d["equipamento_id"] = int(novo)
        return {"ok": True, "origem": "rds", "equipamento": d}
    except Exception as e:
        texto = str(e).lower()
        if "unique" in texto or "duplicate" in texto:
            raise ValueError(f"já existe um equipamento com o código {d['codigo']}")
        print("[equipamentos] RDS indisponível para gravar, usando DynamoDB:", e)

    if any((x.get("codigo") or "").lower() == d["codigo"].lower()
           for x in _equipamentos_dynamo()):
        raise ValueError(f"já existe um equipamento com o código {d['codigo']}")

    novo = _proximo_id_equip()
    d["equipamento_id"] = novo
    item = {"pk": CAD_PK_EQUIP, "sk": f"EQ#{novo:06d}",
            "tipo_registro": "EQUIPAMENTO", "equipamento_id": novo,
            "criado_em": int(time.time())}
    item.update({k: (Decimal(str(v)) if isinstance(v, float) else v)
                 for k, v in d.items() if v is not None and k != "equipamento_id"})
    _tabela.put_item(Item=item)
    return {"ok": True, "origem": "dynamo", "equipamento": d}


def atualizar_equipamento(equipamento_id, corpo):
    eid = int(equipamento_id)
    d = _limpar_equipamento(corpo)
    d["equipamento_id"] = eid
    try:
        cx = db.conectar()
        cur = db.executar(
            cx,
            "UPDATE sompo.equipamento SET fazenda_id=%s, codigo=%s, tipo=%s,"
            " marca=%s, modelo=%s, ano_fabricacao=%s, chassi=%s,"
            " valor_segurado=%s, horimetro=%s, status=%s WHERE equipamento_id=%s",
            (d["fazenda_id"], d["codigo"], d["tipo"], d["marca"], d["modelo"],
             d["ano_fabricacao"], d["chassi"], d["valor_segurado"],
             d["horimetro"], d["status"], eid))
        afetadas = cur.rowcount
        cur.close()
        cx.commit()
        if afetadas:
            return {"ok": True, "origem": "rds", "equipamento": d}
    except Exception as e:
        texto = str(e).lower()
        if "unique" in texto or "duplicate" in texto:
            raise ValueError(f"já existe um equipamento com o código {d['codigo']}")
        print("[equipamentos] RDS indisponível para atualizar:", e)

    item = {"pk": CAD_PK_EQUIP, "sk": f"EQ#{eid:06d}",
            "tipo_registro": "EQUIPAMENTO", "equipamento_id": eid,
            "atualizado_em": int(time.time())}
    item.update({k: (Decimal(str(v)) if isinstance(v, float) else v)
                 for k, v in d.items() if v is not None and k != "equipamento_id"})
    _tabela.put_item(Item=item)
    return {"ok": True, "origem": "dynamo", "equipamento": d}


def remover_equipamento(equipamento_id):
    eid = int(equipamento_id)
    apagou = False
    try:
        cx = db.conectar()
        # O dispositivo continua existindo, só deixa de apontar para este
        # equipamento — senão a chave estrangeira impede a remoção e a
        # telemetria já gravada ficaria órfã.
        db.executar(cx, "UPDATE sompo.dispositivo SET equipamento_id=NULL"
                        " WHERE equipamento_id=%s", (eid,)).close()
        cur = db.executar(cx, "DELETE FROM sompo.equipamento"
                              " WHERE equipamento_id=%s", (eid,))
        apagou = cur.rowcount > 0
        cur.close()
        cx.commit()
    except Exception as e:
        print("[equipamentos] RDS indisponível para remover:", e)
    try:
        _tabela.delete_item(Key={"pk": CAD_PK_EQUIP, "sk": f"EQ#{eid:06d}"})
        apagou = True
    except Exception as e:
        print("[equipamentos] dynamo indisponível para remover:", e)
    if not apagou:
        raise ValueError("equipamento não encontrado")
    return {"ok": True, "equipamento_id": eid}


# ---------------------------------------------------------------- Roteador
def handler(event, context):
    rc = event.get("requestContext", {})
    metodo = rc.get("http", {}).get("method") or event.get("httpMethod", "GET")
    caminho = (rc.get("http", {}).get("path") or event.get("rawPath")
               or event.get("path") or "/")
    if metodo == "OPTIONS":
        return {"statusCode": 204, "headers": CORS}

    if VALIDAR_AQUI:
        headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
        try:
            event["usuario"] = auth.validar_token(headers.get("authorization", ""))
        except ValueError as e:
            return _resp(401, {"erro": str(e)})

    # ------------------------------------------------------------ Perfis
    # O perfil vem assinado dentro do token, então o navegador não consegue
    # mentir sobre ele. Esconder item de menu no front é conforto; o que
    # impede de verdade é esta checagem.
    perfil = ((event.get("usuario") or {}).get("perfil") or "ADMIN").upper()
    pode_escrever_cadastro = perfil in ("ADMIN", "ANALISTA")

    if metodo in ("POST", "PUT", "PATCH", "DELETE") and not pode_escrever_cadastro:
        if "/fazendas" in caminho or "/equipamentos" in caminho:
            return _resp(403, {"erro": "Seu perfil pode consultar o cadastro, "
                                       "mas não alterá-lo.",
                               "perfil": perfil})

    q = event.get("queryStringParameters") or {}
    fazenda_id = q.get("fazenda_id", "1")

    try:
        if "/equipamentos" in caminho:
            # /equipamentos          GET (lista) e POST (cria)
            # /equipamentos/<id>     PUT (edita) e DELETE (remove)
            sufixo = caminho.split("/equipamentos", 1)[1].strip("/")
            eid_rota = sufixo if sufixo.isdigit() else None
            corpo = {}
            if metodo in ("POST", "PUT", "PATCH"):
                try:
                    corpo = json.loads(event.get("body") or "{}")
                except Exception:
                    return _resp(400, {"erro": "corpo JSON inválido"})

            try:
                if metodo == "GET":
                    r = listar_equipamentos(q.get("fazenda_id"))
                    if q.get("formato") == "detalhado":
                        return _resp(200, r)
                    return _resp(200, r["itens"])
                if metodo == "POST":
                    return _resp(201, criar_equipamento(corpo))
                if metodo in ("PUT", "PATCH"):
                    eid = eid_rota or corpo.get("equipamento_id") or q.get("equipamento_id")
                    if not eid:
                        return _resp(400, {"erro": "informe o equipamento_id"})
                    return _resp(200, atualizar_equipamento(eid, corpo))
                if metodo == "DELETE":
                    eid = eid_rota or q.get("equipamento_id")
                    if not eid:
                        return _resp(400, {"erro": "informe o equipamento_id"})
                    return _resp(200, remover_equipamento(eid))
            except ValueError as e:
                return _resp(400, {"erro": str(e)})
            return _resp(405, {"erro": f"método {metodo} não suportado em /equipamentos"})

        if "/fazendas" in caminho:
            # /fazendas            GET (lista) e POST (cria)
            # /fazendas/<id>       PUT (edita) e DELETE (remove)
            sufixo = caminho.split("/fazendas", 1)[1].strip("/")
            fid_rota = sufixo if sufixo.isdigit() else None
            corpo = {}
            if metodo in ("POST", "PUT", "PATCH"):
                try:
                    corpo = json.loads(event.get("body") or "{}")
                except Exception:
                    return _resp(400, {"erro": "corpo JSON inválido"})

            try:
                if metodo == "GET":
                    r = listar_fazendas()
                    # compatibilidade: o front antigo espera uma lista pura
                    if q.get("formato") == "detalhado":
                        return _resp(200, r)
                    return _resp(200, r["itens"])
                if metodo == "POST":
                    return _resp(201, criar_fazenda(corpo))
                if metodo in ("PUT", "PATCH"):
                    fid = fid_rota or corpo.get("fazenda_id") or q.get("fazenda_id")
                    if not fid:
                        return _resp(400, {"erro": "informe o fazenda_id"})
                    return _resp(200, atualizar_fazenda(fid, corpo))
                if metodo == "DELETE":
                    fid = fid_rota or q.get("fazenda_id")
                    if not fid:
                        return _resp(400, {"erro": "informe o fazenda_id"})
                    return _resp(200, remover_fazenda(fid))
            except ValueError as e:
                return _resp(400, {"erro": str(e)})
            return _resp(405, {"erro": f"método {metodo} não suportado em /fazendas"})

        if caminho.endswith("/dashboard"):
            return _resp(200, montar_dashboard(fazenda_id))

        if caminho.endswith("/telemetria/ultima"):
            return _resp(200, ultima_leitura(q.get("device_id", "ESP32-TE-01")) or {})

        if caminho.endswith("/telemetria/serie"):
            return _resp(200, serie(q.get("device_id", "ESP32-TE-01"),
                                    int(q.get("horas", 6))))

        if caminho.endswith("/alertas"):
            return _resp(200, alertas_da_fazenda(fazenda_id, int(q.get("limite", 20))))

        if caminho.endswith("/previsao"):
            return _resp(200, previsao_fazenda(fazenda_id))

        if caminho.endswith("/relatorio"):
            return _resp(200, relatorio(fazenda_id, int(q.get("dias", 30))))

        if caminho.endswith("/predict"):
            corpo = json.loads(event.get("body") or "{}")
            entrada = corpo.get("features", {})
            # aceita tanto as 6 features prontas quanto uma leitura crua do ESP
            if "vibracao_magnitude" not in entrada or "indice_poeira" not in entrada:
                entrada = features.derivar(entrada)
            return _resp(200, prever(entrada))

        return _resp(404, {"erro": "rota não encontrada", "caminho": caminho})
    except Exception as e:
        print("[api] erro:", repr(e))
        return _resp(500, {"erro": str(e)})
