"""
PUBLICA O DASHBOARD NA INTERNET (S3) — sem depender de bash.

    python publicar_site.py

Ele gera a pasta web/, confere se o endereço da API está preenchido, cria o
bucket, libera a leitura pública, liga o modo site e sobe os arquivos.

Se o laboratório da faculdade bloquear bucket público — o que acontece com
frequência — ele NÃO quebra: explica o plano B e te dá o caminho do arquivo
para abrir direto no navegador, que funciona igual.

Opções:
    --bucket NOME    escolher o nome do bucket
    --regiao REGIAO  padrão: us-east-1
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import webbrowser

import ferramentas

RAIZ = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(RAIZ, "web")


def falar(m):
    print(f"==> {m}", flush=True)


def rodar(args, silencioso=True):
    r = subprocess.run(args, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if not silencioso and r.stdout.strip():
        print("   " + r.stdout.strip())
    return r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()


def plano_b(motivo):
    caminho = os.path.join(WEB, "login.html")
    print("\n" + "=" * 68)
    print(" O S3 PÚBLICO NÃO FOI LIBERADO — e isso não é problema")
    print("=" * 68)
    print(f"\n Motivo: {motivo}\n")
    print(" É comum no laboratório da faculdade. Faça assim:\n")
    print("   Abra este arquivo no navegador (dois cliques nele):")
    print(f"     {caminho}\n")
    print(" O login e o dashboard funcionam exatamente igual, com a API na")
    print(" nuvem, e continua sem Python nenhum rodando. A única diferença é")
    print(" o endereço na barra — na apresentação ninguém nota.\n")
    print(" Outra opção: jogue a pasta web/ inteira no Netlify Drop ou no")
    print(" GitHub Pages. É só HTML, CSS e JS, não precisa de servidor.")
    print("=" * 68)
    try:
        webbrowser.open("file:///" + caminho.replace("\\", "/"))
    except Exception:
        pass
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bucket", default="")
    ap.add_argument("--regiao", default="us-east-1")
    a = ap.parse_args()

    aws = ferramentas.achar("aws")

    falar("Gerando a pasta web/ a partir do dashboard")
    cod, saida, err = rodar([sys.executable, os.path.join(RAIZ, "build_web.py")])
    if cod != 0:
        print("[X] build_web.py falhou:\n" + (err or saida))
        return 1

    # confere se o endereço da API foi preenchido
    cfg = os.path.join(WEB, "config.js")
    texto = open(cfg, encoding="utf-8").read()
    m = re.search(r'API_BASE:\s*"([^"]*)"', texto)
    api = m.group(1) if m else ""
    if not api or "xxxx" in api:
        print("\n[X] O web/config.js ainda está com o endereço de exemplo.\n"
              "    Rode  python deploy_aws.py  primeiro — ele preenche sozinho.\n"
              "    Ou edite o API_BASE à mão com o ApiUrl da sua pilha.")
        return 1
    falar(f"API configurada: {api}")

    cod, conta, err = rodar([aws, "sts", "get-caller-identity",
                             "--query", "Account", "--output", "text"])
    if cod != 0:
        print("[X] Credenciais inválidas. Rode  python configurar_aws.py")
        return 1

    bucket = a.bucket or f"sompo-tropa-elite-site-{conta}"
    falar(f"Bucket: {bucket}")

    args_criar = [aws, "s3api", "create-bucket", "--bucket", bucket, "--region", a.regiao]
    if a.regiao != "us-east-1":       # fora de us-east-1 a API exige isto
        args_criar += ["--create-bucket-configuration", f"LocationConstraint={a.regiao}"]
    cod, _, err = rodar(args_criar)
    if cod != 0 and "BucketAlreadyOwnedByYou" not in err and "BucketAlreadyExists" not in err:
        print("[X] Não consegui criar o bucket:\n    " + err[:300])
        return 1

    falar("Liberando o acesso público de leitura")
    rodar([aws, "s3api", "put-public-access-block", "--bucket", bucket,
           "--public-access-block-configuration",
           "BlockPublicAcls=false,IgnorePublicAcls=false,"
           "BlockPublicPolicy=false,RestrictPublicBuckets=false"])

    politica = json.dumps({
        "Version": "2012-10-17",
        "Statement": [{"Sid": "LeituraPublica", "Effect": "Allow", "Principal": "*",
                       "Action": "s3:GetObject",
                       "Resource": f"arn:aws:s3:::{bucket}/*"}]})
    cod, _, err = rodar([aws, "s3api", "put-bucket-policy",
                         "--bucket", bucket, "--policy", politica])
    if cod != 0:
        return plano_b(err.strip()[:200] or "a conta recusou a política de bucket público")

    falar("Ligando o modo site")
    rodar([aws, "s3", "website", f"s3://{bucket}/",
           "--index-document", "login.html", "--error-document", "login.html"])

    falar("Enviando os arquivos")
    cod, saida, err = rodar([aws, "s3", "sync", WEB, f"s3://{bucket}/", "--delete"],
                            silencioso=False)
    if cod != 0:
        print("[X] O envio falhou:\n    " + err[:300])
        return 1

    url = f"http://{bucket}.s3-website-{a.regiao}.amazonaws.com"
    print("\n" + "=" * 68)
    print(" SITE NO AR")
    print("=" * 68)
    print(f"\n   {url}\n")
    print(" Entre com o login que o deploy criou (está em cloud/ENDERECOS.txt).")
    print(" Não tem nada rodando no seu computador: o site está na Amazon.")
    print("=" * 68 + "\n")

    with open(os.path.join(RAIZ, "cloud", "ENDERECOS.txt"), "a", encoding="utf-8") as f:
        f.write(f"\nSITE       {url}\n")
    try:
        webbrowser.open(url)
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
