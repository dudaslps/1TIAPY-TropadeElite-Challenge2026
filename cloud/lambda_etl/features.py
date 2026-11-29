"""
Tradução: leituras do ESP32  ->  as 6 features do modelo v2.

O modelo v2 (ml/treinar_modelo_v2_sinistro.py) espera exatamente, nesta ordem:

    temperatura_c         DHT22, direto
    umidade_pct           DHT22, direto
    indice_poeira         DERIVADO da umidade — o kit não tem sensor de particulado
    vibracao_magnitude    m/s², pico de uma janela de 200 ms do MPU6050
    inclinacao_graus      MPU6050, acos(|az| / magnitude) — direto
    obstaculo_detectado   módulo IR, 0/1 — direto

O QUE MUDOU DA v1 PARA A v2
    A v1 tinha só as quatro primeiras, porque o alvo dela era `falha_mecanica`.
    Inclinação e obstáculo não dizem quase nada sobre quebrar um rolamento —
    mas dizem muito sobre TOMBAR e sobre BATER, que são as outras duas causas
    de sinistro. Com o alvo corrigido para `sinistro`, as duas entraram.
    Elas já vinham no payload do ESP32 desde a v2 do hardware: o firmware não
    mudou nada para isto funcionar, só passaram a ser lidas.

As derivações abaixo são o ponto onde o hardware que você TEM encontra o
modelo que você TREINOU. Ficam num arquivo só, usado pelo ingest, pela API,
pelo ETL e pelo Flask, para os quatro não divergirem.
"""

GRAVIDADE = 9.80665      # m/s² em repouso, igual ao valor usado no treino
GANHO_VIBRACAO = 10.0    # potenciômetro no fundo de escala = +10 m/s²

FEATURES = [
    "temperatura_c",
    "umidade_pct",
    "indice_poeira",
    "vibracao_magnitude",
    "inclinacao_graus",
    "obstaculo_detectado",
]


def indice_poeira(umidade_pct):
    """Seção 18 do notebook: estimar_indice_poeira() sem o ruído.

    O ruído gaussiano existe só na GERAÇÃO do dataset sintético (para o rótulo
    não ficar determinístico). Na inferência, a própria autora chama a função
    com rng=None — então aqui é a fórmula limpa.
    """
    if umidade_pct is None:
        return None
    return max(0.0, min(100.0, 120 - 1.3 * float(umidade_pct)))


def vibracao_magnitude(leituras):
    """Magnitude da aceleracao em m/s2.

    HARDWARE v2: o MPU6050 esta instalado e o firmware manda
    `vibracao_magnitude` ja medida — esta funcao so repassa. O caminho do
    potenciometro abaixo continua aqui porque o simulador e a bancada antiga
    ainda mandam so `vibracao` (0-1), e nada deve quebrar por causa disso.

    Nota de escala, que vale saber antes de olhar um score: o MPU6050 desta
    bancada le cerca de 10,83 m/s2 parado, nao 9,81. E o sensor real tendo
    erro de escala de fabrica, nao defeito do codigo.
    """
    direto = leituras.get("vibracao_magnitude")
    if direto is not None:
        return float(direto)
    pot = leituras.get("vibracao")
    if pot is None:
        return GRAVIDADE
    return GRAVIDADE + float(pot) * GANHO_VIBRACAO


def inclinacao_graus(leituras):
    """Ângulo em relação ao plano, 0° = nivelado.

    Vem pronto do firmware (acos(|az| / magnitude) no MPU6050). Se o MPU não
    respondeu no boot, o campo não vem — e aí devolvemos None de propósito:
    o pipeline imputa a mediana do treino, que é um palpite melhor do que
    zero. Zero afirmaria "a máquina está nivelada", coisa que não sabemos.
    """
    valor = leituras.get("inclinacao_graus")
    if valor is None:
        return None
    return max(0.0, min(90.0, float(valor)))


def obstaculo_detectado(leituras):
    """0/1 do módulo infravermelho: 1 = algo a menos de ~40 cm.

    O firmware manda booleano; o modelo foi treinado com 0/1. Ausência vira
    None pelo mesmo motivo da inclinação: não sabemos, então não afirmamos.
    """
    valor = leituras.get("obstaculo")
    if valor is None:
        valor = leituras.get("obstaculo_detectado")
    if valor is None:
        return None
    if isinstance(valor, str):
        return 1 if valor.strip().lower() in ("1", "true", "sim", "t") else 0
    return 1 if valor else 0


def derivar(leituras):
    """Leituras do ESP32 -> dicionário no formato que a Lambda de ML espera."""
    u = leituras.get("umidade_pct")
    return {
        "temperatura_c": leituras.get("temperatura_c"),
        "umidade_pct": u,
        "indice_poeira": indice_poeira(u),
        "vibracao_magnitude": vibracao_magnitude(leituras),
        "inclinacao_graus": inclinacao_graus(leituras),
        "obstaculo_detectado": obstaculo_detectado(leituras),
    }


ROTULOS = {
    "temperatura_c": "Temperatura",
    "umidade_pct": "Umidade do ar",
    "indice_poeira": "Índice de poeira",
    "vibracao_magnitude": "Vibração / impacto",
    "inclinacao_graus": "Inclinação do terreno",
    "obstaculo_detectado": "Obstáculo à frente",
}

UNIDADES = {
    "temperatura_c": "°C",
    "umidade_pct": "%",
    "indice_poeira": "",
    "vibracao_magnitude": "m/s²",
    "inclinacao_graus": "°",
    "obstaculo_detectado": "",
}
