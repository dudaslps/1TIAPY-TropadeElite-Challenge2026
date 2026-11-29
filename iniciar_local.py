"""
LIGA O PROJETO INTEIRO COM UM COMANDO SÓ.

    python iniciar_local.py

Ele sobe, na ordem certa e já com as variáveis configuradas:

    1. a nuvem local   (as Lambdas de verdade)      http://localhost:9000
    2. o gateway       (recebe o ESP32)             http://localhost:8080
    3. o simulador     (o "ESP32 de mentira")       -- desligue com --sem-simulador
    4. o dashboard                                  http://localhost:5000

Existe porque configurar variável de ambiente à mão erra fácil: no PowerShell
é `$env:NOME="valor"`, no Prompt de Comando é `set NOME=valor` e no Mac/Linux
é `NOME=valor`. Errar isso faz o dashboard subir achando que está sozinho no
mundo e mostrar "dados de demonstração" para sempre.

Opções:
    --sem-simulador     não liga o ESP32 falso (use quando o ESP real estiver ligado)
    --nuvem URL         aponta para a AWS em vez da nuvem local
                        ex.: --nuvem https://xxxx.execute-api.us-east-1.amazonaws.com
    --chave CHAVE       a x-api-key, quando estiver usando a AWS

Para parar tudo: Ctrl+C uma vez nesta janela.
"""
import argparse
import os
import signal
import subprocess
import sys
import threading
import time
import re
import socket
import urllib.error
import urllib.parse
import urllib.request

RAIZ = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable          # o python do venv, seja qual for o sistema

CORES = {"nuvem": "36", "gateway": "33", "esp32": "35", "dashboard": "32"}
USAR_COR = sys.stdout.isatty() and os.name != "nt" or os.environ.get("WT_SESSION")

processos = []
parando = False

# módulo que precisa existir  ->  nome do pacote no pip
DEPENDENCIAS = {"flask": "Flask", "requests": "requests", "dotenv": "python-dotenv"}


def conferir_dependencias():
    """Falha aqui, com uma mensagem clara, em vez de deixar cada processo
    morrer com ModuleNotFoundError depois de tudo já ter subido."""
    import importlib.util
    faltando = [pkg for mod, pkg in DEPENDENCIAS.items()
                if importlib.util.find_spec(mod) is None]
    if not faltando:
        return

    print("=" * 68)
    print(" FALTAM PACOTES PYTHON")
    print("=" * 68)
    print(f"\n   não encontrei: {', '.join(faltando)}")
    print(f"   python em uso: {PY}\n")
    if ".venv" not in PY.replace("\\", "/"):
        print("   ATENÇÃO: você NÃO está usando o ambiente do projeto (.venv).")
        print("   Ative primeiro:")
        print("     Windows:      .venv\\Scripts\\activate")
        print("     Mac/Linux:    source .venv/bin/activate\n")

    resposta = input("   Instalar agora? [S/n] ").strip().lower()
    if resposta and not resposta.startswith("s"):
        print("\n   Então rode você mesma:")
        print("     pip install -r gateway/requirements.txt "
              "-r dash_fazenda_sompo/requirements.txt")
        sys.exit(1)

    print()
    cod = subprocess.call([PY, "-m", "pip", "install",
                           "-r", os.path.join(RAIZ, "gateway", "requirements.txt"),
                           "-r", os.path.join(RAIZ, "dash_fazenda_sompo",
                                              "requirements.txt")])
    if cod != 0:
        print("\n[X] A instalação falhou. Rode na mão:")
        print("    pip install -r gateway/requirements.txt "
              "-r dash_fazenda_sompo/requirements.txt")
        sys.exit(1)
    print("\n[ok] pacotes instalados\n")


