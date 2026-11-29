@echo off
setlocal EnableDelayedExpansion
title SOMPO - Gateway da demonstracao

rem ===========================================================================
rem  LIGAR_DEMO.bat
rem
rem  Clique duas vezes neste arquivo e pronto: ele sobe o gateway e abre as
rem  duas abas da demonstracao. Nao precisa de VS Code, nao precisa digitar
rem  comando e NAO precisa de credencial da AWS (o gateway usa a chave de API
rem  que ja esta em gateway\.env).
rem
rem  Se esta janela piscar e fechar, ou se nada acontecer, leia o arquivo
rem  ligar_demo.log que aparece nesta mesma pasta: ele grava cada passo.
rem
rem  Para fechar tudo depois: feche esta janela preta.
rem ===========================================================================

cd /d "%~dp0"
set "LOG=%~dp0ligar_demo.log"
> "%LOG%" echo [inicio] %DATE% %TIME%
>>"%LOG%" echo [pasta ] %CD%

echo.
echo  ===========================================================
echo   SOMPO Challenge - Tropa de Elite
echo   Ligando a demonstracao
echo  ===========================================================
echo.

rem ---------------------------------------------------- 1) achar o Python
set "PY="
where py >nul 2>&1 && set "PY=py -3"
if not defined PY ( where python >nul 2>&1 && set "PY=python" )
if not defined PY (
  echo  [X] Python nao encontrado neste computador.
  echo      Instale em https://python.org e marque "Add Python to PATH".
  >>"%LOG%" echo [erro  ] Python nao encontrado no PATH
  echo.
  echo  Pressione uma tecla para fechar.
  pause >nul
  exit /b 1
)
echo  [ok] Python encontrado: !PY!
>>"%LOG%" echo [ok    ] Python = !PY!

rem ------------------------------------------- 2) descobrir o IP do notebook
rem  Procura so por "IPv4" (sem acento) para funcionar em qualquer idioma
rem  e em qualquer pagina de codigo do console.
set "IP="
for /f "tokens=2 delims=:" %%a in ('ipconfig ^| findstr /i /c:"IPv4"') do (
  if not defined IP (
    set "IP=%%a"
    set "IP=!IP: =!"
  )
)
if not defined IP (
  echo  [!] Nao consegui ler o IPv4 do ipconfig. Usando 127.0.0.1.
  >>"%LOG%" echo [aviso ] ipconfig nao devolveu IPv4
  set "IP=127.0.0.1"
)
echo  [ok] IP deste notebook: !IP!
>>"%LOG%" echo [ok    ] IP = !IP!
echo.

rem ------------------------------------------ 3) avisar se o IP mudou
set "ANTERIOR="
if exist ".ultimo_ip" set /p ANTERIOR=<.ultimo_ip
if defined ANTERIOR (
  if not "!ANTERIOR!"=="!IP!" (
    echo  ###########################################################
    echo   ATENCAO: o IP mudou desde a ultima vez.
    echo       antes: !ANTERIOR!
    echo       agora: !IP!
    echo.
    echo   O ESP32 vai continuar tentando o IP antigo. Abra o
    echo   firmware, troque a linha GATEWAY_URL para
    echo       http://!IP!:8080/ingest
    echo   e regrave a placa.
    echo  ###########################################################
    >>"%LOG%" echo [aviso ] IP mudou: !ANTERIOR! -^> !IP!
    echo.
  )
)
> .ultimo_ip echo !IP!

rem ------------------------------------------------- 4) subir o gateway
if not exist "%~dp0gateway\gateway.py" (
  echo  [X] Nao achei gateway\gateway.py nesta pasta.
  echo      Este .bat tem que ficar na raiz do projeto, junto da pasta gateway.
  >>"%LOG%" echo [erro  ] gateway\gateway.py nao existe
  echo.
  echo  Pressione uma tecla para fechar.
  pause >nul
  exit /b 1
)

echo  [..] Subindo o gateway na porta 8080
>>"%LOG%" echo [passo ] iniciando gateway
start "SOMPO gateway" cmd /k "cd /d "%~dp0gateway" && %PY% gateway.py"

rem esperar o gateway responder (ate 30 segundos)
set /a TENTATIVA=0
:esperar
set /a TENTATIVA+=1
%PY% -c "import urllib.request,sys;urllib.request.urlopen('http://127.0.0.1:8080/health',timeout=1);sys.exit(0)" >nul 2>&1
if not errorlevel 1 goto pronto
if !TENTATIVA! GEQ 30 goto desistiu
timeout /t 1 /nobreak >nul
goto esperar

:desistiu
echo  [X] O gateway nao respondeu em 30 segundos.
echo      Olhe a outra janela ("SOMPO gateway"): o erro do Python esta la.
>>"%LOG%" echo [erro  ] gateway nao respondeu em 30s
echo.
echo  Pressione uma tecla para fechar.
pause >nul
exit /b 1

:pronto
echo  [ok] Gateway no ar
>>"%LOG%" echo [ok    ] gateway respondeu em !TENTATIVA!s
echo.

rem -------------------------------------------------- 5) abrir as abas
echo  [..] Abrindo o painel do gateway e o dashboard
start "" "http://!IP!:8080/painel"
timeout /t 2 /nobreak >nul
start "" "http://sompo-tropa-elite-site-932698380344.s3-website-us-east-1.amazonaws.com/login.html"
>>"%LOG%" echo [ok    ] abas abertas

echo.
echo  ===========================================================
echo   TUDO PRONTO
echo.
echo   Gateway:   http://!IP!:8080/painel
echo   No ESP32:  http://!IP!:8080/ingest
echo.
echo   Agora e so ligar a placa. As leituras aparecem sozinhas.
echo   Para encerrar, feche esta janela e a janela do gateway.
echo  ===========================================================
echo.
>>"%LOG%" echo [fim   ] ok
echo  Pode deixar esta janela aberta. Pressione uma tecla para fechar.
pause >nul
