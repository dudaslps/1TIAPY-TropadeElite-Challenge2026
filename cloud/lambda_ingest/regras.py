"""Regras determinísticas de alerta.

Ficam DUPLICADAS de propósito no gateway (gateway/gateway.py) e aqui:
o ESP precisa de resposta em milissegundos mesmo com a internet caída.
Se mudar uma regra, mude nos dois — o teste tests/test_regras.py compara.
"""

LIMITES = {
    "inclinacao_alta": 25.0,
    "inclinacao_media": 15.0,
    "temperatura_alta": 38.0,
    "umidade_minima": 30.0,
    "vibracao_alta": 0.8,
}


def avaliar(leituras: dict) -> list:
    out = []
    inc = leituras.get("inclinacao_graus") or 0
    if inc >= LIMITES["inclinacao_alta"]:
        out.append(_a("Risco de tombamento", "Alta",
                      f"Inclinação {inc:.0f}° acima do limite de {LIMITES['inclinacao_alta']:.0f}°"))
    elif inc >= LIMITES["inclinacao_media"]:
        out.append(_a("Inclinação elevada", "Média", f"Inclinação {inc:.0f}°"))

    t = leituras.get("temperatura_c")
    if t is not None and t >= LIMITES["temperatura_alta"]:
        out.append(_a("Temperatura alta", "Alta", f"{t:.0f}°C acima do ideal"))

    u = leituras.get("umidade_pct")
    if u is not None and u < LIMITES["umidade_minima"]:
        out.append(_a("Solo seco", "Média", f"Umidade {u:.0f}% abaixo de 40%"))

    v = leituras.get("vibracao")
    if v is not None and v >= LIMITES["vibracao_alta"]:
        out.append(_a("Vibração anormal", "Alta", f"Vibração {v:.2f} — possível falha mecânica"))

    if leituras.get("obstaculo"):
        out.append(_a("Obstáculo detectado", "Média", "Sensor IR acionado à frente do equipamento"))

    if leituras.get("botao_emergencia"):
        out.append(_a("Emergência acionada", "Alta", "Botão de emergência pressionado pelo operador"))

    return out


def _a(tipo, nivel, descricao):
    return {"tipo": tipo, "nivel": nivel, "descricao": descricao}