def normalizar_url(bruta):
    """Conserta o endereço da API antes de qualquer chamada.

    O erro mais comum é colar o ApiUrl (que já começa com https://) num lugar
    que também já tinha o prefixo, virando https://https://... — e aí o
    requests tenta resolver um host chamado literalmente "https".
    """
    u = bruta.strip().strip('"').strip("'").rstrip("/")

    # https://https://x  ou  https://http://x  -> x
    while re.match(r"^https?://https?:?/{0,2}", u) and u.count("://") > 1:
        u = u.split("://", 1)[1]
    u = re.sub(r"^https?:?/{0,2}", "", u)          # tira o esquema que sobrou
    u = "https://" + u

    partes = urllib.parse.urlparse(u)
    if not partes.netloc or "." not in partes.netloc or " " in partes.netloc:
        print(pintar("erro", f"endereço inválido: {bruta!r}"))
        print("      Cole o ApiUrl inteiro, uma vez só. Ele está em "
              "cloud/ENDERECOS.txt e é parecido com:")
        print("      https://ab12cd34.execute-api.us-east-1.amazonaws.com")
        sys.exit(1)

    if u != bruta.strip().rstrip("/"):
        print(pintar("aviso", f"endereço ajustado para {u}"))

    # o nome existe no DNS? erra aqui, agora, em vez de a cada 10 segundos
    try:
        socket.getaddrinfo(partes.hostname, 443)
    except socket.gaierror:
        print(pintar("erro", f"não consegui resolver o endereço {partes.hostname}"))
        print("      Confira se copiou o ApiUrl certo de cloud/ENDERECOS.txt,")
        print("      e se você está com internet.")
        sys.exit(1)
    return u


def pintar(nome, texto):
    if not USAR_COR:
        return f"[{nome}] {texto}"
    return f"\033[{CORES.get(nome, '37')}m[{nome}]\033[0m {texto}"


def acompanhar(nome, proc):
    """Lê a saída do processo e imprime com etiqueta, para você saber quem falou."""
    for linha in iter(proc.stdout.readline, ""):
        if parando:
            return
        linha = linha.rstrip()
        if not linha:
            continue
        # esconde o ruído do servidor de desenvolvimento do Flask
        if any(x in linha for x in ("WARNING: This is a development server",
                                    "Press CTRL+C to quit", "Debug mode:",
                                    " * Running on", " * Serving Flask",
                                    "Restarting with", "Debugger PIN",
                                    "127.0.0.1 - -", "Use a production WSGI")):
            continue
        print(pintar(nome, linha), flush=True)


