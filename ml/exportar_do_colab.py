"""
COLE ESTE BLOCO NO FINAL DO SEU NOTEBOOK DO COLAB.

Ele pega o SEU modelo já treinado e gera os arquivos que a nuvem consome,
sem você precisar retreinar nada aqui.

Pré-condições no notebook:
    modelo   -> seu estimador scikit-learn já treinado (.fit feito)
    X_treino -> a matriz de treino (numpy array ou DataFrame)
    FEATURES -> a lista com os nomes das colunas, NA MESMA ORDEM de X_treino
"""

CODIGO_PARA_O_COLAB = r'''
# ===================== EXPORTAR PARA A AWS (SOMPO) ==========================
import json, joblib, numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import roc_auc_score

# 1) AJUSTE ESTES TRÊS NOMES para os do seu notebook -------------------------
modelo   = modelo            # seu estimador treinado
X_treino = X_train           # matriz/DataFrame de treino
y_treino = y_train
FEATURES = ["temperatura_c","umidade_pct","vibracao","inclinacao_graus",
            "luminosidade_norm","horas_operacao","chuva_mm"]
# ---------------------------------------------------------------------------

X = np.asarray(X_treino, dtype=float)
assert X.shape[1] == len(FEATURES), (
    f"Seu X tem {X.shape[1]} colunas mas FEATURES tem {len(FEATURES)}. "
    "Ajuste a lista FEATURES (e depois ml/feature_contract.json no projeto).")

# 2) Artefato 1: o modelo original, para SageMaker / Lambda com layer
joblib.dump(modelo, "modelo_sinistro.joblib")

# 3) Artefato 2: export portátil (roda na Lambda SEM dependência nenhuma).
#    Aproxima o seu modelo por uma regressão logística treinada nas MESMAS
#    probabilidades que ele prevê (destilação). Fica fiel e interpretável.
sc = StandardScaler().fit(X)
p_professor = modelo.predict_proba(X)[:, 1]
y_destilado = (p_professor > 0.5).astype(int)
lr = LogisticRegression(max_iter=3000, class_weight="balanced")
lr.fit(sc.transform(X), y_destilado)

fidelidade = roc_auc_score(y_destilado, lr.predict_proba(sc.transform(X))[:,1])
print(f"Fidelidade do export portátil ao seu modelo (AUC): {fidelidade:.3f}")
if fidelidade < 0.90:
    print("ATENÇÃO: fidelidade baixa. Prefira o caminho joblib + layer sklearn.")

export = {
  "versao": "colab_v1",
  "features": FEATURES,
  "medias":  [round(float(v),6) for v in sc.mean_],
  "desvios": [round(float(v),6) for v in sc.scale_],
  "coeficientes": [round(float(v),6) for v in lr.coef_[0]],
  "intercepto": round(float(lr.intercept_[0]),6),
  "fidelidade_auc": round(float(fidelidade),4),
}
with open("modelo_export.json","w",encoding="utf-8") as f:
    json.dump(export, f, indent=2, ensure_ascii=False)

with open("feature_contract.json","w",encoding="utf-8") as f:
    json.dump({"versao":"1.0.0","features":FEATURES}, f, indent=2)

# 4) Baixar para o seu computador
from google.colab import files
files.download("modelo_export.json")
files.download("modelo_sinistro.joblib")
files.download("feature_contract.json")
print("Pronto. Copie os 3 arquivos para cloud/lambda_ml/ do projeto.")
# ===========================================================================
'''

if __name__ == "__main__":
    print(CODIGO_PARA_O_COLAB)
