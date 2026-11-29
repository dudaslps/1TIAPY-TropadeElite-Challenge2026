"""
SOBE O PROJETO PARA A AWS — sem depender de bash.

    python deploy_aws.py

Funciona igual no Windows, no Mac e no Linux. Ele:

  1. confere se a AWS CLI e a SAM CLI estão instaladas e se a sessão do
     laboratório está válida;
  2. inventa (uma vez só) as três senhas do projeto e guarda em
     cloud/segredos.json, para os deploys seguintes reaproveitarem;
  3. copia o modelo do notebook para dentro das Lambdas;
  4. instala as dependências dentro das pastas e roda `sam deploy`
     (sem `sam build` — ele exigiria um Python 3.12 na sua máquina);
  5. pega os endereços que a AWS devolveu e **já preenche sozinho**
     o web/config.js e o dash_fazenda_sompo/.env;
  6. cria o primeiro usuário do sistema;
  7. escreve tudo em cloud/ENDERECOS.txt, para você não perder.

Opções:
    --conta-pessoal     usa o template com Cognito (fora do Learner Lab)
    --com-rds ENDPOINT  liga o banco relacional (e cria a Lambda de ETL)
    --senha-rds SENHA
    --pilha NOME        padrão: sompo-tropa-elite
    --regiao REGIAO     padrão: us-east-1
"""
import argparse
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import urllib.error
import urllib.request

import ferramentas

RAIZ = os.path.dirname(os.path.abspath(__file__))
CLOUD = os.path.join(RAIZ, "cloud")
SEGREDOS = os.path.join(CLOUD, "segredos.json")
ENDERECOS = os.path.join(CLOUD, "ENDERECOS.txt")


def falar(msg):
    print(f"==> {msg}", flush=True)


def erro(msg, dica=""):
    print(f"\n[X] {msg}", flush=True)
    if dica:
        print("\n    " + dica.replace("\n", "\n    "), flush=True)
    sys.exit(1)


def rodar(args, cwd=None, silencioso=False):
    """Roda um comando mostrando a saída ao vivo. Devolve o código de saída."""
    proc = subprocess.Popen(args, cwd=cwd, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True,
                            encoding="utf-8", errors="replace", bufsize=1)
    linhas = []
    for linha in iter(proc.stdout.readline, ""):
        linhas.append(linha)
        if not silencioso:
            print("   " + linha.rstrip(), flush=True)
    proc.wait()
    return proc.returncode, "".join(linhas)


def capturar(args):
    r = subprocess.run(args, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=90)
    return r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()


# ---------------------------------------------------------------- segredos
def carregar_segredos(a):
    if os.path.exists(SEGREDOS):
        with open(SEGREDOS, encoding="utf-8") as f:
            s = json.load(f)
        falar(f"Reaproveitando as senhas de {os.path.relpath(SEGREDOS, RAIZ)}")
    else:
        s = {
            "jwt_secret": secrets.token_urlsafe(48),
            "admin_key": secrets.token_urlsafe(18),
            "chave_esp32": secrets.token_urlsafe(18),
            "email_admin": "admin@sompo.com.br",
            "senha_admin": "Sompo@2026",
        }
        with open(SEGREDOS, "w", encoding="utf-8") as f:
            json.dump(s, f, indent=2)
        falar(f"Senhas geradas e guardadas em {os.path.relpath(SEGREDOS, RAIZ)}")
        print("    (esse arquivo não vai para o Git — está no .gitignore)")
    return s


# ---------------------------------------------------------------- checagens
def conferir_sessao(aws):
    falar("Conferindo a sessão da AWS")
    cod, saida, err = capturar([aws, "sts", "get-caller-identity",
                                "--query", "Arn", "--output", "text"])
    if cod != 0:
        texto = err or saida
        if "ExpiredToken" in texto or "expired" in texto.lower():
            erro("As credenciais do laboratório expiraram.",
                 "Clique em Start Lab de novo, pegue o bloco em\n"
                 "AWS Details -> AWS CLI -> Show e rode:\n"
                 "  python configurar_aws.py")
        erro("A AWS recusou as credenciais.",
             "Rode  python configurar_aws.py  e tente de novo.\n\n" + texto[:400])
    print("    " + saida)
    return saida


