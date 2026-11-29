#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# Cria o RDS PostgreSQL do zero pela CLI (free tier) e aplica o schema.
# O RDS fica FORA do template SAM de propósito: ele demora ~8 min para subir e
# um erro nele faria a pilha inteira dar rollback.
# ---------------------------------------------------------------------------
set -euo pipefail

ID="${ID:-sompo-db}"
REGIAO="${REGIAO:-us-east-1}"
SENHA="${SENHA:?defina SENHA=... antes de rodar}"
CLASSE="${CLASSE:-db.t4g.micro}"     # free tier

echo "==> Descobrindo a VPC padrão"
VPC=$(aws ec2 describe-vpcs --region "$REGIAO" --filters Name=isDefault,Values=true \
      --query 'Vpcs[0].VpcId' --output text)
echo "    VPC: $VPC"

echo "==> Criando security group"
SG=$(aws ec2 create-security-group --region "$REGIAO" \
     --group-name sompo-db-sg --description "Acesso ao Postgres do projeto SOMPO" \
     --vpc-id "$VPC" --query GroupId --output text 2>/dev/null \
   || aws ec2 describe-security-groups --region "$REGIAO" \
        --filters Name=group-name,Values=sompo-db-sg \
        --query 'SecurityGroups[0].GroupId' --output text)
echo "    SG: $SG"

MEU_IP=$(curl -s https://checkip.amazonaws.com)
echo "==> Liberando a porta 5432 só para o SEU IP ($MEU_IP)"
aws ec2 authorize-security-group-ingress --region "$REGIAO" --group-id "$SG" \
    --protocol tcp --port 5432 --cidr "${MEU_IP}/32" 2>/dev/null || echo "    (regra já existia)"

# As Lambdas ficam fora da VPC, então elas chegam pelo IP público do RDS.
# Para o desafio, liberar 0.0.0.0/0 é o caminho curto. Em produção: colocar a
# Lambda na VPC e liberar só o security group dela.
echo "==> Liberando 5432 para as Lambdas (0.0.0.0/0 — só para o desafio)"
aws ec2 authorize-security-group-ingress --region "$REGIAO" --group-id "$SG" \
    --protocol tcp --port 5432 --cidr 0.0.0.0/0 2>/dev/null || echo "    (regra já existia)"

echo "==> Criando a instância (leva ~8 minutos)"
aws rds create-db-instance --region "$REGIAO" \
  --db-instance-identifier "$ID" \
  --db-instance-class "$CLASSE" \
  --engine postgres --engine-version 16.4 \
  --master-username postgres --master-user-password "$SENHA" \
  --allocated-storage 20 --storage-type gp3 \
  --db-name sompo \
  --vpc-security-group-ids "$SG" \
  --publicly-accessible \
  --backup-retention-period 1 \
  --no-multi-az \
  --no-deletion-protection

echo "==> Aguardando ficar disponível..."
aws rds wait db-instance-available --region "$REGIAO" --db-instance-identifier "$ID"

ENDPOINT=$(aws rds describe-db-instances --region "$REGIAO" \
  --db-instance-identifier "$ID" \
  --query 'DBInstances[0].Endpoint.Address' --output text)

echo
echo "RDS pronto: $ENDPOINT"
echo
echo "Agora aplique o schema:"
echo "  psql \"postgresql://postgres:SENHA@$ENDPOINT:5432/sompo\" -f sql/01_schema.sql"
echo "  psql \"postgresql://postgres:SENHA@$ENDPOINT:5432/sompo\" -f sql/02_seed.sql"
echo
echo "E redeploye a pilha com o banco ligado:"
echo "  DB_HOST=$ENDPOINT DB_PASSWORD=SENHA ./deploy.sh"
