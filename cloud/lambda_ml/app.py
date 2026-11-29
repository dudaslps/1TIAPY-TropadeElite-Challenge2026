"""
Lambda sompo-ml — inferência de risco de sinistro.

Suporta 3 formas de carregar o modelo, na ordem em que tenta:

  1) MODELO PORTÁTIL (padrão, recomendado para começar)
     Os coeficientes EXATOS do pipeline do notebook (modelo_export.json),
     avaliados em Python puro. Como o modelo final do grupo é uma
     LogisticRegression sobre StandardScaler, o export não é aproximação:
     dá o mesmo número que o predict_proba do scikit-learn até a 16ª casa.
     ZERO dependências: nada de layer, nada de Docker, zip de 20 KB, e a
     contribuição de cada feature sai de graça — é o que alimenta a coluna
     "Peso" da tela de Previsão de Sinistros.

  2) JOBLIB + SCIKIT-LEARN  (se você quiser rodar o modelo do Colab tal e qual)
     Precisa de uma layer com scikit-learn. Veja cloud/build_layer_sklearn.sh.
     Ligue com MODELO_JOBLIB=modelo_risco_sinistro.joblib

  3) SAGEMAKER SERVERLESS   (se o modelo for grande / for exigência do trabalho)
     Ligue com SAGEMAKER_ENDPOINT=nome-do-endpoint

Variáveis de ambiente:
  MODELO_JSON        caminho do export portátil   (padrão modelo_export.json)
  MODELO_JOBLIB      caminho do .joblib           (opcional; modelo_risco_sinistro.joblib)
  MODELO_S3          s3://bucket/chave            (opcional, baixa no cold start)
  SAGEMAKER_ENDPOINT nome do endpoint             (opcional)
"""
import json
import os

import modelo_portatil

MODELO_JSON = os.environ.get("MODELO_JSON", "modelo_export.json")
MODELO_JOBLIB = os.environ.get("MODELO_JOBLIB", "").strip()
MODELO_S3 = os.environ.get("MODELO_S3", "").strip()
SAGEMAKER_ENDPOINT = os.environ.get("SAGEMAKER_ENDPOINT", "").strip()

CORS = {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"}

_modelo = None          # cache entre invocações quentes
_tipo = None


def _resp(status, corpo):
    return {"statusCode": status, "headers": CORS,
            "body": json.dumps(corpo, ensure_ascii=False)}


def _baixar_s3(uri, destino="/tmp/modelo"):
    import boto3
    _, _, resto = uri.partition("s3://")
    bucket, _, chave = resto.partition("/")
    destino = destino + os.path.splitext(chave)[1]
    boto3.client("s3").download_file(bucket, chave, destino)
    return destino


def carregar():
    global _modelo, _tipo
    if _modelo is not None or _tipo == "sagemaker":
        return

    if SAGEMAKER_ENDPOINT:
        _tipo = "sagemaker"
        return

    if MODELO_JOBLIB:
        import joblib
        caminho = _baixar_s3(MODELO_S3) if MODELO_S3 else MODELO_JOBLIB
        _modelo = joblib.load(caminho)
        _tipo = "joblib"
        return

    caminho = MODELO_JSON
    if MODELO_S3 and MODELO_S3.endswith(".json"):
        caminho = _baixar_s3(MODELO_S3)
    with open(caminho, "r", encoding="utf-8") as f:
        _modelo = json.load(f)
    _tipo = "portatil"


# --------------------------------------------------------------------------
# Modelo portátil: regressão logística padronizada, avaliada à mão.
#   z = intercepto + Σ coef_i * (x_i - media_i) / desvio_i
#   p = 1 / (1 + e^-z)
# A parcela coef_i * z_i de cada feature é exatamente a "contribuição".
# --------------------------------------------------------------------------
def prever_portatil(features):
    return modelo_portatil.prever(_modelo, features)


def prever_joblib(features):
    """Caminho alternativo: o .joblib do notebook rodando com scikit-learn de
    verdade (exige a layer de cloud/build_layer_sklearn.sh)."""
    import pandas as pd
    ordem = _modelo_features()
    linha = pd.DataFrame([{n: features.get(n) for n in ordem}])
    p = float(_modelo.predict_proba(linha)[0][1])
    score = int(round(p * 100))
    contribs = [{"fator": n, "valor": features.get(n), "contribuicao": None} for n in ordem]
    return {"probabilidade_sinistro": round(p, 4), "score": score,
            "classe": modelo_portatil.classe(score), "fatores": contribs,
            "modelo": os.environ.get("MODELO_VERSAO", "joblib_notebook"),
            "recomendacao": modelo_portatil.recomendar(score, contribs)}


def _modelo_features():
    caminho = os.environ.get("FEATURE_CONTRACT", "feature_contract.json")
    try:
        with open(caminho) as f:
            return json.load(f)["features"]
    except Exception:
        return ["temperatura_c", "umidade_pct", "indice_poeira", "vibracao_magnitude"]


def prever_sagemaker(features):
    import boto3
    ordem = _modelo_features()
    linha = ",".join(str(float(features.get(n, 0.0))) for n in ordem)
    r = boto3.client("sagemaker-runtime").invoke_endpoint(
        EndpointName=SAGEMAKER_ENDPOINT, ContentType="text/csv", Body=linha)
    p = float(json.loads(r["Body"].read()).get("probabilidade", 0))
    score = int(round(p * 100))
    return {"probabilidade_sinistro": round(p, 4), "score": score,
            "classe": modelo_portatil.classe(score), "fatores": [],
            "modelo": f"sagemaker:{SAGEMAKER_ENDPOINT}",
            "recomendacao": modelo_portatil.recomendar(score, [])}


def handler(event, context):
    metodo = (event.get("requestContext", {}).get("http", {}).get("method")
              or event.get("httpMethod", "POST"))
    if metodo == "OPTIONS":
        return {"statusCode": 204, "headers": {
            **CORS, "Access-Control-Allow-Headers": "content-type,authorization",
            "Access-Control-Allow-Methods": "POST,OPTIONS"}}

    try:
        corpo = event.get("body")
        dados = json.loads(corpo) if isinstance(corpo, str) else (corpo or event)
        features = dados.get("features") or {}
        if not features:
            return _resp(400, {"erro": "campo 'features' obrigatório"})

        carregar()
        if _tipo == "sagemaker":
            r = prever_sagemaker(features)
        elif _tipo == "joblib":
            r = prever_joblib(features)
        else:
            r = prever_portatil(features)

        r["origem"] = "lambda"
        r["fatores"] = r.get("fatores", [])[:5]
        return _resp(200, r)
    except Exception as e:
        print("[ml] erro:", repr(e))
        return _resp(500, {"erro": str(e)})
