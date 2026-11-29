#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# Sobe TODA a parte serverless da AWS em um comando.
# Pré-requisitos: AWS CLI configurada (aws configure) e SAM CLI instalada.
#   Windows: winget install Amazon.SAM-CLI
#   Mac:     brew install aws-sam-cli
# ---------------------------------------------------------------------------
set -euo pipefail
cd "$(dirname "$0")"

echo "NOTA: no Windows use  python deploy_aws.py  (nao precisa de bash)."


PILHA="${PILHA:-sompo-tropa-elite}"
REGIAO="${REGIAO:-us-east-1}"
CHAVE="${CHAVE:-troque-esta-chave}"

echo "==> Copiando o modelo de ML para dentro da Lambda"
cp ../ml/modelo_export.json    lambda_ml/
cp ../ml/modelo_export.json    lambda_api/
cp ../ml/feature_contract.json lambda_ml/

echo "==> sam build"
sam build

echo "==> sam deploy"
sam deploy \
  --stack-name "$PILHA" \
  --region "$REGIAO" \
  --capabilities CAPABILITY_IAM \
  --resolve-s3 \
  --no-confirm-changeset \
  --parameter-overrides \
      IngestApiKey="$CHAVE" \
      DbHost="${DB_HOST:-}" \
      DbUser="${DB_USER:-postgres}" \
      DbPassword="${DB_PASSWORD:-}" \
      DbName="${DB_NAME:-sompo}"

echo
echo "==> Outputs (anote estes valores):"
aws cloudformation describe-stacks --stack-name "$PILHA" --region "$REGIAO" \
  --query 'Stacks[0].Outputs[].{Chave:OutputKey,Valor:OutputValue}' --output table
