"""
Lambda sompo-ingest — porta de entrada da telemetria.

Fluxo:  ESP32/gateway --POST /ingest--> API Gateway --> ESTA Lambda
            -> valida a api key
            -> normaliza o payload (mesma lógica do gateway)
            -> grava no DynamoDB (tabela única, chave composta)
            -> aplica as regras e grava os alertas
            -> (opcional) chama a Lambda de ML e guarda o score junto
            -> devolve os alertas para o ESP acender LED/buzzer

Por que DynamoDB aqui e não RDS direto:
  - a Lambda de ingest precisa ser rápida e barata, e escrever no Postgres
    exige VPC (frio de 1-2s, NAT gateway pago). Dynamo é serverless puro.
  - o RDS é alimentado em lote pela Lambda sompo-etl (a cada 5 min).
  Se você QUISER gravar direto no RDS, ligue RDS_DIRETO=1 (usa pg8000, que é
  Python puro e não precisa de layer compilada).

Variáveis de ambiente:
  TABELA          nome da tabela DynamoDB          (obrigatória)
  INGEST_API_KEY  chave compartilhada com o device (obrigatória)
  TTL_DIAS        expiração dos itens no Dynamo    (padrão 30)
  ML_FUNCTION     nome da Lambda de ML             (opcional)
  RDS_DIRETO      "1" para gravar também no RDS    (opcional)
"""
import json
import os
import time
from decimal import Decimal

import boto3

import features
import regras

TABELA = os.environ.get("TABELA", "sompo_telemetria")
API_KEY = os.environ.get("INGEST_API_KEY", "troque-esta-chave")
TTL_DIAS = int(os.environ.get("TTL_DIAS", "30"))
ML_FUNCTION = os.environ.get("ML_FUNCTION", "").strip()
RDS_DIRETO = os.environ.get("RDS_DIRETO", "0") == "1"

_ddb = boto3.resource("dynamodb")
_tabela = _ddb.Table(TABELA)
_lambda = boto3.client("lambda") if ML_FUNCTION else None

CAMPOS = {
    "temperatura_c": float, "umidade_pct": float, "luminosidade": int,
    "vibracao": float, "vibracao_magnitude": float, "inclinacao_graus": float,
    "presenca": bool, "obstaculo": bool, "botao_emergencia": bool,
}


def _json_default(o):
    if isinstance(o, Decimal):
        return int(o) if o == o.to_integral_value() else float(o)
    return str(o)


def _resp(status, corpo):
    return {"statusCode": status,
            "headers": {"Content-Type": "application/json",
                        "Access-Control-Allow-Origin": "*"},
            "body": json.dumps(corpo, ensure_ascii=False, default=_json_default)}


def normalizar(bruto):
    if not isinstance(bruto, dict) or "device_id" not in bruto:
        raise ValueError("device_id ausente")

    leituras_in = bruto.get("leituras") or {}
    leituras = {}
    for campo, tipo in CAMPOS.items():
        v = leituras_in.get(campo)
        if v is None:
            continue
        try:
            leituras[campo] = bool(v) if tipo is bool else tipo(v)
        except (TypeError, ValueError):
            continue

    for c in ("temperatura_c", "umidade_pct"):
        if c in leituras and leituras[c] < 0:
            leituras.pop(c)

    if "inclinacao_graus" not in leituras and "vibracao" in leituras:
        leituras["inclinacao_graus"] = round(leituras["vibracao"] * 45.0, 2)

    ts = bruto.get("ts")
    if not isinstance(ts, (int, float)) or ts < 1_600_000_000:
        ts = int(time.time())

    return {
        "device_id": str(bruto["device_id"]),
        "fazenda_id": int(bruto.get("fazenda_id", 1)),
        "trator_id": int(bruto.get("trator_id", 1)),
        "ts": int(ts),
        "fw": str(bruto.get("fw", "?")),
        "rssi": bruto.get("rssi"),
        "gps": bruto.get("gps") or {},
        "leituras": leituras,
        "gateway_id": bruto.get("gateway_id", "direto"),
        "origem": "simulador" if "sim" in str(bruto.get("fw", "")) else "esp32",
    }


