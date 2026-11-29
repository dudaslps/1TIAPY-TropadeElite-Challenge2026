"""
Simulador do ESP32 — permite testar o fluxo INTEIRO sem hardware nenhum.

Ele gera leituras plausíveis (com ruído, deriva e eventos) no MESMO formato
do contrato e faz POST no gateway ou direto na AWS.

Exemplos:
    # 3 tratores mandando para o gateway local a cada 3s
    python simulador_esp32.py --url http://localhost:8080/ingest --devices 3

    # direto na AWS, forçando um cenário de tombamento
    python simulador_esp32.py --url https://xxx.execute-api.us-east-1.amazonaws.com/ingest \
        --api-key minha-chave --cenario tombamento

    # rajada de 200 leituras o mais rápido possível (para popular o histórico)
    python simulador_esp32.py --url http://localhost:8080/ingest --n 200 --intervalo 0
"""
import argparse, json, math, random, sys, time
import requests

CENARIOS = {
    # nome          temp_base umid_base vib_base  descrição
    "normal":      (28.0, 55.0, 0.15, "operação tranquila"),
    "calor":       (39.5, 28.0, 0.25, "onda de calor + solo seco"),
    "tombamento":  (33.0, 40.0, 0.72, "terreno inclinado, risco alto"),
    "chuva":       (21.0, 88.0, 0.30, "chuva, solo encharcado"),
    "aleatorio":   (None, None, None, "sorteia um cenário a cada leitura"),
}

FAZENDAS = {1: (-22.123, -51.386), 2: (-20.536, -47.399)}


def gerar(device_idx, tick, cenario):
    nome = random.choice(["normal", "calor", "tombamento", "chuva"]) \
        if cenario == "aleatorio" else cenario
    t_base, u_base, v_base, _ = CENARIOS[nome]

    # onda senoidal lenta = variação ao longo do "dia" + ruído
    onda = math.sin(tick / 20.0 + device_idx)
    temp = round(t_base + onda * 2.5 + random.gauss(0, 0.6), 1)
    umid = round(max(5, min(99, u_base - onda * 5 + random.gauss(0, 2))), 1)
    vib = max(0.0, min(1.0, v_base + onda * 0.08 + random.gauss(0, 0.05)))
    lum = int(max(0, min(4095, 2000 + onda * 1500 + random.gauss(0, 120))))

    fazenda_id = 1 if device_idx < 3 else 2
    lat, lon = FAZENDAS[fazenda_id]

    return {
        "device_id": f"ESP32-TE-{device_idx+1:02d}",
        "fazenda_id": fazenda_id,
        "trator_id": device_idx + 1,
        "ts": int(time.time()),
        "fw": "1.0.0-sim",
        "leituras": {
            "temperatura_c": temp,
            "umidade_pct": umid,
            "luminosidade": lum,
            "vibracao": round(vib, 3),
            # magnitude na escala do acelerometro (9,80665 = repouso), que e a
            # feature vibracao_magnitude do modelo
            "vibracao_magnitude": round(9.80665 + vib * 10.0, 2),
            "inclinacao_graus": round(vib * 45, 1),
            "presenca": random.random() < 0.85,
            "obstaculo": random.random() < 0.05,
            "botao_emergencia": random.random() < 0.01,
        },
        "gps": {"lat": round(lat + random.gauss(0, 0.004), 6),
                "lon": round(lon + random.gauss(0, 0.004), 6)},
        "rssi": random.randint(-80, -45),
        "_cenario": nome,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://localhost:8080/ingest")
    ap.add_argument("--api-key", default="troque-esta-chave")
    ap.add_argument("--devices", type=int, default=3)
    ap.add_argument("--intervalo", type=float, default=3.0)
    ap.add_argument("--n", type=int, default=0, help="0 = infinito")
    ap.add_argument("--cenario", default="aleatorio", choices=list(CENARIOS))
    ap.add_argument("--dry", action="store_true", help="só imprime o JSON")
    a = ap.parse_args()

    print(f"→ {a.url}  |  {a.devices} device(s)  |  cenário: {a.cenario}")
    tick, enviadas = 0, 0
    try:
        while a.n == 0 or enviadas < a.n:
            for d in range(a.devices):
                payload = gerar(d, tick, a.cenario)
                cen = payload.pop("_cenario")
                if a.dry:
                    print(json.dumps(payload, ensure_ascii=False)); enviadas += 1; continue
                try:
                    r = requests.post(a.url, json=payload, timeout=10,
                                      headers={"x-api-key": a.api_key})
                    corpo = r.json() if r.headers.get("content-type","").startswith("application/json") else r.text[:120]
                    al = corpo.get("alertas", []) if isinstance(corpo, dict) else []
                    print(f"[{r.status_code}] {payload['device_id']} ({cen}) "
                          f"t={payload['leituras']['temperatura_c']} "
                          f"inc={payload['leituras']['inclinacao_graus']}° "
                          f"→ {', '.join(x['tipo'] for x in al) or 'sem alerta'}")
                except Exception as e:
                    print(f"[ERRO] {payload['device_id']}: {e}")
                enviadas += 1
                if a.n and enviadas >= a.n:
                    break
            tick += 1
            if a.intervalo:
                time.sleep(a.intervalo)
    except KeyboardInterrupt:
        pass
    print(f"\nTotal enviado: {enviadas}")


if __name__ == "__main__":
    main()
