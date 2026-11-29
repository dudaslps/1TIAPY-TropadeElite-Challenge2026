#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# Deploy no AWS Academy / Learner Lab.
#
# ANTES DE RODAR, a cada sessao do Lab:
#   1. Clique em "Start Lab" e espere o ponto ficar verde.
#   2. AWS Details -> AWS CLI -> Show. Copie o bloco inteiro para
#      ~/.aws/credentials  (Windows: C:\Users\SEU_USUARIO\.aws\credentials).
#      Ele traz aws_session_token — sem ele nada funciona.
#   3. aws sts get-caller-identity   (tem que responder com voclabs/...)
#
# Uso:
#   JWT_SECRET='...' ADMIN_KEY='...' CHAVE='...' ./deploy-learnerlab.sh
# ---------------------------------------------------------------------------
set -euo pipefail
cd "$(dirname "$0")"

echo "NOTA: no Windows use  python deploy_aws.py  (nao precisa de bash)."


PILHA="${PILHA:-sompo-tropa-elite}"
REGIAO="${REGIAO:-us-east-1}"
CHAVE="${CHAVE:-troque-esta-chave}"
JWT_SECRET="${JWT_SECRET:?defina JWT_SECRET com pelo menos 24 caracteres}"
ADMIN_KEY="${ADMIN_KEY:?defina ADMIN_KEY com pelo menos 12 caracteres}"

echo "==> Conferindo a sessao do Lab"
aws sts get-caller-identity --query Arn --output text

echo "==> Conferindo a LabRole"
aws iam get-role --role-name LabRole --query 'Role.Arn' --output text \
  || { echo "LabRole nao encontrada. Voce esta na conta certa do Lab?"; exit 1; }

echo "==> Copiando o modelo do notebook para dentro das Lambdas"
cp ../ml/modelo_export.json    lambda_ml/
cp ../ml/modelo_export.json    lambda_api/
cp ../ml/feature_contract.json lambda_ml/

echo "==> sam build"
sam build --template template-learnerlab.yaml

echo "==> sam deploy"
sam deploy \
  --template-file .aws-sam/build/template.yaml \
  --stack-name "$PILHA" \
  --region "$REGIAO" \
  --capabilities CAPABILITY_IAM \
  --resolve-s3 \
  --no-confirm-changeset \
  --parameter-overrides \
      IngestApiKey="$CHAVE" \
      JwtSecret="$JWT_SECRET" \
      AdminKey="$ADMIN_KEY" \
      DbHost="${DB_HOST:-}" \
      DbUser="${DB_USER:-postgres}" \
      DbPassword="${DB_PASSWORD:-}" \
      DbName="${DB_NAME:-sompo}"

echo
echo "==> Outputs (anote):"
aws cloudformation describe-stacks --stack-name "$PILHA" --region "$REGIAO" \
  --query 'Stacks[0].Outputs[].{Chave:OutputKey,Valor:OutputValue}' --output table

API=$(aws cloudformation describe-stacks --stack-name "$PILHA" --region "$REGIAO" \
  --query "Stacks[0].Outputs[?OutputKey=='ApiUrl'].OutputValue" --output text)

echo
echo "==> Criando o primeiro usuario"
curl -s -X POST "$API/auth/criar" \
  -H "content-type: application/json" -H "x-admin-key: $ADMIN_KEY" \
  -d '{"email":"admin@sompo.com.br","senha":"Sompo@2026","nome":"Administrador","perfil":"ADMIN"}'
echo
echo
echo "Login:  admin@sompo.com.br / Sompo@2026   (troque na primeira entrada)"
echo "Teste:  curl -X POST $API/auth/login -H 'content-type: application/json' \\"
echo "          -d '{\"email\":\"admin@sompo.com.br\",\"senha\":\"Sompo@2026\"}'"