def _dec(obj):
    """DynamoDB não aceita float. Converte a árvore inteira para Decimal."""
    if isinstance(obj, float):
        return Decimal(str(round(obj, 4)))
    if isinstance(obj, dict):
        return {k: _dec(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_dec(v) for v in obj]
    return obj


def prever_risco(reg):
    """Traduz a leitura para as 4 features do modelo do notebook e chama a
    Lambda de ML. Se ela falhar, o ingest NÃO falha — telemetria é mais
    importante que o score, e o score pode ser recalculado depois."""
    if not _lambda:
        return None
    entrada = features.derivar(reg["leituras"])
    try:
        r = _lambda.invoke(FunctionName=ML_FUNCTION, InvocationType="RequestResponse",
                           Payload=json.dumps({"body": json.dumps({"features": entrada})}))
        corpo = json.loads(r["Payload"].read())
        return json.loads(corpo["body"]) if "body" in corpo else corpo
    except Exception as e:
        print("[ml] falhou (seguindo sem score):", e)
        return None


def gravar_rds(reg, alertas):
    from db import conectar, executar          # só carrega se RDS_DIRETO=1
    L = reg["leituras"]
    with conectar() as cx:
        executar(cx, """
            INSERT INTO sompo.leitura_sensor
              (device_id, fazenda_id, lida_em, temperatura_c, umidade_pct,
               luminosidade, vibracao, inclinacao_graus, presenca, obstaculo,
               botao_emergencia, latitude, longitude, rssi, origem)
            VALUES (%s,%s,to_timestamp(%s),%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (reg["device_id"], reg["fazenda_id"], reg["ts"],
             L.get("temperatura_c"), L.get("umidade_pct"), L.get("luminosidade"),
             L.get("vibracao"), L.get("inclinacao_graus"), L.get("presenca"),
             L.get("obstaculo"), L.get("botao_emergencia"),
             reg["gps"].get("lat"), reg["gps"].get("lon"), reg.get("rssi"),
             reg["origem"]))
        for a in alertas:
            executar(cx, """INSERT INTO sompo.alerta
                (fazenda_id, device_id, tipo, descricao, nivel, gerado_em)
                VALUES (%s,%s,%s,%s,%s,to_timestamp(%s))""",
                (reg["fazenda_id"], reg["device_id"], a["tipo"], a["descricao"],
                 a["nivel"], reg["ts"]))
        cx.commit()


def handler(event, context):
    # ---- preflight do navegador -------------------------------------------
    metodo = (event.get("requestContext", {}).get("http", {}).get("method")
              or event.get("httpMethod", "POST"))
    if metodo == "OPTIONS":
        return {"statusCode": 204,
                "headers": {"Access-Control-Allow-Origin": "*",
                            "Access-Control-Allow-Headers": "content-type,x-api-key",
                            "Access-Control-Allow-Methods": "POST,OPTIONS"}}

    # ---- autenticação do device -------------------------------------------
    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    if headers.get("x-api-key") != API_KEY:
        return _resp(401, {"ok": False, "erro": "api key inválida"})

    try:
        corpo = event.get("body") or "{}"
        if event.get("isBase64Encoded"):
            import base64
            corpo = base64.b64decode(corpo).decode()
        reg = normalizar(json.loads(corpo))
    except Exception as e:
        return _resp(400, {"ok": False, "erro": f"payload inválido: {e}"})

    alertas = regras.avaliar(reg["leituras"])
    risco = prever_risco(reg)

    agora = int(time.time())
    expira = agora + TTL_DIAS * 86400

    item = _dec({
        "pk": f"DEV#{reg['device_id']}",
        "sk": f"TS#{reg['ts']:012d}",
        "gsi1pk": f"FAZ#{reg['fazenda_id']}",
        "gsi1sk": f"TS#{reg['ts']:012d}",
        "tipo_registro": "TELEMETRIA",
        **reg,
        "alertas": alertas,
        "risco": risco,
        "recebido_em": agora,
        "expira_em": expira,
    })

    try:
        _tabela.put_item(Item=item)
        for i, a in enumerate(alertas):
            _tabela.put_item(Item=_dec({
                "pk": f"ALERTA#{reg['fazenda_id']}",
                "sk": f"TS#{reg['ts']:012d}#{i}",
                "gsi1pk": f"FAZ#{reg['fazenda_id']}",
                "gsi1sk": f"ALERTA#{reg['ts']:012d}#{i}",
                "tipo_registro": "ALERTA",
                "device_id": reg["device_id"],
                "fazenda_id": reg["fazenda_id"],
                "ts": reg["ts"],
                **a,
                "resolvido": False,
                "expira_em": expira,
            }))
    except Exception as e:
        print("[dynamo] erro:", e)
        return _resp(500, {"ok": False, "erro": "falha ao gravar"})

    if RDS_DIRETO:
        try:
            gravar_rds(reg, alertas)
        except Exception as e:
            print("[rds] erro (não bloqueia o ingest):", e)

    return _resp(200, {"ok": True,
                       "id": f"{reg['device_id']}#{reg['ts']}",
                       "alertas": alertas,
                       "risco": risco})
