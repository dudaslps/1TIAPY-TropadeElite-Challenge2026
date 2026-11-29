"""
Lambda sompo-etl — leva o que está no DynamoDB para o RDS.

Roda a cada 5 minutos (EventBridge). Separar o ETL do ingest é de propósito:
  - o ingest fica rápido e fora da VPC (sem cold start de 2s, sem NAT);
  - se o RDS estiver parado/manutenção, a telemetria continua entrando no Dynamo
    e é recuperada depois — nada se perde;
  - grava em LOTE, que é o que o Postgres gosta.

Idempotente: usa ON CONFLICT DO NOTHING numa chave natural (device_id, lida_em).

Variáveis: TABELA, DB_* (ver db.py), JANELA_MIN (padrão 10)
"""
import os
import time
from decimal import Decimal
from datetime import datetime, timezone

import boto3
from boto3.dynamodb.conditions import Key

import db
import features

TABELA = os.environ.get("TABELA", "sompo_telemetria")
JANELA_MIN = int(os.environ.get("JANELA_MIN", "10"))
FAZENDAS = [int(x) for x in os.environ.get("FAZENDAS", "1,2").split(",")]

_tabela = boto3.resource("dynamodb").Table(TABELA)


def garantir_particao(cx, quando: datetime):
    """Cria a partição do mês se ainda não existir (o schema só traz alguns meses)."""
    nome = f"leitura_sensor_{quando:%Y_%m}"
    inicio = quando.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    fim = (inicio.replace(day=28) + __import__("datetime").timedelta(days=4)).replace(day=1)
    db.executar(cx, f"""
        CREATE TABLE IF NOT EXISTS sompo.{nome}
        PARTITION OF sompo.leitura_sensor
        FOR VALUES FROM ('{inicio:%Y-%m-%d}') TO ('{fim:%Y-%m-%d}')""")


def ler_dynamo(fazenda_id, desde_ts):
    r = _tabela.query(IndexName="gsi1",
                      KeyConditionExpression=Key("gsi1pk").eq(f"FAZ#{fazenda_id}")
                      & Key("gsi1sk").gte(f"TS#{desde_ts:012d}"),
                      ScanIndexForward=True, Limit=1000)
    return r.get("Items") or []


def handler(event, context):
    desde = int(time.time()) - JANELA_MIN * 60
    total_leituras = total_alertas = 0

    cx = db.conectar()
    garantir_particao(cx, datetime.now(timezone.utc))

    for fid in FAZENDAS:
        itens = ler_dynamo(fid, desde)
        leituras = [i for i in itens if i.get("tipo_registro") == "TELEMETRIA"]
        alertas = [i for i in itens if i.get("tipo_registro") == "ALERTA"]

        for i in leituras:
            L = {k: (float(v) if isinstance(v, Decimal) else v)
                 for k, v in (i.get("leituras") or {}).items()}
            g = i.get("gps", {}) or {}
            feat = features.derivar(L)      # grava também o que o modelo viu
            db.executar(cx, """
                INSERT INTO sompo.leitura_sensor
                  (device_id, fazenda_id, equipamento_id, lida_em, temperatura_c,
                   umidade_pct, luminosidade, vibracao, vibracao_magnitude,
                   indice_poeira, inclinacao_graus, presenca,
                   obstaculo, botao_emergencia, latitude, longitude, rssi, origem)
                SELECT %s, %s, d.equipamento_id, to_timestamp(%s),
                       %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s
                FROM sompo.dispositivo d WHERE d.device_id = %s
                ON CONFLICT DO NOTHING""",
                (str(i["device_id"]), int(i["fazenda_id"]), int(i["ts"]),
                 _f(L.get("temperatura_c")), _f(L.get("umidade_pct")),
                 _i(L.get("luminosidade")), _f(L.get("vibracao")),
                 _f(feat.get("vibracao_magnitude")), _f(feat.get("indice_poeira")),
                 _f(L.get("inclinacao_graus")), _b(L.get("presenca")),
                 _b(L.get("obstaculo")), _b(L.get("botao_emergencia")),
                 _f(g.get("lat")), _f(g.get("lon")), _i(i.get("rssi")),
                 str(i.get("origem", "esp32")), str(i["device_id"])))
            total_leituras += 1

            r = i.get("risco")
            if r:
                db.executar(cx, """
                    INSERT INTO sompo.previsao_risco
                      (fazenda_id, equipamento_id, device_id, avaliado_em,
                       probabilidade, score, classe, modelo_versao, features, fatores)
                    SELECT %s, d.equipamento_id, %s, to_timestamp(%s), %s,%s,%s,%s,
                           %s::jsonb, %s::jsonb
                    FROM sompo.dispositivo d WHERE d.device_id = %s""",
                    (int(i["fazenda_id"]), str(i["device_id"]), int(i["ts"]),
                     _f(r.get("probabilidade_sinistro"), 0), _i(r.get("score"), 0),
                     str(r.get("classe", "BAIXO")), str(r.get("modelo", "?")),
                     _json(feat), _json(r.get("fatores")), str(i["device_id"])))

        for a in alertas:
            db.executar(cx, """
                INSERT INTO sompo.alerta
                  (fazenda_id, device_id, tipo, descricao, nivel, gerado_em)
                VALUES (%s,%s,%s,%s,%s,to_timestamp(%s))""",
                (int(a["fazenda_id"]), str(a.get("device_id")), str(a.get("tipo")),
                 str(a.get("descricao")), str(a.get("nivel")), int(a["ts"])))
            total_alertas += 1

        # espelha o status do equipamento a partir da última leitura
        db.executar(cx, """
            UPDATE sompo.equipamento e SET status =
              CASE WHEN u.vibracao > 0.05 THEN 'Em operação' ELSE 'Parado' END
            FROM sompo.vw_ultima_leitura u
            JOIN sompo.dispositivo d ON d.device_id = u.device_id
            WHERE d.equipamento_id = e.equipamento_id AND e.fazenda_id = %s
              AND e.status <> 'Manutenção'""", (fid,))

    cx.commit()
    msg = f"ETL ok: {total_leituras} leituras, {total_alertas} alertas"
    print(msg)
    return {"statusCode": 200, "body": msg}


def _f(v, padrao=None):
    try:
        return float(v)
    except (TypeError, ValueError):
        return padrao


def _i(v, padrao=None):
    try:
        return int(v)
    except (TypeError, ValueError):
        return padrao


def _b(v):
    return bool(v) if v is not None else None


def _json(v):
    import json as _j
    from decimal import Decimal
    return _j.dumps(v or {}, default=lambda o: float(o) if isinstance(o, Decimal) else str(o))
