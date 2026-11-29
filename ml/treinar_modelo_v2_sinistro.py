"""
Modelo v2 — risco de SINISTRO (v1 previa apenas falha mecânica).

POR QUE EXISTE A v2
-------------------
A v1 (`reproduzir_modelo_colab.py`) treina sobre o alvo `falha_mecanica` do
notebook. A tela do dashboard, porém, se chama "Previsão de Sinistros", e as
user stories do projeto falam de colisão (US6) e de terreno (US7). Falha
mecânica é só UMA das causas de sinistro em maquinário agrícola — e nem é a
principal. Tombamento em declive é a maior causa de sinistro grave, e colisão
com obstáculo é a mais frequente em manobra.

Resultado prático na v1: inclinação e obstáculo moviam o semáforo da bancada
(regra determinística) mas não moviam o score da tela de Previsão, porque não
eram variáveis do modelo. Isso não era bug de implementação — era o modelo
respondendo a uma pergunta mais estreita do que a que a tela faz.

A v2 corrige o ALVO, não a implementação:

    sinistro = falha_mecanica  OU  tombamento  OU  colisao

O bloco de falha mecânica é importado sem uma linha de alteração de
`reproduzir_modelo_colab.py`, que por sua vez é cópia da seção 18 do notebook.
Então a parte que já estava validada continua idêntica e auditável; a v2 só
acrescenta duas causas e as duas variáveis que as medem.

AS DUAS VARIÁVEIS NOVAS JÁ SÃO MEDIDAS PELO HARDWARE ATUAL
----------------------------------------------------------
    inclinacao_graus      MPU6050, acos(|az| / magnitude) — já no payload
    obstaculo_detectado   módulo IR, 0/1                  — já no payload

Nenhuma mudança de firmware é necessária: os dois campos já saem do ESP32 e já
são aceitos pela Lambda de ingestão. O que mudou foi só quem olha para eles.

HONESTIDADE SOBRE OS PESOS
--------------------------
A base é 100% sintética, como a da v1. Os pesos de `tombamento` e `colisao`
abaixo são SUPOSIÇÕES de domínio, não estimativas a partir de sinistros reais.
Foram escolhidos a partir de três premissas que dá para defender:

  1. O risco de tombamento é desprezível em terreno quase plano e cresce
     rápido depois de um ângulo de corte. Por isso o efeito é uma dobradiça
     (`max(0, inclinacao - 10)`), e não uma reta desde zero: tratores têm um
     ângulo de estabilidade, abaixo dele o peso próprio devolve a máquina.
  2. Solo encharcado reduz aderência e derruba esse ângulo. Como o kit não tem
     sensor de solo, a umidade do ar entra como proxy — a mesma lógica que a
     v1 já usava para derivar poeira da umidade.
  3. Obstáculo detectado a menos de 40 cm de uma máquina em movimento é um
     quase-acidente, com chance alta de escalar — mais alta ainda se a máquina
     estiver vibrando muito (proxy de velocidade e terreno irregular).

Com dados reais de sinistro, estes pesos têm de ser reestimados. O que o AUC
mede aqui é se o modelo recupera a regra que gerou os dados, não se ele acerta
sinistro no mundo. Isso vale igual para a v1 e está dito em ambos os lugares.

Rode:  pip install scikit-learn pandas joblib
       python ml/treinar_modelo_v2_sinistro.py
"""
import json
import math
import os

import numpy as np

from reproduzir_modelo_colab import gerar_dataset_sintetico_falha_mecanica

AQUI = os.path.dirname(os.path.abspath(__file__))
SEMENTE = 42

# ---------------------------------------------------------------------------
# Pesos do gerador. Ver "HONESTIDADE SOBRE OS PESOS" no cabeçalho.
# ---------------------------------------------------------------------------
P_OBSTACULO        = 0.12   # fração das leituras com algo a menos de 40 cm
ESCALA_INCLINACAO  = 5.0    # gamma(2, 5) -> média ~10°, cauda até 45°
CORTE_INCLINACAO   = 10.0   # ângulo abaixo do qual tombar é desprezível

B_TOMBAMENTO       = -4.0
K_INCLINACAO       = 11.0   # peso da dobradiça de inclinação
K_SOLO_MOLHADO     = 2.2    # interação inclinação x umidade
K_VIBRACAO_TOMB    = 1.4    # terreno irregular

B_COLISAO          = -3.8
K_OBSTACULO        = 3.2
K_VIBRACAO_COLISAO = 1.8    # obstáculo + máquina rápida/sacudindo

