"""
CRIA O BANCO RDS POSTGRESQL — sem depender de bash. (Passo 10, opcional)

    python criar_rds.py --senha "SuaSenhaForte123!"

Cria a instância, libera a porta 5432, espera ficar pronta e aplica o schema.
Se o `psql` não estiver instalado, ele te dá o comando pronto para copiar.

O projeto funciona inteiro SEM isto — os dados ficam no DynamoDB. Faça só se
quiser mostrar o banco relacional.
"""
import argparse
import shutil
import subprocess
import sys
import os
import urllib.request

import ferramentas

RAIZ = os.path.dirname(os.path.abspath(__file__))
SQL = os.path.join(RAIZ, "cloud", "sql")


def falar(m):
    print(f"==> {m}", flush=True)


def rodar(args, silencioso=True):
    r = subprocess.run(args, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if not silencioso and r.stdout.strip():
        print("   " + r.stdout.strip())
    return r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--senha", required=True, help="senha do usuário postgres")
    ap.add_argument("--id", default="sompo-db")
    ap.add_argument("--classe", default="db.t3.micro")
    ap.add_argument("--regiao", default="us-east-1")
    a = ap.parse_args()

    aws = ferramentas.achar("aws")

    falar("Procurando a VPC padrão")
    cod, vpc, err = rodar([aws, "ec2", "describe-vpcs", "--region", a.regiao,
                           "--filters", "Name=isDefault,Values=true",
                           "--query", "Vpcs[0].VpcId", "--output", "text"])
    if cod != 0 or not vpc or vpc == "None":
        print("[X] Não achei a VPC padrão:\n    " + err[:300])
        return 1
    print("    " + vpc)

    falar("Criando o security group")
    cod, sg, err = rodar([aws, "ec2", "create-security-group", "--region", a.regiao,
                          "--group-name", "sompo-db-sg",
                          "--description", "Acesso ao Postgres do projeto SOMPO",
                          "--vpc-id", vpc, "--query", "GroupId", "--output", "text"])
    if cod != 0:
        cod, sg, err = rodar([aws, "ec2", "describe-security-groups", "--region", a.regiao,
                              "--filters", "Name=group-name,Values=sompo-db-sg",
                              "--query", "SecurityGroups[0].GroupId", "--output", "text"])
        if cod != 0 or not sg or sg == "None":
            print("[X] Não consegui criar nem achar o security group:\n    " + err[:300])
            return 1
        print("    (já existia) " + sg)
    else:
        print("    " + sg)

    try:
        meu_ip = urllib.request.urlopen("https://checkip.amazonaws.com",
                                        timeout=10).read().decode().strip()
        falar(f"Liberando a porta 5432 para o seu IP ({meu_ip})")
        rodar([aws, "ec2", "authorize-security-group-ingress", "--region", a.regiao,
               "--group-id", sg, "--protocol", "tcp", "--port", "5432",
               "--cidr", f"{meu_ip}/32"])
    except Exception:
        print("    (não consegui descobrir seu IP — seguindo)")

    # as Lambdas ficam fora da VPC e chegam pelo IP público. Para o desafio, ok.
    falar("Liberando a porta 5432 para as Lambdas (0.0.0.0/0 — só para o desafio)")
    rodar([aws, "ec2", "authorize-security-group-ingress", "--region", a.regiao,
           "--group-id", sg, "--protocol", "tcp", "--port", "5432",
           "--cidr", "0.0.0.0/0"])

    falar(f"Criando a instância {a.id} (leva uns 10 minutos)")
    cod, _, err = rodar([aws, "rds", "create-db-instance", "--region", a.regiao,
                         "--db-instance-identifier", a.id,
                         "--db-instance-class", a.classe,
                         "--engine", "postgres",
                         "--master-username", "postgres",
                         "--master-user-password", a.senha,
                         "--allocated-storage", "20", "--storage-type", "gp3",
                         "--db-name", "sompo",
                         "--vpc-security-group-ids", sg,
                         "--publicly-accessible",
                         "--backup-retention-period", "1",
                         "--no-multi-az", "--no-deletion-protection"])
    if cod != 0:
        if "DBInstanceAlreadyExists" in err:
            print("    (a instância já existia — seguindo)")
        elif "AccessDenied" in err or "not authorized" in err:
            print("\n[X] O laboratório não deixou criar banco de dados.\n")
            print("    Duas saídas, as duas defensáveis na apresentação:\n")
            print("    1) Postgres no seu computador, com Docker:")
            print("       docker run -e POSTGRES_PASSWORD=sompo -p 5432:5432 -d postgres:16")
            print("       e aplique o mesmo cloud/sql/01_schema.sql\n")
            print("    2) Fique só com o DynamoDB. O dashboard funciona 100%;")
            print("       você perde só os JOIN de apólice e sinistro no relatório.")
            return 1
        else:
            print("[X] Falhou:\n    " + err[:400])
            return 1

    falar("Esperando ficar disponível (pode ir tomar um café)")
    rodar([aws, "rds", "wait", "db-instance-available",
           "--region", a.regiao, "--db-instance-identifier", a.id])

    cod, endpoint, err = rodar([aws, "rds", "describe-db-instances", "--region", a.regiao,
                                "--db-instance-identifier", a.id,
                                "--query", "DBInstances[0].Endpoint.Address",
                                "--output", "text"])
    if cod != 0 or not endpoint:
        print("[X] Não consegui pegar o endereço do banco.")
        return 1

    conexao = f"postgresql://postgres:{a.senha}@{endpoint}:5432/sompo"
    print(f"\n    Banco pronto em: {endpoint}\n")

    psql = ferramentas.achar("psql", obrigatorio=False, silencioso=False)
    if psql:
        for arquivo in ("01_schema.sql", "02_seed.sql"):
            falar(f"Aplicando {arquivo}")
            cod, _, err = rodar([psql, conexao, "-f", os.path.join(SQL, arquivo)],
                                silencioso=False)
            if cod != 0:
                print("    [!] " + err[:300])
    else:
        print("    O psql não está instalado. Rode estes dois comandos onde tiver:\n")
        print(f'      psql "{conexao}" -f cloud/sql/01_schema.sql')
        print(f'      psql "{conexao}" -f cloud/sql/02_seed.sql\n')
        print("    Ou use o DBeaver (dbeaver.io), que é gráfico, e abra os dois")
        print("    arquivos de cloud/sql/.")

    print("\n" + "=" * 68)
    print(" Agora religue a pilha com o banco:")
    print(f'   python deploy_aws.py --com-rds {endpoint} --senha-rds "{a.senha}"')
    print("=" * 68 + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
