"""
Treina o modelo de previsão de sinistro e gera os DOIS artefatos:

  modelo_sinistro.joblib  -> o modelo "de verdade" (GradientBoosting), para
                             SageMaker ou Lambda com layer de scikit-learn
  modelo_export.json      -> export portátil (regressão logística padronizada)
                             que a Lambda roda em Python puro, sem dependência

Rode:  pip install scikit-learn pandas joblib
       python treinar_modelo.py

Se você JÁ TEM o modelo do Colab: não precisa treinar de novo. Use
ml/exportar_do_colab.py, que gera o modelo_export.json a partir do SEU modelo.
"""
import json
import math
import os

import numpy as np

CONTRATO = json.load(open(os.path.join(os.path.dirname(__file__),
                                       "feature_contract.json"), encoding="utf-8"))
FEATURES = CONTRATO["features"]
SEMENTE = 42


def gerar_dados(n=8000):
    """Dados sintéticos com uma relação de risco fisicamente plausível.
    Serve para o pipeline rodar hoje; troque pelo seu dataset real."""
    rng = np.random.default_rng(SEMENTE)

    temperatura = rng.normal(29, 5, n).clip(10, 48)
    umidade = rng.normal(55, 18, n).clip(5, 99)
    vibracao = rng.beta(2, 5, n)                       # concentrada em valores baixos
    inclinacao = (vibracao * 45 + rng.normal(0, 3, n)).clip(0, 45)
    lum = rng.uniform(0, 1, n)
    horas = rng.gamma(3, 2, n).clip(0, 14)
    chuva = (rng.exponential(3, n) * (rng.random(n) < 0.3)).clip(0, 80)

    # log-odds "verdadeiro" do sinistro
    z = (-6.2
         + 0.115 * inclinacao
         + 1.90 * vibracao
         + 0.088 * np.maximum(0, temperatura - 30)
         + 0.030 * np.maximum(0, 40 - umidade)
         + 0.155 * horas
         + 0.028 * chuva
         + 0.35 * ((inclinacao > 25) & (chuva > 5))    # interação: barranco molhado
         - 0.25 * lum)                                  # dia claro = melhor visibilidade
    p = 1 / (1 + np.exp(-z))
    y = (rng.random(n) < p).astype(int)

    X = np.column_stack([temperatura, umidade, vibracao, inclinacao, lum, horas, chuva])
    return X, y


def main():
    from sklearn.ensemble import GradientBoostingClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import classification_report, roc_auc_score
    from sklearn.model_selection import train_test_split
    from sklearn.preprocessing import StandardScaler
    import joblib

    X, y = gerar_dados()
    print(f"Base: {len(y)} amostras | positivos: {y.mean():.1%}")
    Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.25,
                                          random_state=SEMENTE, stratify=y)

    # ---- modelo principal -------------------------------------------------
    gb = GradientBoostingClassifier(n_estimators=180, max_depth=3,
                                    learning_rate=0.08, random_state=SEMENTE)
    gb.fit(Xtr, ytr)
    auc_gb = roc_auc_score(yte, gb.predict_proba(Xte)[:, 1])
    print(f"\n[GradientBoosting] AUC = {auc_gb:.3f}")
    print(classification_report(yte, gb.predict(Xte), digits=3,
                                target_names=["sem sinistro", "sinistro"]))
    joblib.dump(gb, os.path.join(os.path.dirname(__file__), "modelo_sinistro.joblib"))

    # ---- modelo portátil --------------------------------------------------
    sc = StandardScaler().fit(Xtr)
    lr = LogisticRegression(max_iter=2000, class_weight="balanced")
    lr.fit(sc.transform(Xtr), ytr)
    auc_lr = roc_auc_score(yte, lr.predict_proba(sc.transform(Xte))[:, 1])
    print(f"[LogisticRegression portátil] AUC = {auc_lr:.3f}")

    export = {
        "versao": f"logreg_v{CONTRATO['versao']}",
        "features": FEATURES,
        "medias": [round(float(v), 6) for v in sc.mean_],
        "desvios": [round(float(v), 6) for v in sc.scale_],
        "coeficientes": [round(float(v), 6) for v in lr.coef_[0]],
        "intercepto": round(float(lr.intercept_[0]), 6),
        "auc_validacao": round(float(auc_lr), 4),
        "auc_modelo_principal": round(float(auc_gb), 4),
    }
    destino = os.path.join(os.path.dirname(__file__), "modelo_export_legado.json")
    json.dump(export, open(destino, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    print(f"\nGerados:\n  modelo_sinistro.joblib\n  modelo_export.json")

    # ---- sanidade: 3 cenários --------------------------------------------
    print("\nTeste rápido do export portátil:")
    for nome, f in [
        ("tranquilo", dict(temperatura_c=26, umidade_pct=58, vibracao=0.10,
                           inclinacao_graus=4, luminosidade_norm=.6,
                           horas_operacao=3, chuva_mm=0)),
        ("atenção", dict(temperatura_c=34, umidade_pct=35, vibracao=0.45,
                         inclinacao_graus=20, luminosidade_norm=.4,
                         horas_operacao=8, chuva_mm=2)),
        ("crítico", dict(temperatura_c=41, umidade_pct=22, vibracao=0.85,
                         inclinacao_graus=38, luminosidade_norm=.2,
                         horas_operacao=12, chuva_mm=25)),
    ]:
        print(f"  {nome:10s} score = {avaliar(export, f)*100:5.1f}")


def avaliar(m, features):
    """Mesma matemática da Lambda — se der diferente, tem bug em um dos dois."""
    z = m["intercepto"]
    for i, nome in enumerate(m["features"]):
        x = float(features.get(nome, m["medias"][i]))
        z += m["coeficientes"][i] * (x - m["medias"][i]) / (m["desvios"][i] or 1)
    return 1 / (1 + math.exp(-max(-30, min(30, z))))


if __name__ == "__main__":
    main()