# As 6 variáveis que o ESP32 desta bancada realmente mede ou deriva.
FEATURES_V2 = [
    "temperatura_c",
    "umidade_pct",
    "indice_poeira",
    "vibracao_magnitude",
    "inclinacao_graus",
    "obstaculo_detectado",
]

# As 4 da v1, mantidas para a comparação honesta (mesmo alvo, menos variáveis).
FEATURES_V1 = FEATURES_V2[:4]


def gerar_dataset_sintetico_sinistro(n_linhas=8000, seed=SEMENTE):
    """Dataset da v1 + duas causas novas, unidas num alvo `sinistro`."""
    base = gerar_dataset_sintetico_falha_mecanica(n_linhas=n_linhas, seed=seed)
    rng = np.random.default_rng(seed + 1)

    inclinacao_graus = np.clip(rng.gamma(2.0, ESCALA_INCLINACAO, n_linhas), 0, 45)
    obstaculo_detectado = (rng.random(n_linhas) < P_OBSTACULO).astype(int)

    # dobradiça: zero até o ângulo de corte, depois sobe linear até 1 em 45°
    declive = np.clip((inclinacao_graus - CORTE_INCLINACAO)
                      / (45.0 - CORTE_INCLINACAO), 0, 1)
    # proxy de solo encharcado a partir da umidade do ar
    solo_sem_aderencia = np.clip((base["umidade_pct"].to_numpy() - 50) / 50.0, 0, 1)
    # mesmo desvio de vibração que a v1 já usava
    desvio_vibracao = np.clip(
        np.abs(base["vibracao_magnitude"].to_numpy() - 9.80665) / 10.0, 0, 1)

    logit_tombamento = (B_TOMBAMENTO
                        + K_INCLINACAO * declive
                        + K_SOLO_MOLHADO * declive * solo_sem_aderencia
                        + K_VIBRACAO_TOMB * desvio_vibracao)
    tombamento = (rng.random(n_linhas)
                  < 1 / (1 + np.exp(-logit_tombamento))).astype(int)

    logit_colisao = (B_COLISAO
                     + K_OBSTACULO * obstaculo_detectado
                     + K_VIBRACAO_COLISAO * desvio_vibracao * obstaculo_detectado)
    colisao = (rng.random(n_linhas) < 1 / (1 + np.exp(-logit_colisao))).astype(int)

    falha = base["falha_mecanica"].to_numpy()

    df = base.copy()
    df["inclinacao_graus"] = inclinacao_graus.round(1)
    df["obstaculo_detectado"] = obstaculo_detectado
    df["tombamento"] = tombamento
    df["colisao"] = colisao
    df["sinistro"] = (falha | tombamento | colisao).astype(int)
    return df


def _pipeline(colunas):
    from sklearn.compose import ColumnTransformer
    from sklearn.impute import SimpleImputer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import StandardScaler
    pre = ColumnTransformer([("numericas", Pipeline([
        ("imputar", SimpleImputer(strategy="median")),
        ("padronizar", StandardScaler()),
    ]), colunas)])
    return Pipeline([("pre", pre), ("modelo", LogisticRegression(
        class_weight="balanced", max_iter=1000, random_state=SEMENTE))])


def treinar(df, colunas, alvo="sinistro", verbose=True):
    from sklearn.metrics import (accuracy_score, classification_report, f1_score,
                                 precision_score, recall_score, roc_auc_score)
    from sklearn.model_selection import GridSearchCV, train_test_split

    X, y = df[colunas], df[alvo]
    X_tr, X_te, y_tr, y_te = train_test_split(X, y, test_size=0.2,
                                              random_state=SEMENTE, stratify=y)
    grid = GridSearchCV(_pipeline(colunas),
                        {"modelo__C": [0.01, 0.1, 1, 10, 100]},
                        cv=5, scoring="roc_auc", n_jobs=-1)
    grid.fit(X_tr, y_tr)
    pipe = grid.best_estimator_

    prob = pipe.predict_proba(X_te)[:, 1]
    pred = pipe.predict(X_te)
    metricas = {
        "auc_cv": float(grid.best_score_),
        "auc_holdout": float(roc_auc_score(y_te, prob)),
        "accuracy": float(accuracy_score(y_te, pred)),
        "precision": float(precision_score(y_te, pred)),
        "recall": float(recall_score(y_te, pred)),
        "f1": float(f1_score(y_te, pred)),
        "C": float(pipe.named_steps["modelo"].C),
    }
    if verbose:
        print(f"  ROC AUC (CV 5 folds): {metricas['auc_cv']:.3f}")
        print(f"  ROC AUC (holdout)   : {metricas['auc_holdout']:.3f}")
        print(f"  Accuracy {metricas['accuracy']:.3f} | "
              f"Precision {metricas['precision']:.3f} | "
              f"Recall {metricas['recall']:.3f} | F1 {metricas['f1']:.3f}")
        print(f"  melhor C: {metricas['C']}")
        print(classification_report(y_te, pred, digits=3,
                                    target_names=["sem sinistro", "com sinistro"]))

    pipe.fit(X, y)          # retreino com 100% dos dados, como a seção 24
    return pipe, metricas


