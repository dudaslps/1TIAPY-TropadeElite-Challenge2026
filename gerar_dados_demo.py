"""Congela as respostas do Flask em modo demonstração num arquivo JS.

COMO USAR
    1. suba o dashboard local:  python dash_fazenda_sompo/app.py
    2. noutro terminal:         python gerar_dados_demo.py
    3. publique:                python build_web.py && python publicar_site.py

Só precisa rodar isto se você mudar os dados de demonstração.

Assim o site publicado tem o que mostrar quando a API da AWS não responde —
com as MESMAS formas de dado que o front-end já sabe renderizar, porque vieram
do próprio back-end e não de um JSON escrito à mão.
"""
import json
import urllib.parse
import urllib.request

BASE = "http://127.0.0.1:5000/api"
FAZENDAS = ["Fazenda Tropa de Elite", "Fazenda Sompo"]

# rotas que dependem da fazenda escolhida
POR_FAZENDA = ["dashboard", "previsao", "relatorio", "alertas",
               "telemetria/ultima", "telemetria/serie", "equipamentos"]
# rotas iguais para todo mundo
GLOBAIS = ["fazendas", "lista-fazendas"]


def pega(rota, params=None):
    url = f"{BASE}/{rota}"
    if params:
        url += "?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(url, timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))


dados = {"porFazenda": {}, "global": {}}

for fz in FAZENDAS:
    dados["porFazenda"][fz] = {}
    for rota in POR_FAZENDA:
        try:
            dados["porFazenda"][fz][rota] = pega(rota, {"fazenda": fz})
        except Exception as e:
            print(f"  ! {rota} ({fz}): {e}")

for rota in GLOBAIS:
    try:
        dados["global"][rota] = pega(rota)
    except Exception as e:
        print(f"  ! {rota}: {e}")

corpo = json.dumps(dados, ensure_ascii=False, separators=(",", ":"))

JS = """/* ---------------------------------------------------------------------------
   dados_demo.js — gerado automaticamente, NÃO edite à mão.

   Congelado a partir das respostas do próprio back-end em modo demonstração
   (build_web.py chama o gerador). Serve de rede de segurança: quando a API da
   AWS não responde, o site publicado mostra estes números em vez de uma tela
   de erro — sempre com o aviso visível de que são dados de exemplo.

   Para regerar:  python build_web.py
--------------------------------------------------------------------------- */
window.SOMPO_DEMO = %s;
""" % corpo

import os
AQUI = os.path.dirname(os.path.abspath(__file__))
destinos = [os.path.join(AQUI, "dash_fazenda_sompo", "static", "dados_demo.js"),
            os.path.join(AQUI, "web", "dados_demo.js")]
destino = destinos[0]
for destino in destinos:
    os.makedirs(os.path.dirname(destino), exist_ok=True)
    with open(destino, "w", encoding="utf-8") as f:
        f.write(JS)

print("gerado:", *[d.split("sompo_e2e")[-1] for d in destinos])
print(f"  fazendas: {list(dados['porFazenda'])}")
for fz, rotas in dados["porFazenda"].items():
    print(f"  {fz}: {len(rotas)} rotas")
print(f"  globais: {list(dados['global'])}")
print(f"  tamanho: {len(JS)/1024:.0f} KB")
