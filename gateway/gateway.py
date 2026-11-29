"""
Gateway SOMPO — roda no NOTEBOOK (ou no celular via Termux).

O que ele faz:
  1. Recebe o JSON do ESP32 por HTTP (POST /ingest) OU pela porta USB (--serial).
  2. Valida contra o contrato, carimba ts/gateway_id e guarda numa FILA local
     (SQLite). Responder rápido é o que impede o ESP de travar.
  3. Uma thread em background esvazia a fila mandando para a AWS. Se a internet
     cair, nada se perde — reenvia quando voltar.
  4. Devolve para o ESP os alertas calculados, para acender LED/buzzer.

Uso:
    pip install -r requirements.txt
    cp .env.example .env      # e edite
    python gateway.py                 # modo HTTP  (ESP manda por WiFi)
    python gateway.py --serial COM3   # modo USB   (ESP sem WiFi)
    python gateway.py --offline       # não tenta AWS, só acumula e mostra

Endpoints úteis:
    GET  /health     estado do gateway e da fila
    GET  /ultimas    últimas 20 leituras (para conferir sem abrir o SQLite)
    GET  /painel     página HTML simples com as leituras chegando ao vivo
"""
import argparse
import json
import os
import queue
import sqlite3
import threading
import time
from datetime import datetime, timezone

import requests
from flask import Flask, jsonify, request

try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass

AWS_INGEST_URL = os.getenv("AWS_INGEST_URL", "").strip()
INGEST_API_KEY = os.getenv("INGEST_API_KEY", "troque-esta-chave")
GATEWAY_ID     = os.getenv("GATEWAY_ID", "gw-notebook-01")
PORTA          = int(os.getenv("GATEWAY_PORT", "8080"))
DB             = os.getenv("GATEWAY_DB", "fila_gateway.db")
LOTE           = int(os.getenv("LOTE", "20"))
INTERVALO_FLUSH= float(os.getenv("INTERVALO_FLUSH", "3"))

app = Flask(__name__)
_lock = threading.Lock()
_estado = {"recebidas": 0, "enviadas": 0, "falhas": 0, "ultimo_erro": None,
           "offline": False, "ultima_leitura": None}


# --------------------------------------------------------------------------
# Fila local (SQLite) — sobrevive a queda de internet e a reinício do gateway
# --------------------------------------------------------------------------
def conectar():
    c = sqlite3.connect(DB, check_same_thread=False)
    c.execute("""CREATE TABLE IF NOT EXISTS fila (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    payload TEXT NOT NULL,
                    criado_em TEXT NOT NULL,
                    enviado INTEGER DEFAULT 0,
                    tentativas INTEGER DEFAULT 0)""")
    c.execute("CREATE INDEX IF NOT EXISTS ix_fila_pendente ON fila(enviado, id)")
    c.commit()
    return c


CONN = conectar()


def enfileirar(payload: dict):
    with _lock:
        CONN.execute("INSERT INTO fila (payload, criado_em) VALUES (?,?)",
                     (json.dumps(payload), datetime.now(timezone.utc).isoformat()))
        CONN.commit()


def pendentes(limite):
    cur = CONN.execute(
        "SELECT id, payload FROM fila WHERE enviado=0 ORDER BY id LIMIT ?", (limite,))
    return cur.fetchall()


def marcar_enviado(ids):
    with _lock:
        CONN.executemany("UPDATE fila SET enviado=1 WHERE id=?", [(i,) for i in ids])
        CONN.commit()


def marcar_falha(ids):
    with _lock:
        CONN.executemany("UPDATE fila SET tentativas=tentativas+1 WHERE id=?",
                         [(i,) for i in ids])
        CONN.commit()


# --------------------------------------------------------------------------
# Validação + normalização (o gateway conserta o que o ESP mandar torto)
# --------------------------------------------------------------------------
CAMPOS_LEITURA = {
    "temperatura_c": float, "umidade_pct": float, "luminosidade": int,
    "vibracao": float, "vibracao_magnitude": float, "inclinacao_graus": float,
    "presenca": bool, "obstaculo": bool, "botao_emergencia": bool,
}


