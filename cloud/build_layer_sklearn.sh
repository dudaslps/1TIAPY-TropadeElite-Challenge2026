#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# SÓ PRECISA DISTO se você quiser rodar o .joblib do Colab tal e qual na Lambda.
# O caminho padrão (modelo_export.json em Python puro) NÃO precisa de layer.
#
# Constrói a layer dentro da imagem oficial da Lambda, senão o numpy compilado
# no seu Windows/Mac não roda no Linux da AWS ("invalid ELF header").
# Requer Docker.
# ---------------------------------------------------------------------------
set -euo pipefail
REGIAO="${REGIAO:-us-east-1}"
rm -rf layer_build && mkdir -p layer_build/python

docker run --rm --entrypoint /bin/bash \
  -v "$PWD/layer_build":/out public.ecr.aws/lambda/python:3.12 -c "
    pip install --no-cache-dir scikit-learn==1.5.2 joblib==1.4.2 -t /out/python &&
    find /out/python -name '*.pyc' -delete &&
    find /out/python -name 'tests' -type d -exec rm -rf {} + 2>/dev/null || true"

cd layer_build && zip -qr ../sklearn_layer.zip python && cd ..
echo "Tamanho: $(du -h sklearn_layer.zip | cut -f1)  (limite: 250 MB descompactado)"

ARN=$(aws lambda publish-layer-version --region "$REGIAO" \
  --layer-name sompo-sklearn \
  --zip-file fileb://sklearn_layer.zip \
  --compatible-runtimes python3.12 \
  --query LayerVersionArn --output text)

echo "Layer publicada: $ARN"
echo
echo "Agora, no template.yaml, dentro de FuncaoMl adicione:"
echo "      Layers: [$ARN]"
echo "e troque a variável de ambiente para: MODELO_JOBLIB: modelo_sinistro.joblib"