def conferir_labrole(aws):
    falar("Conferindo a LabRole")
    cod, saida, _ = capturar([aws, "iam", "get-role", "--role-name", "LabRole",
                              "--query", "Role.Arn", "--output", "text"])
    if cod != 0:
        erro("LabRole não encontrada nesta conta.",
             "Você está no Learner Lab? Clique em Start Lab e espere ficar verde.\n"
             "Se está numa conta AWS pessoal, rode com  --conta-pessoal")
    print("    " + saida)


# ---------------------------------------------------------------- deploy
def preparar_modelo():
    origem = os.path.join(RAIZ, "ml", "modelo_export.json")
    if not os.path.exists(origem):
        erro("Falta o modelo de ML.",
             "Rode antes:  python ml/reproduzir_modelo_colab.py")
    for destino in ("lambda_ml", "lambda_api"):
        shutil.copy2(origem, os.path.join(CLOUD, destino, "modelo_export.json"))
    contrato = os.path.join(RAIZ, "ml", "feature_contract.json")
    if os.path.exists(contrato):
        shutil.copy2(contrato, os.path.join(CLOUD, "lambda_ml", "feature_contract.json"))
    falar("Modelo do notebook copiado para dentro das Lambdas")


# O bloco Globals do SAM só aceita esta lista. Qualquer outra chave derruba o
# build com InvalidSamDocumentException, e a mensagem do SAM não diz qual é.
GLOBAIS_VALIDAS = {
    "Handler", "Runtime", "CodeUri", "DeadLetterQueue", "Description", "MemorySize",
    "Timeout", "VpcConfig", "Environment", "Tags", "Tracing", "KmsKeyArn", "Layers",
    "AutoPublishAlias", "DeploymentPreference", "PermissionsBoundary",
    "ReservedConcurrentExecutions", "ProvisionedConcurrencyConfig",
    "AssumeRolePolicyDocument", "EventInvokeConfig", "FileSystemConfigs",
    "CodeSigningConfigArn", "ImageConfig", "Architectures", "SnapStart",
    "EphemeralStorage", "RuntimeManagementConfig", "LoggingConfig", "PropagateTags",
}


def conferir_template(template):
    """Pega o erro mais comum antes de gastar minutos com a AWS."""
    caminho = os.path.join(CLOUD, template)
    if not os.path.exists(caminho):
        erro(f"Não achei o template {template} em cloud/.")

    linhas = open(caminho, encoding="utf-8").read().splitlines()
    dentro, funcao = False, False
    problemas = []
    for linha in linhas:
        if linha.startswith("Globals:"):
            dentro = True
            continue
        if dentro and linha and not linha[0].isspace():
            break                       # acabou o bloco Globals
        if not dentro or not linha.strip() or linha.strip().startswith("#"):
            continue
        recuo = len(linha) - len(linha.lstrip())
        chave = linha.strip().split(":")[0]
        if recuo == 2:
            funcao = chave == "Function"
        elif recuo == 4 and funcao and chave not in GLOBAIS_VALIDAS:
            problemas.append(chave)

    if problemas:
        erro(f"O template tem propriedade inválida no bloco Globals: "
             f"{', '.join(problemas)}",
             "O SAM só aceita uma lista fixa de propriedades em Globals.\n"
             "Mova essas linhas para dentro de cada função, em Properties.\n"
             "É isso que causa o InvalidSamDocumentException.")

    for m in re.finditer(r"CodeUri:\s*(\S+)", "\n".join(linhas)):
        pasta = os.path.join(CLOUD, m.group(1).rstrip("/"))
        if not os.path.isdir(pasta):
            erro(f"O template aponta para a pasta {m.group(1)}, que não existe.",
                 "Descompacte o pacote de novo, por cima.")


def linhas_uteis(caminho):
    """Linhas de requirements.txt que não são comentário nem vazias."""
    if not os.path.exists(caminho):
        return []
    return [l.strip() for l in open(caminho, encoding="utf-8")
            if l.strip() and not l.strip().startswith("#")]


