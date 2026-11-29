#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ligar_demo.py — a mesma coisa que o LIGAR_DEMO.bat, mas em Python.

Para que serve
    O .bat é mais prático (clique duplo), mas o Windows às vezes se recusa a
    executar um .bat que veio de dentro de um .zip baixado, e aí a janela nem
    abre. Este arquivo é o plano B: ele faz exatamente os mesmos cinco passos
    e, por ser Python, os erros aparecem na tela em vez de desaparecerem.

Como rodar
    Abra a pasta do projeto no Explorer, clique na barra de endereço, digite
    cmd e Enter. Na janela preta que abrir:

        py ligar_demo.py

    (se o py não existir, use:  python ligar_demo.py)

O que ele faz
    1. confere que o Python e a pasta do gateway estão onde deveriam
    2. descobre o IPv4 deste notebook
    3. avisa se esse IP mudou desde a última vez (porque aí o ESP32 precisa
       ser regravado com o IP novo)
    4. sobe o gateway em outra janela e espera ele responder
    5. abre o painel do gateway e a tela de login do dashboard publicado

Não precisa de credencial da AWS: o gateway fala com a nuvem usando a chave
de API que já está em gateway/.env.
"""

import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser

AQUI = os.path.dirname(os.path.abspath(__file__))
PORTA = 8080
SITE = ("http://sompo-tropa-elite-site-932698380344"
        ".s3-website-us-east-1.amazonaws.com/login.html")
ARQUIVO_ULTIMO_IP = os.path.join(AQUI, ".ultimo_ip")


def diga(marca: str, texto: str) -> None:
    print(f"  [{marca}] {texto}", flush=True)


def ip_deste_notebook() -> str:
    """IPv4 da interface que sai para a rede (o hotspot, no nosso caso).

    Abrir um socket UDP para um endereço externo não envia pacote nenhum, mas
    faz o sistema escolher a interface de saída — é assim que descobrimos qual
    IP o ESP32 tem que procurar.
    """
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def gateway_respondeu(timeout: float = 1.0) -> bool:
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{PORTA}/health", timeout=timeout)
        return True
    except (urllib.error.URLError, OSError):
        return False


def main() -> int:
    print()
    print("  ===========================================================")
    print("   SOMPO Challenge - Tropa de Elite")
    print("   Ligando a demonstracao")
    print("  ===========================================================")
    print()

    # 1) o gateway esta onde deveria?
    gateway_py = os.path.join(AQUI, "gateway", "gateway.py")
    if not os.path.isfile(gateway_py):
        diga("X", "nao achei gateway/gateway.py ao lado deste arquivo.")
        diga(" ", f"este script esta em: {AQUI}")
        diga(" ", "ele precisa ficar na raiz do projeto, junto da pasta gateway.")
        return 1
    diga("ok", f"Python {sys.version.split()[0]}")

    # 2) IP deste notebook
    ip = ip_deste_notebook()
    diga("ok", f"IP deste notebook: {ip}")

    # 3) o IP mudou?
    anterior = None
    if os.path.isfile(ARQUIVO_ULTIMO_IP):
        with open(ARQUIVO_ULTIMO_IP, encoding="utf-8") as f:
            anterior = f.read().strip() or None
    if anterior and anterior != ip:
        print()
        print("  ###########################################################")
        print("   ATENCAO: o IP mudou desde a ultima vez.")
        print(f"       antes: {anterior}")
        print(f"       agora: {ip}")
        print()
        print("   O ESP32 vai continuar tentando o IP antigo. Abra o")
        print("   firmware, troque a linha GATEWAY_URL para")
        print(f"       http://{ip}:{PORTA}/ingest")
        print("   e regrave a placa.")
        print("  ###########################################################")
        print()
    with open(ARQUIVO_ULTIMO_IP, "w", encoding="utf-8") as f:
        f.write(ip)

    # 4) subir o gateway (se ja estiver no ar, nao sobe outro)
    if gateway_respondeu():
        diga("ok", "o gateway ja estava no ar — aproveitando o que esta rodando")
    else:
        diga("..", f"subindo o gateway na porta {PORTA}")
        pasta = os.path.join(AQUI, "gateway")
        if os.name == "nt":
            # janela propria, para o erro do Python ficar visivel
            subprocess.Popen(
                ["cmd", "/k", sys.executable, "gateway.py"],
                cwd=pasta,
                creationflags=subprocess.CREATE_NEW_CONSOLE,
            )
        else:
            subprocess.Popen([sys.executable, "gateway.py"], cwd=pasta)

        for _ in range(30):
            if gateway_respondeu():
                break
            time.sleep(1)
        else:
            diga("X", "o gateway nao respondeu em 30 segundos.")
            diga(" ", "olhe a outra janela: o erro do Python esta la.")
            return 1
        diga("ok", "gateway no ar")

    # 5) abrir as abas
    diga("..", "abrindo o painel do gateway e o dashboard")
    webbrowser.open(f"http://{ip}:{PORTA}/painel")
    time.sleep(2)
    webbrowser.open(SITE)

    print()
    print("  ===========================================================")
    print("   TUDO PRONTO")
    print()
    print(f"   Gateway:   http://{ip}:{PORTA}/painel")
    print(f"   No ESP32:  http://{ip}:{PORTA}/ingest")
    print()
    print("   Agora e so ligar a placa. As leituras aparecem sozinhas.")
    print("  ===========================================================")
    print()
    return 0


if __name__ == "__main__":
    codigo = main()
    if os.name == "nt":
        input("  Pressione Enter para fechar. ")
    sys.exit(codigo)
