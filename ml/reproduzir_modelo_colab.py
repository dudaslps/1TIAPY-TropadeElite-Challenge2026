"""
Reproduz EXATAMENTE o modelo de risco de sinistro do notebook do grupo
(modelo_risco_sinistro_esp32_sprint.ipynb, Partes 2 e 3) e o exporta para a
Lambda.

Por que reproduzir em vez de só carregar o .joblib:
  O dataset sintético da seção 18 é 100% determinístico (seed=42) e o modelo
  final é uma LogisticRegression sobre StandardScaler. Isso significa que dá
  para regenerar o MESMO modelo aqui e exportar os coeficientes exatos —
  a Lambda passa a calcular o mesmo número que o notebook, sem aproximação,
  sem scikit-learn e sem layer. O .joblib continua sendo gerado, para quem
  preferir o caminho com layer ou SageMaker.

O que é copiado do notebook, sem alterar nada:
  - estimar_indice_poeira()                     (seção 18)
  - gerar_dataset_sintetico_falha_mecanica()    (seção 18)
  - COLUNAS_FEATURES_MECANICO_DISPONIVEIS       (seção 23)
  - o pipeline Imputer(median) -> StandardScaler -> LogisticRegression
  - a comparação LogReg x RandomForest, o GridSearchCV em C
  - o retreino final com 100% dos dados (seção 24)

Rode:  pip install scikit-learn pandas joblib
       python ml/reproduzir_modelo_colab.py
"""
import json
import math
import os

import numpy as np
import pandas as pd

AQUI = os.path.dirname(os.path.abspath(__file__))
SEMENTE = 42

# ---------------------------------------------------------------------------
# Seção 18 do notebook — copiado sem alteração
# ---------------------------------------------------------------------------
def estimar_indice_poeira(umidade_pct, rng=None):
    """Proxy sintético de poeira a partir da umidade: ar mais seco tende a
    suspender mais poeira no campo."""
    ruido = rng.normal(0, 6, size=len(umidade_pct)) if rng is not None else 0
    return np.clip(120 - 1.3 * np.asarray(umidade_pct) + ruido, 0, 100)


def gerar_dataset_sintetico_falha_mecanica(n_linhas=8000, seed=42):
    rng = np.random.default_rng(seed)

    temperatura_c = rng.uniform(15, 42, n_linhas)
    umidade_pct = rng.uniform(10, 95, n_linhas)
    indice_poeira = estimar_indice_poeira(umidade_pct, rng)

    vibracao_magnitude = np.full(n_linhas, 9.80665) + rng.normal(0, 0.3, n_linhas)
    houve_impacto = rng.random(n_linhas) < 0.15
    vibracao_magnitude[houve_impacto] += rng.uniform(3, 10, houve_impacto.sum())

    nivel_combustivel_pct = rng.uniform(5, 100, n_linhas)
    eficiencia_motor_pct = np.clip(rng.beta(8, 2, n_linhas) * 60 + 40, 40, 100)
    condicao_chassi_indice = np.clip(rng.beta(8, 2, n_linhas), 0, 1)
    horas_operacao_continua = rng.uniform(0, 12, n_linhas)

    velocidade_kmh = rng.uniform(3, 12, n_linhas)
    rotacao_esperada_rpm = velocidade_kmh / 3.6 / (np.pi * 1.8) * 60
    anomalia_rotacao_pct = np.abs(rng.normal(0, 5, n_linhas))
    patinou_ou_bloqueou = rng.random(n_linhas) < 0.10
    anomalia_rotacao_pct[patinou_ou_bloqueou] += rng.uniform(20, 60, patinou_ou_bloqueou.sum())
    rotacao_rodas_rpm = rotacao_esperada_rpm * (1 - anomalia_rotacao_pct / 100)

    calor_normalizado = np.clip((temperatura_c - 20) / (45 - 20), 0, 1)
    poeira_normalizada = indice_poeira / 100
    desvio_vibracao = np.clip(np.abs(vibracao_magnitude - 9.80665) / 10, 0, 1)
    eficiencia_degradada = 1 - (eficiencia_motor_pct - 40) / 60
    chassi_degradado = 1 - condicao_chassi_indice
    anomalia_normalizada = np.clip(anomalia_rotacao_pct / 60, 0, 1)
    combustivel_critico = (nivel_combustivel_pct < 10).astype(float)

    logit = (
        -5.5
        + 12.0 * (0.20 * calor_normalizado
                  + 0.15 * poeira_normalizada
                  + 0.25 * desvio_vibracao
                  + 0.15 * eficiencia_degradada
                  + 0.15 * chassi_degradado
                  + 0.07 * anomalia_normalizada
                  + 0.03 * combustivel_critico)
        + rng.normal(0, 0.05, n_linhas)
    )
    probabilidade_real = 1 / (1 + np.exp(-logit))
    falha_mecanica = (rng.random(n_linhas) < probabilidade_real).astype(int)

    return pd.DataFrame({
        "temperatura_c": temperatura_c.round(1),
        "umidade_pct": umidade_pct.round(1),
        "indice_poeira": indice_poeira.round(1),
        "vibracao_magnitude": vibracao_magnitude.round(2),
        "nivel_combustivel_pct": nivel_combustivel_pct.round(1),
        "eficiencia_motor_pct": eficiencia_motor_pct.round(1),
        "condicao_chassi_indice": condicao_chassi_indice.round(3),
        "rotacao_rodas_rpm": rotacao_rodas_rpm.round(1),
        "anomalia_rotacao_pct": anomalia_rotacao_pct.round(1),
        "horas_operacao_continua": horas_operacao_continua.round(2),
        "falha_mecanica": falha_mecanica,
    })


