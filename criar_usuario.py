"""
CRIA USUÁRIOS DO SISTEMA — sem curl, sem digitar JSON com aspas escapadas.

    python criar_usuario.py                      (pergunta os dados)
    python criar_usuario.py --email x@y.com --nome "Fulana" --perfil ADMIN
    python criar_usuario.py --listar             (mostra quem já existe)
    python criar_usuario.py --testar x@y.com     (confere se o login funciona)

Ele descobre sozinho o endereço da API e a chave de administrador, lendo o que
o deploy_aws.py já deixou salvo em cloud/ENDERECOS.txt e cloud/segredos.json.

Existe porque, no PowerShell, `curl` é apelido do Invoke-WebRequest e não
aceita `-H` nem `-d` — o comando de curl que funciona no Mac dá erro no
Windows. Aqui não tem esse problema.

Perfis: ADMIN, ANALISTA, OPERADOR, CLIENTE
"""
import argparse
import getpass
import json
import os
import re
import sys
import urllib.error
import urllib.request

RAIZ = os.path.dirname(os.path.abspath(__file__))
SEGREDOS = os.path.join(RAIZ, "cloud", "segredos.json")
ENDERECOS = os.path.join(RAIZ, "cloud", "ENDERECOS.txt")
PERFIS = ["ADMIN", "ANALISTA", "OPERADOR", "CLIENTE"]


def erro(msg, dica=""):
    print(f"\n[X] {msg}")
    if dica:
        print("\n    " + dica.replace("\n", "\n    "))
    sys.exit(1)


def descobrir_api():
    """Procura o endereço da API em três lugares, na ordem do mais confiável."""
    if os.path.exists(ENDERECOS):
        m = re.search(r"^ApiUrl\s+(\S+)", open(ENDERECOS, encoding="utf-8").read(),
                      re.MULTILINE)
        if m:
            return m.group(1).rstrip("/")

    cfg = os.path.join(RAIZ, "web", "config.js")
    if os.path.exists(cfg):
        m = re.search(r'API_BASE:\s*"([^"]+)"', open(cfg, encoding="utf-8").read())
        if m and "xxxx" not in m.group(1):
            return m.group(1).rstrip("/")

    env = os.path.join(RAIZ, "dash_fazenda_sompo", ".env")
    if os.path.exists(env):
        m = re.search(r"^API_BASE=(\S+)", open(env, encoding="utf-8").read(),
                      re.MULTILINE)
        if m:
            return m.group(1).rstrip("/")

    erro("Não achei o endereço da sua API.",
         "Rode  python deploy_aws.py  primeiro — ele salva tudo em\n"
         "cloud/ENDERECOS.txt. Ou passe na mão:  --api https://...")


def descobrir_admin_key():
    if os.path.exists(SEGREDOS):
        return json.load(open(SEGREDOS, encoding="utf-8")).get("admin_key", "")
    return ""


def chamar(url, corpo, cabecalhos=None, metodo="POST"):
    dados = json.dumps(corpo).encode() if corpo is not None else None
    req = urllib.request.Request(
        url, data=dados, method=metodo,
        headers={"Content-Type": "application/json", **(cabecalhos or {})})
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            return r.status, json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode() or "{}")
        except Exception:
            return e.code, {}
    except Exception as e:
        erro(f"Não consegui falar com a API: {e}",
             "Confira se o endereço está certo e se você tem internet.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--email")
    ap.add_argument("--nome")
    ap.add_argument("--senha")
    ap.add_argument("--perfil", choices=PERFIS)
    ap.add_argument("--api", help="endereço da API (normalmente descoberto sozinho)")
    ap.add_argument("--admin-key", help="chave de administrador")
    ap.add_argument("--testar", metavar="EMAIL", help="só testar o login desse e-mail")
    a = ap.parse_args()

    api = (a.api or descobrir_api()).rstrip("/")
    if not api.startswith("http"):
        api = "https://" + api
    print(f"API: {api}\n")

    # ---- só testar o login ------------------------------------------------
    if a.testar:
        senha = a.senha or getpass.getpass(f"Senha de {a.testar}: ")
        cod, resp = chamar(api + "/auth/login", {"email": a.testar, "senha": senha})
        if cod == 200 and resp.get("token"):
            u = resp.get("usuario", {})
            print(f"\n[OK] Login funcionou.")
            print(f"     nome:   {u.get('nome')}")
            print(f"     perfil: {u.get('perfil')}")
            print(f"     token:  {resp['token'][:40]}...")
            return 0
        print(f"\n[X] Login recusado ({cod}): {resp.get('erro', resp)}")
        return 1

    # ---- criar ------------------------------------------------------------
    admin_key = a.admin_key or descobrir_admin_key()
    if not admin_key:
        erro("Não achei a chave de administrador.",
             "Ela fica em cloud/segredos.json, criada pelo deploy_aws.py.\n"
             "Se você apagou, passe na mão:  --admin-key SUA_CHAVE")

    email = a.email or input("E-mail: ").strip()
    if "@" not in email:
        erro("E-mail inválido.")
    nome = a.nome or input("Nome: ").strip() or email.split("@")[0]

    if a.perfil:
        perfil = a.perfil
    else:
        print("\nPerfil:")
        for i, p in enumerate(PERFIS, 1):
            print(f"  {i}. {p}")
        escolha = input("Número [1]: ").strip() or "1"
        try:
            perfil = PERFIS[int(escolha) - 1]
        except (ValueError, IndexError):
            erro("Escolha inválida.")

    senha = a.senha or getpass.getpass("Senha (mín. 8 caracteres): ")
    if len(senha) < 8:
        erro("A senha precisa ter no mínimo 8 caracteres.")

    cod, resp = chamar(api + "/auth/criar",
                       {"email": email, "senha": senha, "nome": nome, "perfil": perfil},
                       {"x-admin-key": admin_key})

    if cod in (200, 201):
        print(f"\n[OK] Usuário criado: {email} ({perfil})")
    elif cod == 409:
        print(f"\n[i] {email} já existia — nada a fazer.")
    elif cod == 403:
        erro("A chave de administrador foi recusada.",
             "Confira o admin_key em cloud/segredos.json. Se você refez o deploy\n"
             "com outra chave, use a nova.")
    else:
        erro(f"A API respondeu {cod}: {resp.get('erro', resp)}")

    # confere que o login funciona de verdade
    cod, resp = chamar(api + "/auth/login", {"email": email, "senha": senha})
    if cod == 200 and resp.get("token"):
        print("[OK] Login testado e funcionando.\n")
        print("     Use esse e-mail e senha na tela de login do dashboard.")
        return 0
    print(f"\n[!] O usuário foi criado, mas o login devolveu {cod}. Tente:")
    print(f"    python criar_usuario.py --testar {email}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