def normalizar(bruto: dict) -> dict:
    if not isinstance(bruto, dict):
        raise ValueError("payload não é um objeto JSON")
    if "device_id" not in bruto:
        raise ValueError("device_id ausente")

    leituras_in = bruto.get("leituras") or {}
    leituras = {}
    for campo, tipo in CAMPOS_LEITURA.items():
        v = leituras_in.get(campo)
        if v is None:
            continue
        try:
            leituras[campo] = tipo(v) if tipo is not bool else bool(v)
        except (TypeError, ValueError):
            continue

    # DHT11 mudo manda -1: tratamos como ausente em vez de poluir o histórico
    for c in ("temperatura_c", "umidade_pct"):
        if leituras.get(c, 0) is not None and leituras.get(c, 0) < 0:
            leituras.pop(c, None)

    # inclinação derivada da vibração, se o ESP não mandou
    if "inclinacao_graus" not in leituras and "vibracao" in leituras:
        leituras["inclinacao_graus"] = round(leituras["vibracao"] * 45.0, 2)

    ts = bruto.get("ts")
    if not isinstance(ts, (int, float)) or ts < 1_600_000_000:
        ts = int(time.time())          # ESP sem NTP: o gateway carimba

    return {
        "device_id":  str(bruto["device_id"]),
        "fazenda_id": int(bruto.get("fazenda_id", 1)),
        "trator_id":  int(bruto.get("trator_id", 1)),
        "ts":         int(ts),
        "fw":         str(bruto.get("fw", "?")),
        "rssi":       bruto.get("rssi"),
        "gps":        bruto.get("gps") or {},
        "leituras":   leituras,
        "gateway_id": GATEWAY_ID,
        "recebido_em": datetime.now(timezone.utc).isoformat(),
    }


# --------------------------------------------------------------------------
# Regras de alerta locais — o gateway já responde ao ESP sem esperar a nuvem.
# As MESMAS regras existem no Lambda de ingest (cloud/lambda_ingest/regras.py).
# --------------------------------------------------------------------------
def avaliar_alertas(reg: dict):
    L = reg["leituras"]
    out = []
    inc = L.get("inclinacao_graus", 0)
    if inc >= 25:
        out.append({"tipo": "Risco de tombamento", "nivel": "Alta",
                    "descricao": f"Inclinação {inc:.0f}° acima do limite de 25°"})
    elif inc >= 15:
        out.append({"tipo": "Inclinação elevada", "nivel": "Média",
                    "descricao": f"Inclinação {inc:.0f}°"})
    t = L.get("temperatura_c")
    if t is not None and t >= 38:
        out.append({"tipo": "Temperatura alta", "nivel": "Alta",
                    "descricao": f"{t:.0f}°C acima do ideal"})
    u = L.get("umidade_pct")
    if u is not None and u < 30:
        out.append({"tipo": "Solo seco", "nivel": "Média",
                    "descricao": f"Umidade {u:.0f}% abaixo de 40%"})
    if L.get("obstaculo"):
        out.append({"tipo": "Obstáculo detectado", "nivel": "Média",
                    "descricao": "Sensor IR acionado à frente do equipamento"})
    if L.get("botao_emergencia"):
        out.append({"tipo": "Emergência acionada", "nivel": "Alta",
                    "descricao": "Botão de emergência pressionado pelo operador"})
    return out


# --------------------------------------------------------------------------
# Thread de envio para a AWS
# --------------------------------------------------------------------------
def worker_envio():
    while True:
        time.sleep(INTERVALO_FLUSH)
        if _estado["offline"] or not AWS_INGEST_URL:
            continue
        linhas = pendentes(LOTE)
        if not linhas:
            continue
        ids, ok = [], []
        for rid, payload in linhas:
            ids.append(rid)
            try:
                r = requests.post(AWS_INGEST_URL, data=payload, timeout=10,
                                  headers={"Content-Type": "application/json",
                                           "x-api-key": INGEST_API_KEY})
                if 200 <= r.status_code < 300:
                    ok.append(rid)
                    _estado["enviadas"] += 1
                else:
                    _estado["falhas"] += 1
                    _estado["ultimo_erro"] = f"HTTP {r.status_code}: {r.text[:200]}"
            except Exception as e:                      # rede caiu
                _estado["falhas"] += 1
                _estado["ultimo_erro"] = str(e)[:200]
                break
        if ok:
            marcar_enviado(ok)
            print(f"[aws] {len(ok)} leitura(s) enviada(s)")
        falhou = [i for i in ids if i not in ok]
        if falhou:
            marcar_falha(falhou)


# --------------------------------------------------------------------------
# HTTP
# --------------------------------------------------------------------------
@app.post("/ingest")
def ingest():
    if request.headers.get("x-api-key") not in (None, "", INGEST_API_KEY):
        return jsonify({"ok": False, "erro": "api key inválida"}), 401
    try:
        reg = normalizar(request.get_json(force=True, silent=False))
    except Exception as e:
        return jsonify({"ok": False, "erro": str(e)}), 400

    alertas = avaliar_alertas(reg)
    reg["alertas"] = alertas
    enfileirar(reg)
    _estado["recebidas"] += 1
    _estado["ultima_leitura"] = reg

    marca = "!" if any(a["nivel"] == "Alta" for a in alertas) else " "
    L = reg["leituras"]
    print(f"[{marca}] {reg['device_id']} t={L.get('temperatura_c','-')}C "
          f"u={L.get('umidade_pct','-')}% vib={L.get('vibracao','-')} "
          f"inc={L.get('inclinacao_graus','-')}° alertas={len(alertas)}")

    return jsonify({"ok": True, "id": f"{reg['device_id']}#{reg['ts']}",
                    "alertas": alertas})