def exportar(pipe, colunas, metricas, taxa_base):
    ct = pipe.named_steps["pre"].named_transformers_["numericas"]
    imputer = ct.named_steps["imputar"]
    scaler = ct.named_steps["padronizar"]
    lr = pipe.named_steps["modelo"]
    return {
        "versao": "sompo_logreg_sinistro_v2",
        "origem": "ml/treinar_modelo_v2_sinistro.py — alvo sinistro "
                  "(falha mecânica OU tombamento OU colisão). O bloco de falha "
                  "mecânica é o do notebook, importado sem alteração.",
        "substitui": "colab_logreg_falha_mecanica_v1",
        "features": colunas,
        # precisão total de propósito: arredondar introduz erro de ~1e-7 no
        # score e o export deixa de ser idêntico ao sklearn
        "medianas": [float(v) for v in imputer.statistics_],
        "medias": [float(v) for v in scaler.mean_],
        "desvios": [float(v) for v in scaler.scale_],
        "coeficientes": [float(v) for v in lr.coef_[0]],
        "intercepto": float(lr.intercept_[0]),
        "C": float(lr.C),
        "limiar": 0.5,
        "auc_cv": round(metricas["auc_cv"], 4),
        "auc_holdout": round(metricas["auc_holdout"], 4),
        "recall": round(metricas["recall"], 4),
        "precision": round(metricas["precision"], 4),
        "taxa_base_sinistro": round(float(taxa_base), 4),
        "derivacoes": {
            "indice_poeira": "clip(120 - 1.3 * umidade_pct, 0, 100)",
            "vibracao_magnitude": "pico da magnitude do MPU6050 numa janela de "
                                  "200 ms, em m/s² (9,80665 = repouso teórico)",
            "inclinacao_graus": "acos(|az| / magnitude), 0° = plano",
            "obstaculo_detectado": "módulo IR: 1 = algo a menos de ~40 cm",
        },
        "aviso": "Base 100% sintética. Os pesos das causas tombamento e colisão "
                 "são suposições de domínio, não estimativas sobre sinistros "
                 "reais. O AUC mede se o modelo recupera a regra geradora, não "
                 "acurácia no mundo.",
    }


def avaliar(m, features):
    """Mesma matemática da Lambda. Se der diferente, tem bug em um dos dois."""
    z = m["intercepto"]
    for i, nome in enumerate(m["features"]):
        x = features.get(nome)
        if x is None:
            x = m["medianas"][i]
        z += m["coeficientes"][i] * (float(x) - m["medias"][i]) / (m["desvios"][i] or 1.0)
    return 1 / (1 + math.exp(-max(-30, min(30, z))))


def entrada(temperatura_c, umidade_pct, vibracao_magnitude,
            inclinacao_graus, obstaculo):
    """As mesmas derivações que a nuvem faz (lambda_ingest/features.py)."""
    return {
        "temperatura_c": temperatura_c,
        "umidade_pct": umidade_pct,
        "indice_poeira": max(0.0, min(100.0, 120 - 1.3 * umidade_pct)),
        "vibracao_magnitude": vibracao_magnitude,
        "inclinacao_graus": inclinacao_graus,
        "obstaculo_detectado": 1 if obstaculo else 0,
    }


