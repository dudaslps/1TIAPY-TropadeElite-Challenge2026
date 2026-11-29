#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# Publica a pasta web/ como site estatico no S3.
#
# Fica FORA do template de propósito: no Learner Lab a politica de bucket
# publico as vezes e negada, e se isso estivesse no CloudFormation a pilha
# inteira entraria em rollback. Aqui, se falhar, so este passo falha — e o
# script te diz exatamente qual e o plano B.
# ---------------------------------------------------------------------------
set -uo pipefail
cd "$(dirname "$0")/.."

REGIAO="${REGIAO:-us-east-1}"
CONTA=$(aws sts get-caller-identity --query Account --output text)
BUCKET="${BUCKET:-sompo-tropa-elite-site-$CONTA}"

echo "==> Bucket: $BUCKET"
aws s3api create-bucket --bucket "$BUCKET" --region "$REGIAO" 2>/dev/null \
  || echo "    (ja existia)"

echo "==> Liberando acesso publico"
aws s3api put-public-access-block --bucket "$BUCKET" \
  --public-access-block-configuration \
  "BlockPublicAcls=false,IgnorePublicAcls=false,BlockPublicPolicy=false,RestrictPublicBuckets=false" \
  2>/dev/null || echo "    (nao consegui alterar o bloqueio publico)"

POLITICA=$(cat <<JSON
{"Version":"2012-10-17","Statement":[{"Sid":"LeituraPublica","Effect":"Allow",
"Principal":"*","Action":"s3:GetObject","Resource":"arn:aws:s3:::$BUCKET/*"}]}
JSON
)

if aws s3api put-bucket-policy --bucket "$BUCKET" --policy "$POLITICA" 2>/dev/null; then
  aws s3 website "s3://$BUCKET/" --index-document login.html --error-document login.html
  aws s3 sync web/ "s3://$BUCKET/" --delete
  echo
  echo "SITE NO AR:"
  echo "  http://$BUCKET.s3-website-$REGIAO.amazonaws.com"
else
  echo
  echo "!! A conta bloqueou politica de bucket publico (comum no Learner Lab)."
  echo
  echo "   PLANO B — funciona igual e continua sem Python:"
  echo "   abra o arquivo web/login.html direto no navegador (duplo clique)."
  echo "   A API tem CORS liberado para qualquer origem, entao o login e o"
  echo "   dashboard funcionam a partir do arquivo local. Para a apresentacao,"
  echo "   e indistinguivel — a unica diferenca e a barra de endereco."
  echo
  echo "   PLANO C — sirva a pasta web/ por qualquer host estatico gratuito"
  echo "   (GitHub Pages, Netlify drop). E so HTML/CSS/JS, sem backend."
fi