@app.get("/health")
def health():
    p = CONN.execute("SELECT COUNT(*) FROM fila WHERE enviado=0").fetchone()[0]
    return jsonify({**_estado, "pendentes_na_fila": p,
                    "aws_url": AWS_INGEST_URL or "(não configurada)"})


@app.get("/ultimas")
def ultimas():
    cur = CONN.execute("SELECT payload FROM fila ORDER BY id DESC LIMIT 20")
    return jsonify([json.loads(r[0]) for r in cur.fetchall()])


@app.get("/painel")
def painel():
    return """<!doctype html><meta charset=utf-8><title>Gateway SOMPO</title>
<style>body{font:14px system-ui;background:#0f172a;color:#e2e8f0;padding:24px}
h1{font-size:18px}table{border-collapse:collapse;width:100%;margin-top:12px}
td,th{border-bottom:1px solid #1e293b;padding:6px 8px;text-align:left;font-size:13px}
.alta{color:#f87171;font-weight:600}pre{background:#1e293b;padding:10px;border-radius:6px}</style>
<h1>Gateway SOMPO — leituras chegando</h1><pre id=h></pre><table id=t></table>
<script>
async function tick(){
 const h=await (await fetch('/health')).json();
 document.getElementById('h').textContent=JSON.stringify(h.ultima_leitura?
   {recebidas:h.recebidas,enviadas:h.enviadas,falhas:h.falhas,pendentes:h.pendentes_na_fila}:h,null,1);
 const d=await (await fetch('/ultimas')).json();
 document.getElementById('t').innerHTML='<tr><th>hora</th><th>device</th><th>temp</th><th>umid</th><th>vib</th><th>incl</th><th>alertas</th></tr>'+
  d.map(r=>`<tr><td>${new Date(r.ts*1000).toLocaleTimeString()}</td><td>${r.device_id}</td>
  <td>${r.leituras.temperatura_c??'-'}</td><td>${r.leituras.umidade_pct??'-'}</td>
  <td>${(r.leituras.vibracao??0).toFixed(2)}</td><td>${(r.leituras.inclinacao_graus??0).toFixed(0)}°</td>
  <td class="${(r.alertas||[]).some(a=>a.nivel=='Alta')?'alta':''}">${(r.alertas||[]).map(a=>a.tipo).join(', ')||'-'}</td></tr>`).join('');
}
tick();setInterval(tick,2000);
</script>"""


# --------------------------------------------------------------------------
# Modo USB: lê linhas JSON da serial do ESP32 (funciona sem WiFi nenhum)
# --------------------------------------------------------------------------
def loop_serial(porta, baud=115200):
    import serial                                   # pyserial
    print(f"[serial] abrindo {porta} @ {baud}")
    s = serial.Serial(porta, baud, timeout=2)
    with app.test_request_context():
        while True:
            linha = s.readline().decode("utf-8", "ignore").strip()
            if not linha.startswith("{"):
                if linha:
                    print("[esp]", linha)
                continue
            try:
                reg = normalizar(json.loads(linha))
                reg["alertas"] = avaliar_alertas(reg)
                enfileirar(reg)
                _estado["recebidas"] += 1
                _estado["ultima_leitura"] = reg
                print(f"[serial] ok {reg['device_id']} alertas={len(reg['alertas'])}")
                # devolve os alertas pelo próprio serial: o firmware pode ler
                s.write((json.dumps({"alertas": reg["alertas"]}) + "\n").encode())
            except Exception as e:
                print("[serial] payload inválido:", e)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--serial", help="porta USB do ESP32 (ex.: COM3 ou /dev/ttyUSB0)")
    ap.add_argument("--offline", action="store_true", help="não enviar para a AWS")
    args = ap.parse_args()
    _estado["offline"] = args.offline

    threading.Thread(target=worker_envio, daemon=True).start()

    if args.serial:
        threading.Thread(target=lambda: app.run(host="0.0.0.0", port=PORTA,
                                                debug=False, use_reloader=False),
                         daemon=True).start()
        loop_serial(args.serial)
    else:
        print(f"[gateway] http://0.0.0.0:{PORTA}/ingest  | painel: /painel")
        print(f"[gateway] AWS: {AWS_INGEST_URL or 'NÃO CONFIGURADA (modo offline)'}")
        app.run(host="0.0.0.0", port=PORTA, debug=False)