# Seção 23 — as 4 variáveis que o firmware realmente mede
COLUNAS_FEATURES_MECANICO_DISPONIVEIS = [
    "temperatura_c", "umidade_pct", "indice_poeira", "vibracao_magnitude",
]


def main():
    from sklearn.compose import ColumnTransformer
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.impute import SimpleImputer
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import (classification_report, roc_auc_score,
                                 accuracy_score, precision_score, recall_score, f1_score)
    from sklearn.model_selection import GridSearchCV, cross_val_score, train_test_split
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import StandardScaler
    import joblib

    df_mecanico = gerar_dataset_sintetico_falha_mecanica()
    print(f"Taxa de falha simulada: {df_mecanico['falha_mecanica'].mean():.1%}")

    X = df_mecanico[COLUNAS_FEATURES_MECANICO_DISPONIVEIS]
    y = df_mecanico["falha_mecanica"]
    X_tr, X_te, y_tr, y_te = train_test_split(X, y, test_size=0.2,
                                              random_state=SEMENTE, stratify=y)

    pre = ColumnTransformer(transformers=[
        ("numericas", Pipeline([
            ("imputar", SimpleImputer(strategy="median")),
            ("padronizar", StandardScaler()),
        ]), COLUNAS_FEATURES_MECANICO_DISPONIVEIS),
    ])

    candidatos = {
        "regressao_logistica": LogisticRegression(class_weight="balanced",
                                                  max_iter=1000, random_state=SEMENTE),
        "random_forest": RandomForestClassifier(n_estimators=300, max_depth=8,
                                                class_weight="balanced",
                                                random_state=SEMENTE, n_jobs=-1),
    }
    grades = {
        "regressao_logistica": {"modelo__C": [0.01, 0.1, 1, 10, 100]},
        "random_forest": {"modelo__n_estimators": [200, 300, 500],
                          "modelo__max_depth": [4, 8, 12, None]},
    }

    print("\nValidação cruzada (5 folds, ROC AUC):")
    resultados = {}
    for nome, modelo in candidatos.items():
        notas = cross_val_score(Pipeline([("pre", pre), ("modelo", modelo)]),
                                X_tr, y_tr, cv=5, scoring="roc_auc")
        resultados[nome] = notas
        print(f"  {nome}: {notas.mean():.3f} (+/- {notas.std():.3f})")

    melhor = max(resultados, key=lambda n: resultados[n].mean())
    print(f"  modelo escolhido: {melhor}")

    grid = GridSearchCV(Pipeline([("pre", pre), ("modelo", candidatos[melhor])]),
                        param_grid=grades[melhor], cv=5, scoring="roc_auc", n_jobs=-1)
    grid.fit(X_tr, y_tr)
    pipeline = grid.best_estimator_
    print(f"  melhores hiperparâmetros: {grid.best_params_}")
    print(f"  ROC AUC (CV, tunado): {grid.best_score_:.3f}")

    prob_te = pipeline.predict_proba(X_te)[:, 1]
    pred_te = pipeline.predict(X_te)
    print("\nHoldout (teste):")
    print(f"  Accuracy : {accuracy_score(y_te, pred_te):.3f}")
    print(f"  Precision: {precision_score(y_te, pred_te):.3f}")
    print(f"  Recall   : {recall_score(y_te, pred_te):.3f}")
    print(f"  F1       : {f1_score(y_te, pred_te):.3f}")
    print(f"  ROC AUC  : {roc_auc_score(y_te, prob_te):.3f}")
    print(classification_report(y_te, pred_te, digits=3,
                                target_names=["sem falha", "com falha"]))

    # Seção 24 — retreina com 100% do dataset
    pipeline.fit(X, y)
    joblib.dump(pipeline, os.path.join(AQUI, "modelo_risco_sinistro.joblib"))

    # ---- export portátil EXATO -------------------------------------------
    if melhor != "regressao_logistica":
        raise SystemExit("O vencedor não foi a regressão logística — "
                         "o export exato só vale para modelo linear. "
                         "Use o caminho joblib + layer (cloud/build_layer_sklearn.sh).")

    ct = pipeline.named_steps["pre"]
    interno = ct.named_transformers_["numericas"]
    imputer = interno.named_steps["imputar"]
    scaler = interno.named_steps["padronizar"]
    lr = pipeline.named_steps["modelo"]

    export = {
        "versao": "colab_logreg_falha_mecanica_v1",
        "origem": "modelo_risco_sinistro_esp32_sprint.ipynb — Parte 3, seções 23 a 25",
        "features": COLUNAS_FEATURES_MECANICO_DISPONIVEIS,
        # precisão total de propósito: arredondar aqui introduziria erro de
        # ~1e-7 no score e o export deixaria de ser idêntico ao sklearn
        "medianas": [float(v) for v in imputer.statistics_],
        "medias": [float(v) for v in scaler.mean_],
        "desvios": [float(v) for v in scaler.scale_],
        "coeficientes": [float(v) for v in lr.coef_[0]],
        "intercepto": float(lr.intercept_[0]),
        "C": float(lr.C),
        "limiar": 0.5,
        "auc_holdout": round(float(roc_auc_score(y_te, prob_te)), 4),
        "derivacoes": {
            "indice_poeira": "clip(120 - 1.3 * umidade_pct, 0, 100)",
            "vibracao_magnitude": "9.80665 + vibracao_pot * 10.0  (pot. 10K no lugar do MPU6050)",
        },
    }
    caminho = os.path.join(AQUI, "modelo_export_v1.json")
    json.dump(export, open(caminho, "w", encoding="utf-8"), indent=2, ensure_ascii=False)

    # ---- prova de que o export bate com o sklearn ------------------------
    print("\nConferência export portátil x scikit-learn (10 amostras):")
    amostra = X.sample(10, random_state=7)
    p_sk = pipeline.predict_proba(amostra)[:, 1]
    maior_erro = 0.0
    for (_, linha), ps in zip(amostra.iterrows(), p_sk):
        pp = avaliar(export, linha.to_dict())
        maior_erro = max(maior_erro, abs(pp - ps))
    print(f"  maior diferença absoluta: {maior_erro:.3e}")
    assert maior_erro < 1e-12, "export divergiu do sklearn"
    print("  export é matematicamente idêntico ao pipeline do notebook.")

    print("\nCenários (do jeito que vão chegar do ESP32):")
    for nome, t, u, vib_pot in [
        ("parado, ameno",     26, 62, 0.05),
        ("operando, calor",   36, 30, 0.35),
        ("solavanco forte",   34, 28, 0.75),
        ("crítico",           41, 18, 0.95),
    ]:
        f = derivar(t, u, vib_pot)
        print(f"  {nome:18s} poeira={f['indice_poeira']:5.1f} "
              f"vib={f['vibracao_magnitude']:5.2f} m/s²  ->  score {avaliar(export, f)*100:5.1f}")

    print(f"\nGerados em {AQUI}:\n  modelo_export_v1.json\n  modelo_risco_sinistro.joblib")


def derivar(temperatura_c, umidade_pct, vibracao_pot):
    """As mesmas derivações que a nuvem faz (cloud/lambda_ingest/features.py)."""
    return {
        "temperatura_c": temperatura_c,
        "umidade_pct": umidade_pct,
        "indice_poeira": max(0.0, min(100.0, 120 - 1.3 * umidade_pct)),
        "vibracao_magnitude": 9.80665 + vibracao_pot * 10.0,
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


if __name__ == "__main__":
    main()