def preparar_dependencias(precisa_rds):
    """Instala as dependências DENTRO das pastas das Lambdas, usando o SEU Python.

    Por que não deixar o `sam build` fazer isso: o sam build exige um
    interpretador com a MESMA versão do runtime da Lambda (python3.12) instalado
    na sua máquina, senão para com
        PythonPipBuilder:Validation - Binary validation failed for python
    Como a única dependência do projeto é o pg8000 — Python puro, sem nada
    compilado — instalar com qualquer versão de Python dá exatamente o mesmo
    resultado. Assim o deploy funciona com Python 3.10, 3.13, 3.14, tanto faz,
    e sem Docker.
    """
    pastas = ["lambda_ingest", "lambda_api", "lambda_etl", "lambda_ml", "lambda_auth"]
    algo = False
    for nome in pastas:
        pasta = os.path.join(CLOUD, nome)
        req = os.path.join(pasta, "requirements.txt")
        pacotes = linhas_uteis(req)
        if not pacotes:
            continue
        # já instalado? (a pasta do pacote existe dentro da Lambda)
        primeiro = re.split(r"[=<>\[]", pacotes[0])[0].replace("-", "_")
        if os.path.isdir(os.path.join(pasta, primeiro)):
            continue

        algo = True
        falar(f"Instalando dependências em {nome}: {', '.join(pacotes)}")
        cod, saida = rodar([sys.executable, "-m", "pip", "install",
                            "-r", "requirements.txt", "-t", ".",
                            "--upgrade", "--quiet"], cwd=pasta, silencioso=True)
        if cod != 0:
            if precisa_rds:
                erro(f"Não consegui instalar as dependências de {nome}.",
                     "Sem elas a Lambda não fala com o banco. Tente:\n"
                     f"  cd cloud/{nome}\n"
                     "  pip install -r requirements.txt -t .\n\n"
                     + saida[-500:])
            print(f"    [!] falhou, mas você não está usando RDS — seguindo.")
            print(f"        (o pg8000 só é necessário quando há banco relacional)")
    if not algo:
        falar("Dependências já estavam prontas")


def publicar(sam, a, seg, learner, template):
    falar("sam deploy (leva 3 a 5 minutos)")

    # O SAM recusa parâmetro com valor vazio ("DbHost=" dá erro de formato).
    # Como o template já define '' como padrão para os campos de banco, basta
    # não mandar os que estão vazios.
    valores = {
        "IngestApiKey": seg["chave_esp32"],
        "DbHost": a.com_rds,
        "DbPassword": a.senha_rds,
    }
    if a.com_rds:
        valores["DbUser"] = "postgres"
        valores["DbName"] = "sompo"
    if learner:
        valores["JwtSecret"] = seg["jwt_secret"]
        valores["AdminKey"] = seg["admin_key"]
    else:
        valores["EmailAdmin"] = seg["email_admin"]

    for chave, valor in valores.items():
        if valor and (" " in str(valor) or '"' in str(valor)):
            erro(f"O valor de {chave} tem espaço ou aspas, e o SAM não aceita.",
                 "Use uma senha sem espaços nem aspas e rode de novo.")

    params = [f"{k}={v}" for k, v in valores.items() if v]

    # Sem `sam build`: o sam deploy empacota as pastas do CodeUri como estão.
    # As dependências já foram instaladas dentro delas por preparar_dependencias().
    cod, saida = rodar([sam, "deploy",
                        "--template-file", template,
                        "--stack-name", a.pilha,
                        "--region", a.regiao,
                        "--capabilities", "CAPABILITY_IAM",
                        "--resolve-s3",
                        "--no-confirm-changeset",
                        "--no-fail-on-empty-changeset",
                        "--parameter-overrides"] + params, cwd=CLOUD)
    if cod != 0:
        uteis = [l for l in saida.splitlines()
                 if l.strip() and not l.strip().startswith(("http", "Search for", "Or create"))]
        detalhe = "\n".join(uteis[-14:])
        if "Binary validation failed" in saida or "PythonPipBuilder" in saida:
            erro("O SAM tentou usar o pip e não achou um Python da versão certa.",
                 "Isso não deveria acontecer neste caminho — o deploy não usa\n"
                 "`sam build`. Confira se você está com o pacote atualizado.")
        if "ROLLBACK" in saida or "CREATE_FAILED" in saida:
            erro("A pilha falhou e voltou atrás (rollback).",
                 "Procure a linha com CREATE_FAILED acima: ela diz qual recurso\n"
                 "e por quê. Se falar em IAM, você usou o template errado —\n"
                 "no Learner Lab rode sem --conta-pessoal.\n\n"
                 "Antes de tentar de novo, apague a pilha meio-criada:\n"
                 f"  aws cloudformation delete-stack --stack-name {a.pilha}")
        erro("O sam deploy falhou.\n\nO que o SAM disse:\n" + detalhe)