def subir(nome, args, cwd, extra_env=None, espera=0):
    env = dict(os.environ)
    env["PYTHONUNBUFFERED"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env.update(extra_env or {})
    proc = subprocess.Popen([PY] + args, cwd=cwd, env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, encoding="utf-8", errors="replace",
                            bufsize=1)
    processos.append((nome, proc))
    threading.Thread(target=acompanhar, args=(nome, proc), daemon=True).start()
    if espera:
        time.sleep(espera)
    return proc


def esperar_responder(url, segundos=25, nome=""):
    """Só segue quando o serviço responde de verdade — evita a corrida em que
    o dashboard sobe antes da nuvem e conclui que está offline."""
    limite = time.time() + segundos
    while time.time() < limite:
        try:
            with urllib.request.urlopen(url, timeout=2):
                return True
        except urllib.error.HTTPError:
            return True            # respondeu, ainda que com erro: está de pé
        except Exception:
            time.sleep(0.6)
    print(pintar("erro", f"{nome} não respondeu em {segundos}s ({url})"), flush=True)
    return False


def parar(*_):
    global parando
    if parando:
        return
    parando = True
    print("\n" + pintar("parando", "encerrando tudo..."), flush=True)
    for nome, p in reversed(processos):
        try:
            if os.name == "nt":
                p.terminate()
            else:
                p.send_signal(signal.SIGINT)
        except Exception:
            pass
    tempo = time.time() + 5
    for nome, p in processos:
        try:
            p.wait(timeout=max(0.2, tempo - time.time()))
        except Exception:
            try:
                p.kill()
            except Exception:
                pass
    print(pintar("parando", "tudo encerrado."), flush=True)
    sys.exit(0)


def main():
    ap = argparse.ArgumentParser(description="Sobe o projeto SOMPO inteiro.")
    ap.add_argument("--sem-simulador", action="store_true",
                    help="não ligar o ESP32 falso (o ESP real vai mandar os dados)")
    ap.add_argument("--nuvem", default="",
                    help="URL da API na AWS; sem isso usa a nuvem local")
    ap.add_argument("--chave", default="troque-esta-chave", help="x-api-key do ingest")
    ap.add_argument("--email", default="admin@sompo.com.br")
    ap.add_argument("--senha", default="Sompo@2026")
    ap.add_argument("--devices", type=int, default=3)
    a = ap.parse_args()

    conferir_dependencias()

    signal.signal(signal.SIGINT, parar)
    try:
        signal.signal(signal.SIGTERM, parar)
    except Exception:
        pass

    api = normalizar_url(a.nuvem) if a.nuvem else "http://localhost:9000"
    ingest = api + "/ingest"

    print("=" * 68)
    print(" SOMPO — subindo o projeto inteiro")
    print(f"   nuvem ....... {api}{'  (local)' if not a.nuvem else '  (AWS)'}")
    print(f"   simulador ... {'desligado' if a.sem_simulador else f'{a.devices} tratores'}")
    print("=" * 68, flush=True)

    if not a.nuvem:
        modelo = os.path.join(RAIZ, "ml", "modelo_export.json")
        if not os.path.exists(modelo):
            print(pintar("erro", "falta o modelo. Rode antes:  "
                                 "python ml/reproduzir_modelo_colab.py"), flush=True)
            return 1
        subir("nuvem", [os.path.join("tests", "nuvem_local.py")], RAIZ)
        if not esperar_responder(api + "/_dump", nome="a nuvem local"):
            parar()

    subir("gateway", ["gateway.py"], os.path.join(RAIZ, "gateway"),
          {"AWS_INGEST_URL": ingest, "INGEST_API_KEY": a.chave})
    esperar_responder("http://localhost:8080/health", nome="o gateway")

    subir("dashboard", ["app.py"], os.path.join(RAIZ, "dash_fazenda_sompo"),
          {"API_BASE": api, "MODO_AUTH": "proprio", "FLASK_DEBUG": "0",
           "SERVICE_EMAIL": a.email, "SERVICE_PASSWORD": a.senha})
    esperar_responder("http://localhost:5000/api/config", nome="o dashboard")

    if not a.sem_simulador:
        subir("esp32", ["simulador_esp32.py", "--url", "http://localhost:8080/ingest",
                        "--api-key", a.chave, "--devices", str(a.devices)],
              os.path.join(RAIZ, "gateway"))

    # confere de verdade se o dashboard enxergou a nuvem
    time.sleep(2)
    try:
        import json
        with urllib.request.urlopen("http://localhost:5000/api/config", timeout=5) as r:
            cfg = json.loads(r.read())
        if cfg.get("modo") == "nuvem":
            print("\n" + pintar("ok", f"dashboard conectado à nuvem ({cfg['api_base']})"))
        else:
            print("\n" + pintar("erro", "o dashboard subiu em modo OFFLINE — "
                                        "o selo vai ficar cinza"))
    except Exception as e:
        print("\n" + pintar("erro", f"não consegui conferir o dashboard: {e}"))

    print("\n" + "=" * 68)
    print("  ABRA NO NAVEGADOR:   http://localhost:5000")
    print("  login:               " + a.email + " / " + a.senha)
    print("  painel do gateway:   http://localhost:8080/painel")
    print("  parar tudo:          Ctrl+C aqui nesta janela")
    print("=" * 68 + "\n", flush=True)

    while True:
        time.sleep(1)
        for nome, p in processos:
            if p.poll() is not None and not parando:
                print(pintar("erro", f"o processo '{nome}' morreu "
                                     f"(código {p.returncode}). Veja o erro acima."),
                      flush=True)
                parar()


if __name__ == "__main__":
    sys.exit(main() or 0)
