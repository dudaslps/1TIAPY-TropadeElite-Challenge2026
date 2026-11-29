"""
Avaliador do modelo exportado — Python puro, sem scikit-learn.

Reproduz, na mão, o pipeline do notebook do grupo:
    SimpleImputer(strategy="median") -> StandardScaler -> LogisticRegression

Como o modelo final é linear, isto não é aproximação: dá o mesmo número que
o predict_proba do scikit-learn até a 16ª casa decimal. A prova está em
ml/reproduzir_modelo_colab.py, que compara os dois a cada geração.

Este arquivo é compartilhado por três lugares (Lambda de ML, Lambda de API e
o Flask local), para os três nunca darem scores diferentes.
"""
import json
import math

LIMIAR_ALTO = 70
LIMIAR_MEDIO = 40

RECOMENDACOES = {
    "inclinacao_graus": "Sair do declive antes de seguir: em terreno inclinado o "
                        "risco de tombamento cresce rápido depois do ângulo de "
                        "estabilidade, e é a causa de sinistro mais grave da "
                        "operação. Se o solo estiver úmido, reduzir ainda mais.",
    "obstaculo_detectado": "Obstáculo a menos de 40 cm da máquina: reduzir a "
                           "velocidade e contornar. Se houver pessoa na área, "
                           "parar a operação até liberar o campo.",
    "vibracao_magnitude": "Parar o equipamento e verificar rolamentos, implemento e "
                          "acúmulo de terra — vibração é o indicador mais direto de "
                          "problema mecânico (peso 0,25 na geração do dataset).",
    "temperatura_c": "Interromper a operação nas horas mais quentes e checar o "
                     "arrefecimento — estresse térmico acelera o desgaste.",
    "indice_poeira": "Ar seco com muita poeira em suspensão: revisar filtro de ar e "
                     "vedação dos rolamentos antes do próximo turno.",
    "umidade_pct": "Umidade fora da faixa usual — reavaliar a janela de operação.",
}


def carregar(caminho):
    with open(caminho, "r", encoding="utf-8") as f:
        return json.load(f)


def prever(m, features):
    """features: dict com os nomes do contrato. Ausente vira a mediana do treino."""
    contribs, z = [], m["intercepto"]
    for i, nome in enumerate(m["features"]):
        bruto = features.get(nome)
        imputado = bruto is None
        x = float(m["medianas"][i] if imputado else bruto)
        zi = (x - m["medias"][i]) / (m["desvios"][i] or 1.0)
        parte = m["coeficientes"][i] * zi
        z += parte
        contribs.append({"fator": nome, "valor": round(x, 3),
                         "contribuicao": round(parte, 4), "imputado": imputado})
    p = 1.0 / (1.0 + math.exp(-max(-30, min(30, z))))
    contribs.sort(key=lambda c: -abs(c["contribuicao"]))
    score = int(round(p * 100))
    return {
        "probabilidade_sinistro": round(p, 4),
        "score": score,
        "classe": classe(score),
        "fatores": contribs,
        "modelo": m.get("versao", "portatil"),
        "recomendacao": recomendar(score, contribs),
    }


def classe(score):
    return "ALTO" if score >= LIMIAR_ALTO else "MEDIO" if score >= LIMIAR_MEDIO else "BAIXO"


def recomendar(score, contribs):
    if score < LIMIAR_MEDIO:
        return "Operação dentro dos parâmetros. Manter monitoramento padrão."
    # o fator que mais EMPURRA o risco para cima, não o de maior módulo
    positivos = [c for c in contribs if c["contribuicao"] > 0]
    principal = positivos[0]["fator"] if positivos else ""
    base = RECOMENDACOES.get(principal, "Acionar o supervisor para inspeção do equipamento.")
    return ("RISCO ALTO — " if score >= LIMIAR_ALTO else "Atenção — ") + base