def pegar_saidas(aws, a):
    cod, saida, err = capturar([aws, "cloudformation", "describe-stacks",
                                "--stack-name", a.pilha, "--region", a.regiao,
                                "--query", "Stacks[0].Outputs", "--output", "json"])
    if cod != 0:
        erro("Não consegui ler os endereços da pilha.", err[:300])
    return {o["OutputKey"]: o["OutputValue"] for o in json.loads(saida or "[]")}


# ---------------------------------------------------------------- pós-deploy
def preencher_config_js(api, learner, saidas):
    caminho = os.path.join(RAIZ, "web", "config.js")
    if not os.path.exists(caminho):
        falar("web/config.js ainda não existe — rode  python build_web.py  depois")
        return
    texto = open(caminho, encoding="utf-8").read()
    texto = re.sub(r'(API_BASE:\s*)"[^"]*"', lambda m: m.group(1) + f'"{api}"', texto)
    texto = re.sub(r'(MODO_AUTH:\s*)"[^"]*"', lambda m: m.group(1) +
                   ('"proprio"' if learner else '"cognito"'), texto)
    if not learner:
        texto = re.sub(r'(COGNITO_REGION:\s*)"[^"]*"',
                       lambda m: m.group(1) + f'"{saidas.get("Regiao","us-east-1")}"', texto)
        texto = re.sub(r'(COGNITO_CLIENT_ID:\s*)"[^"]*"',
                       lambda m: m.group(1) + f'"{saidas.get("ClientId","")}"', texto)
    open(caminho, "w", encoding="utf-8").write(texto)
    falar("web/config.js preenchido com o endereço da sua API")


def preencher_env(api, seg, learner, saidas):
    caminho = os.path.join(RAIZ, "dash_fazenda_sompo", ".env")
    linhas = [
        f"API_BASE={api}",
        f"MODO_AUTH={'proprio' if learner else 'cognito'}",
        f"SERVICE_EMAIL={seg['email_admin']}",
        f"SERVICE_PASSWORD={seg['senha_admin']}",
    ]
    if not learner:
        linhas += [f"COGNITO_REGION={saidas.get('Regiao','us-east-1')}",
                   f"COGNITO_CLIENT_ID={saidas.get('ClientId','')}"]
    linhas += ["API_TIMEOUT=6", "PORT=5000"]
    open(caminho, "w", encoding="utf-8").write("\n".join(linhas) + "\n")
    falar("dash_fazenda_sompo/.env preenchido")


def preencher_env_gateway(api, seg):
    caminho = os.path.join(RAIZ, "gateway", ".env")
    open(caminho, "w", encoding="utf-8").write(
        f"AWS_INGEST_URL={api}/ingest\n"
        f"INGEST_API_KEY={seg['chave_esp32']}\n"
        "GATEWAY_ID=gw-notebook-01\nGATEWAY_PORT=8080\n"
        "GATEWAY_DB=fila_gateway.db\nLOTE=20\nINTERVALO_FLUSH=3\n")
    falar("gateway/.env preenchido")


def criar_usuario(api, seg):
    falar("Criando o primeiro usuário")
    corpo = json.dumps({"email": seg["email_admin"], "senha": seg["senha_admin"],
                        "nome": "Administrador", "perfil": "ADMIN"}).encode()
    req = urllib.request.Request(api + "/auth/criar", data=corpo, method="POST",
                                 headers={"Content-Type": "application/json",
                                          "x-admin-key": seg["admin_key"]})
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            print("    " + r.read().decode()[:200])
    except urllib.error.HTTPError as e:
        detalhe = e.read().decode()[:200]
        if e.code == 409:
            print("    (o usuário já existia — tudo bem)")
        else:
            print(f"    [!] HTTP {e.code}: {detalhe}")
            print("    Você pode criar depois; veja o Passo 7 do manual.")
    except Exception as e:
        print(f"    [!] não consegui criar agora: {e}")
        print("    A API pode levar alguns segundos para responder na primeira vez.")


