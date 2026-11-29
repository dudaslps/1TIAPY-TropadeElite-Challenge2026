"""
CONFIGURA AS CREDENCIAIS DO AWS ACADEMY (Learner Lab).

    python configurar_aws.py

Você cola o bloco que aparece em  AWS Details -> AWS CLI -> Show  e ele escreve
o arquivo no lugar certo, com o nome certo e sem extensão.

Existe porque criar um arquivo chamado "credentials" (sem .txt) no Windows é
mais difícil do que parece: o Explorer esconde a extensão e o Bloco de Notas
salva "credentials.txt" sem avisar. O resultado é a AWS dizendo que você não
tem credencial nenhuma, sem explicar o motivo.

Rode de novo toda vez que a sessão do laboratório expirar (~4 horas).
"""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import ferramentas

PASTA = Path.home() / ".aws"
ARQ_CRED = PASTA / "credentials"
ARQ_CONF = PASTA / "config"
REGIAO = "us-east-1"

CAMPOS = ("aws_access_key_id", "aws_secret_access_key", "aws_session_token")


def ler_bloco():
    print("Abra o Learner Lab -> AWS Details -> AWS CLI -> Show.")
    print("Copie o bloco INTEIRO (começa com [default]) e cole aqui embaixo.")
    print("Quando terminar, dê Enter numa linha vazia.\n")
    linhas = []
    vazias = 0
    while True:
        try:
            linha = input()
        except EOFError:
            break
        if not linha.strip():
            vazias += 1
            if linhas and vazias >= 1:
                break
            continue
        vazias = 0
        linhas.append(linha)
    return "\n".join(linhas)


def extrair(texto):
    """Aceita o bloco em qualquer formato: com [default], sem, com aspas,
    com espaços a mais, ou com as linhas fora de ordem."""
    valores = {}
    for campo in CAMPOS:
        m = re.search(rf"{campo}\s*=\s*(.+)", texto, re.IGNORECASE)
        if m:
            valores[campo] = m.group(1).strip().strip('"').strip("'")
    return valores


def conferir(valores):
    faltando = [c for c in CAMPOS if not valores.get(c)]
    if faltando:
        print("\n[X] Faltou no que você colou:")
        for c in faltando:
            print("     -", c)
        if "aws_session_token" in faltando:
            print("\n    O aws_session_token é a linha mais comprida das três, e é a")
            print("    que todo mundo perde ao copiar. Sem ela nada funciona.")
            print("    Volte no AWS Details e copie do começo do [default] até o fim.")
        return False

    curto = [c for c in CAMPOS if len(valores[c]) < 15]
    if curto:
        print("\n[X] Estes valores parecem cortados:", ", ".join(curto))
        return False
    return True


def escrever(valores):
    PASTA.mkdir(parents=True, exist_ok=True)

    # o erro clássico: o Bloco de Notas salvou como credentials.txt
    for lixo in ("credentials.txt", "credentials.txt.txt", "config.txt"):
        caminho = PASTA / lixo
        if caminho.exists():
            caminho.unlink()
            print(f"[i] Apaguei o {lixo}, que o Windows tinha criado por engano.")

    if ARQ_CRED.exists():
        shutil.copy2(ARQ_CRED, PASTA / "credentials.backup")

    ARQ_CRED.write_text(
        "[default]\n" + "".join(f"{c}={valores[c]}\n" for c in CAMPOS),
        encoding="utf-8")
    ARQ_CONF.write_text(f"[default]\nregion={REGIAO}\noutput=json\n", encoding="utf-8")
    print(f"\n[OK] Escrito em {ARQ_CRED}")
    print(f"[OK] Região {REGIAO} definida em {ARQ_CONF}")


def testar():
    aws = ferramentas.achar("aws", obrigatorio=False, silencioso=True)
    if not aws:
        print("\n[!] A AWS CLI ainda não está instalada — as credenciais já estão")
        print("    salvas, mas os comandos `aws` só vão funcionar depois de instalar:")
        print("\n      Windows:  winget install --id Amazon.AWSCLI -e")
        print("      Mac:      brew install awscli")
        print("\n    E DEPOIS FECHE ESTE TERMINAL E ABRA OUTRO. O terminal só enxerga")
        print("    programas novos depois de reiniciar.")
        return False

    print("\nTestando...")
    try:
        r = subprocess.run([aws, "sts", "get-caller-identity", "--output", "text",
                            "--query", "Arn"],
                           capture_output=True, text=True, timeout=45)
    except Exception as e:
        print("[X] Não consegui rodar a AWS CLI:", e)
        return False

    if r.returncode == 0 and r.stdout.strip():
        print("\n" + "=" * 62)
        print(" TUDO CERTO. Você está conectada como:")
        print("   " + r.stdout.strip())
        print("=" * 62)
        print("\nPróximo passo: o Passo 5 do manual (subir para a AWS).")
        return True

    erro = (r.stderr or r.stdout).strip()
    print("\n[X] A AWS recusou as credenciais.\n")
    if "ExpiredToken" in erro or "expired" in erro.lower():
        print("    O token já expirou. Clique em Start Lab de novo, pegue o bloco")
        print("    novo em AWS Details e rode este script outra vez.")
    elif "InvalidClientTokenId" in erro:
        print("    O bloco colado está incompleto ou é de outra sessão.")
        print("    Pegue de novo em AWS Details -> AWS CLI -> Show.")
    else:
        print("   ", erro[:400])
    return False


def main():
    print("=" * 62)
    print(" Credenciais do AWS Academy")
    print("=" * 62 + "\n")

    texto = ler_bloco()
    if not texto.strip():
        print("\n[X] Você não colou nada.")
        return 1

    valores = extrair(texto)
    if not conferir(valores):
        return 1

    print("\nEncontrei as três chaves:")
    for c in CAMPOS:
        v = valores[c]
        print(f"   {c} = {v[:10]}...{v[-6:]}  ({len(v)} caracteres)")

    escrever(valores)
    return 0 if testar() else 1


if __name__ == "__main__":
    sys.exit(main())
