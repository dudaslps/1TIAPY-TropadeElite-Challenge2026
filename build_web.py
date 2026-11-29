"""
Gera a pasta web/ — a versão 100% ESTÁTICA do dashboard, que roda no S3 sem
nenhum Python. É o mesmo front do Flask, só que:
  * {{ url_for(...) }} vira o nome do arquivo
  * config.js aponta para a API da AWS e liga o Cognito
  * index.html ganha um "porteiro": sem token válido, volta para o login

Rode sempre que mexer em templates/ ou static/:
    python build_web.py
Depois:
    aws s3 sync web/ s3://SEU-BUCKET/ --delete
"""
import os
import re
import shutil

RAIZ = os.path.dirname(os.path.abspath(__file__))
ORIG = os.path.join(RAIZ, "dash_fazenda_sompo")
DEST = os.path.join(RAIZ, "web")

PORTEIRO = """
<script>
/* Porteiro: sem token, ninguém entra. Roda antes de qualquer chamada à API. */
(function () {
  var t = localStorage.getItem("sompo_token");
  var exp = Number(localStorage.getItem("sompo_expira") || 0);
  if (!t || (t !== "demo" && Date.now() > exp)) {
    location.replace("login.html");
  }
})();
</script>
"""


def main():
    os.makedirs(DEST, exist_ok=True)

    # 1) estáticos
    for nome in os.listdir(os.path.join(ORIG, "static")):
        if nome == "config.js":          # a versão do S3 é diferente
            continue
        shutil.copy2(os.path.join(ORIG, "static", nome), os.path.join(DEST, nome))

    # 2) index.html
    html = open(os.path.join(ORIG, "templates", "index.html"), encoding="utf-8").read()
    html = re.sub(r"\{\{\s*url_for\('static',\s*filename='([^']+)'\)\s*\}\}", r"\1", html)
    html = html.replace("</head>", PORTEIRO + "</head>")
    open(os.path.join(DEST, "index.html"), "w", encoding="utf-8").write(html)

    # 3) login.html — mesma troca de url_for do index
    login = open(os.path.join(ORIG, "templates", "login.html"), encoding="utf-8").read()
    login = re.sub(r"\{\{\s*url_for\('static',\s*filename='([^']+)'\)\s*\}\}", r"\1", login)
    open(os.path.join(DEST, "login.html"), "w", encoding="utf-8").write(login)

    # 4) config.js — cria se faltar e, se estiver com o endereço de exemplo,
    #    preenche sozinho a partir de cloud/ENDERECOS.txt (que o deploy_aws.py
    #    escreveu). Assim, descompactar o pacote por cima nunca deixa o site
    #    sem endereço.
    cfg = os.path.join(DEST, "config.js")
    if not os.path.exists(cfg):
        open(cfg, "w", encoding="utf-8").write(MODELO_CONFIG)
        print("criado web/config.js")

    texto = open(cfg, encoding="utf-8").read()
    if "xxxxxxxx" in texto:
        api = api_do_enderecos()
        if api:
            texto = re.sub(r'(API_BASE:\s*)"[^"]*"',
                           lambda m: m.group(1) + f'"{api}"', texto)
            open(cfg, "w", encoding="utf-8").write(texto)
            print(f"web/config.js preenchido a partir de cloud/ENDERECOS.txt: {api}")
        else:
            print("ATENCAO: web/config.js esta com o endereco de exemplo.")
            print("         Rode  python deploy_aws.py  para preencher.")

    print("web/ gerado em", DEST)
    for f in sorted(os.listdir(DEST)):
        print("   ", f)


def api_do_enderecos():
    """Le o ApiUrl que o deploy_aws.py salvou. Serve para reconstruir o
    config.js sem precisar da AWS ligada."""
    caminho = os.path.join(RAIZ, "cloud", "ENDERECOS.txt")
    if not os.path.exists(caminho):
        return None
    m = re.search(r"^ApiUrl\s+(\S+)", open(caminho, encoding="utf-8").read(),
                  re.MULTILINE)
    return m.group(1).rstrip("/") if m else None


MODELO_CONFIG = '''/* ---------------------------------------------------------------------------
   Endereço da sua API. Normalmente você não mexe aqui: o deploy_aws.py
   preenche, e o build_web.py reconstrói a partir de cloud/ENDERECOS.txt se
   este arquivo se perder.

   Este arquivo NÃO vem no pacote de propósito — assim, descompactar uma
   versão nova por cima nunca apaga o seu endereço.
--------------------------------------------------------------------------- */
window.SOMPO = {
    API_BASE: "https://xxxxxxxx.execute-api.us-east-1.amazonaws.com",  // ApiUrl
    PREFIXO: "/api",
    MODO: "nuvem",

    // "proprio"  -> Learner Lab / sem Cognito: usa a Lambda sompo-auth
    // "cognito"  -> conta AWS pessoal: preencha COGNITO_* abaixo
    MODO_AUTH: "proprio",

    PAGINA_LOGIN: "login.html",
    COGNITO_REGION: "",
    COGNITO_CLIENT_ID: "",
    INTERVALO_ATUALIZACAO: 10000
};

window.apiUrl = function (rota, params) {
    const url = new URL(window.SOMPO.API_BASE + window.SOMPO.PREFIXO + rota);
    Object.entries(params || {}).forEach(([k, v]) => {
        if (v !== undefined && v !== null) url.searchParams.set(k, v);
    });
    return url.toString();
};

window.apiFetch = async function (rota, params, opcoes) {
    const cabecalhos = Object.assign({}, (opcoes || {}).headers);
    const t = localStorage.getItem("sompo_token");
    if (!t) { location.href = window.SOMPO.PAGINA_LOGIN; return null; }
    if (t !== "demo") cabecalhos["Authorization"] = t;
    const r = await fetch(window.apiUrl(rota, params),
                          Object.assign({}, opcoes, { headers: cabecalhos }));
    if (r.status === 401) {
        localStorage.removeItem("sompo_token");
        location.href = window.SOMPO.PAGINA_LOGIN;
        return null;
    }
    if (!r.ok) throw new Error("HTTP " + r.status);
    return r.json();
};
'''

if __name__ == "__main__":
    main()