def main():
    import joblib

    df = gerar_dataset_sintetico_sinistro()
    print(f"Base: {len(df)} linhas | sinistro em {df['sinistro'].mean():.1%}")
    print(f"  por causa: falha mecânica {df['falha_mecanica'].mean():.1%} | "
          f"tombamento {df['tombamento'].mean():.1%} | "
          f"colisão {df['colisao'].mean():.1%}")
    print(f"  inclinação: média {df['inclinacao_graus'].mean():.1f}°, "
          f"{(df['inclinacao_graus'] >= 25).mean():.1%} acima de 25°")

    print("\n" + "=" * 70)
    print("ABLAÇÃO — o mesmo alvo e a mesma base, só mudando as variáveis")
    print("=" * 70)
    print("\n[A] as 4 variáveis da v1 (sem inclinação, sem obstáculo):")
    _, m4 = treinar(df, FEATURES_V1)
    print("[B] as 6 variáveis da v2:")
    pipe6, m6 = treinar(df, FEATURES_V2)

    print("=" * 70)
    print(f"ganho de AUC ao acrescentar inclinação e obstáculo: "
          f"{m4['auc_holdout']:.3f} -> {m6['auc_holdout']:.3f} "
          f"(+{m6['auc_holdout'] - m4['auc_holdout']:.3f} no holdout)")
    print(f"recall: {m4['recall']:.3f} -> {m6['recall']:.3f}")
    print("=" * 70)

    export = exportar(pipe6, FEATURES_V2, m6, df["sinistro"].mean())
    export["ablacao_4_features"] = {
        "features": FEATURES_V1,
        "auc_cv": round(m4["auc_cv"], 4),
        "auc_holdout": round(m4["auc_holdout"], 4),
        "recall": round(m4["recall"], 4),
    }

    # ---- prova de que o export bate com o sklearn -------------------------
    amostra = df[FEATURES_V2].sample(200, random_state=7)
    p_sk = pipe6.predict_proba(amostra)[:, 1]
    maior = max(abs(avaliar(export, linha.to_dict()) - ps)
                for (_, linha), ps in zip(amostra.iterrows(), p_sk))
    print(f"\nExport portátil x scikit-learn (200 amostras): "
          f"maior diferença {maior:.3e}")
    assert maior < 1e-12, "export divergiu do sklearn"
    print("  export é matematicamente idêntico ao pipeline treinado.")

    json.dump(export, open(os.path.join(AQUI, "modelo_export_v2.json"), "w",
                           encoding="utf-8"), indent=2, ensure_ascii=False)
    joblib.dump(pipe6, os.path.join(AQUI, "modelo_sinistro_v2.joblib"))

    contrato = {
        "versao": "3.0.0",
        "modelo": export["versao"],
        "origem": export["origem"],
        "features": FEATURES_V2,
        "descricao": {
            "temperatura_c": "DHT22, graus Celsius — direto do ESP32",
            "umidade_pct": "DHT22, umidade relativa 0-100 — direto do ESP32",
            "indice_poeira": "DERIVADO: clip(120 - 1.3 * umidade_pct, 0, 100) — "
                             "o kit não tem sensor de particulado",
            "vibracao_magnitude": "m/s², pico de uma janela de 200 ms do MPU6050. "
                                  "9,80665 = repouso teórico; esta bancada lê ~10,83 parada",
            "inclinacao_graus": "graus a partir do plano, acos(|az| / magnitude) "
                                "no MPU6050 — direto do ESP32",
            "obstaculo_detectado": "0/1 do módulo IR: 1 = algo a menos de ~40 cm",
        },
        "alvo": "sinistro (0/1) — falha mecânica OU tombamento OU colisão",
        "limiar": 0.5,
        "faixas": {"BAIXO": "< 40", "MEDIO": "40 a 69", "ALTO": ">= 70"},
    }
    json.dump(contrato, open(os.path.join(AQUI, "feature_contract_v2.json"), "w",
                             encoding="utf-8"), indent=2, ensure_ascii=False)

    # ---- cenários de bancada ---------------------------------------------
    print("\nCenários da bancada (24,1 °C / 63,5% de umidade, como na sala):")
    for nome, incl, obst, vib in [
        ("placa parada, plana",        2, False, 10.88),
        ("inclinada 10°",             10, False, 10.88),
        ("inclinada 20°",             20, False, 10.88),
        ("inclinada 25° (= a regra)", 25, False, 10.88),
        ("inclinada 35°",             35, False, 10.88),
        ("inclinada 45°",             45, False, 10.88),
        ("só a mão na frente do IR",   2, True,  10.88),
        ("mão + inclinada 25°",       25, True,  10.88),
        ("mão + inclinada 40°",       40, True,  10.88),
        ("sacudindo (pico 16)",        2, False, 16.00),
        ("inclinada 40° + sacudindo", 40, False, 16.00),
    ]:
        s = avaliar(export, entrada(24.1, 63.5, vib, incl, obst)) * 100
        faixa = "ALTO" if s >= 70 else "MEDIO" if s >= 40 else "BAIXO"
        print(f"  {nome:<28s} {s:5.1f}%  {faixa}")

    print(f"\nGerados em {AQUI}:")
    print("  modelo_export_v2.json")
    print("  feature_contract_v2.json")
    print("  modelo_sinistro_v2.joblib")


if __name__ == "__main__":
    main()
