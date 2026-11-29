"""
Cria de uma vez os TRÊS usuários da demonstração, um por perfil.

    python criar_usuarios_perfis.py

Por que três e não um: na apresentação, cada perfil precisa ter login e senha
próprios. Entrar com o mesmo usuário e só trocar um botão enfraquece o
argumento — com usuários separados, a separação de acesso fica evidente.

    Seguradora  seguradora@sompo.com.br    perfil ADMIN     vê as 10 telas
    Segurado    segurado@fazenda.com.br    perfil CLIENTE   vê 8 telas
    Operador    operador@fazenda.com.br    perfil OPERADOR  vê 6 telas

Se um usuário já existir, o script não quebra: ele avisa e segue. Para trocar
a senha de um que já existe, use:
    python criar_usuario.py --testar seguradora@sompo.com.br
"""
import argparse
import os
import sys

# garante que o import funcione mesmo rodando de outra pasta
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import criar_usuario as base

USUARIOS = [
    ("seguradora@sompo.com.br", "Seguradora SOMPO", "ADMIN",    "Sompo@2026"),
    ("segurado@fazenda.com.br", "Helena Prado",     "CLIENTE",  "Segurado@2026"),
    ("operador@fazenda.com.br", "João Alves",       "OPERADOR", "Operador@2026"),
]


def main():
    ap = argparse.ArgumentParser(description="Cria os 3 usuários da demonstração.")
    ap.add_argument("--api", help="endereço da API (normalmente descoberto sozinho)")
    ap.add_argument("--admin-key", help="chave de administrador")
    a = ap.parse_args()

    api = (a.api or base.descobrir_api()).rstrip("/")
    chave = a.admin_key or base.descobrir_admin_key()
    if not chave:
        base.erro("Não achei a chave de administrador.",
                  "Ela fica em cloud/segredos.json, criada pelo deploy_aws.py.\n"
                  "Ou passe na mão:  --admin-key SUA_CHAVE")

    print(f"\nAPI: {api}\n")
    print("=" * 64)

    criados, existiam, falharam = [], [], []
    for email, nome, perfil, senha in USUARIOS:
        status, resposta = base.chamar(
            f"{api}/auth/criar",
            {"email": email, "senha": senha, "nome": nome, "perfil": perfil},
            {"x-admin-key": chave})

        if status in (200, 201):
            criados.append((email, perfil, senha))
            print(f"  [criado]  {email:28s} {perfil:9s} senha: {senha}")
        elif status == 409:
            existiam.append((email, perfil, senha))
            print(f"  [já era]  {email:28s} {perfil:9s} (já existia, não mexi)")
        else:
            falharam.append((email, resposta.get("erro", f"HTTP {status}")))
            print(f"  [ERRO]    {email:28s} {resposta.get('erro', status)}")

    print("=" * 64)

    if falharam:
        print("\nAlgum usuário não foi criado. Erros:")
        for email, msg in falharam:
            print(f"   {email}: {msg}")
        print("\nSe for 'x-admin-key inválida', a chave em cloud/segredos.json")
        print("não bate com a que está publicada. Rode  python deploy_aws.py.")
        return 1

    print("\nGuarde estas credenciais — são as da apresentação:\n")
    print(f"   {'PERFIL':12s} {'E-MAIL':28s} SENHA")
    for email, nome, perfil, senha in USUARIOS:
        rotulo = {"ADMIN": "Seguradora", "CLIENTE": "Segurado",
                  "OPERADOR": "Operador"}[perfil]
        print(f"   {rotulo:12s} {email:28s} {senha}")

    print("\nNa tela de login, clicar no cartão do perfil já preenche o e-mail.")
    if existiam:
        print("\nOs que já existiam continuam com a senha antiga. Para redefinir,")
        print("use a tela de login (link 'trocar minha senha') ou apague o")
        print("usuário no DynamoDB e rode este script de novo.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