def escrever_enderecos(saidas, seg, learner):
    linhas = ["ENDEREÇOS DO PROJETO SOMPO", "=" * 52, ""]
    for k, v in saidas.items():
        linhas.append(f"{k:<14} {v}")
    linhas += ["", "SENHAS", "-" * 52,
               f"{'chave do ESP32':<20} {seg['chave_esp32']}",
               f"{'login':<20} {seg['email_admin']} / {seg['senha_admin']}"]
    if learner:
        linhas.append(f"{'admin key':<20} {seg['admin_key']}")
    linhas += ["", "ONDE USAR", "-" * 52,
               "UrlIngest  -> #define AWS_URL do firmware (o gateway/.env já foi preenchido)",
               "chave      -> #define INGEST_API_KEY do firmware",
               "ApiUrl     -> já preenchido no web/config.js e no dash_fazenda_sompo/.env"]
    open(ENDERECOS, "w", encoding="utf-8").write("\n".join(linhas) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--conta-pessoal", action="store_true",
                    help="conta AWS própria, com Cognito (fora do Learner Lab)")
    ap.add_argument("--com-rds", default="", metavar="ENDPOINT")
    ap.add_argument("--senha-rds", default="")
    ap.add_argument("--pilha", default="sompo-tropa-elite")
    ap.add_argument("--regiao", default="us-east-1")
    a = ap.parse_args()

    learner = not a.conta_pessoal
    template = "template-learnerlab.yaml" if learner else "template.yaml"

    print("=" * 68)
    print(" SOMPO — subindo para a AWS")
    print(f"   modo ....... {'AWS Academy / Learner Lab' if learner else 'conta pessoal (Cognito)'}")
    print(f"   pilha ...... {a.pilha}")
    print(f"   região ..... {a.regiao}")
    print(f"   RDS ........ {a.com_rds or 'não (só DynamoDB)'}")
    print("=" * 68 + "\n")

    aws = ferramentas.achar("aws")
    sam = ferramentas.achar("sam")

    conferir_sessao(aws)
    if learner:
        conferir_labrole(aws)

    # restos de um `sam build` anterior só confundem — este caminho não usa
    antigo = os.path.join(CLOUD, ".aws-sam")
    if os.path.isdir(antigo):
        shutil.rmtree(antigo, ignore_errors=True)
        falar("Removi a pasta .aws-sam de uma tentativa anterior")

    seg = carregar_segredos(a)
    conferir_template(template)
    preparar_modelo()
    preparar_dependencias(bool(a.com_rds))
    publicar(sam, a, seg, learner, template)

    saidas = pegar_saidas(aws, a)
    api = saidas.get("ApiUrl", "").rstrip("/")
    if not api:
        erro("A pilha subiu mas não devolveu o ApiUrl.")

    preencher_config_js(api, learner, saidas)
    preencher_env(api, seg, learner, saidas)
    preencher_env_gateway(api, seg)
    if learner:
        criar_usuario(api, seg)
    escrever_enderecos(saidas, seg, learner)

    print("\n" + "=" * 68)
    print(" PRONTO")
    print("=" * 68)
    for k, v in saidas.items():
        print(f"  {k:<14} {v}")
    print("-" * 68)
    print(f"  login          {seg['email_admin']} / {seg['senha_admin']}")
    print(f"  chave do ESP32 {seg['chave_esp32']}")
    print("-" * 68)
    print(f"  tudo isso ficou salvo em  {os.path.relpath(ENDERECOS, RAIZ)}")
    print("\n  Já preenchi para você:")
    print("    web/config.js               (endereço da API)")
    print("    dash_fazenda_sompo/.env     (API + login de serviço)")
    print("    gateway/.env                (para onde o gateway reenvia)")
    print("\n  Próximo passo — testar contra a AWS de verdade:")
    print("    python iniciar_local.py --nuvem " + api + " \\")
    print("                            --chave " + seg["chave_esp32"])
    print("\n  Depois, publicar o site:  python publicar_site.py")
    print("=" * 68 + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
