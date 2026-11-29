@echo off
chcp 65001 >nul
title SOMPO - Iniciar junto com o Windows

rem ===========================================================================
rem  Coloca (ou tira) o LIGAR_DEMO.bat na pasta de inicializacao do Windows.
rem  Com isso, o gateway sobe sozinho quando voce liga o notebook e no dia da
rem  apresentacao nao ha passo nenhum a fazer.
rem ===========================================================================

cd /d "%~dp0"
set "INICIO=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"
set "ATALHO=%INICIO%\SOMPO Gateway.lnk"

echo.
echo  ===========================================================
echo   Iniciar o gateway junto com o Windows
echo  ===========================================================
echo.

if exist "%ATALHO%" (
  echo  Hoje o gateway JA inicia junto com o Windows.
  echo.
  choice /c SN /n /m "  Quer remover isso? [S/N] "
  if errorlevel 2 goto fim
  del "%ATALHO%"
  echo.
  echo  [ok] Removido. O gateway nao sobe mais sozinho.
  goto fim
)

echo  Isso vai criar um atalho em:
echo    %INICIO%
echo.
choice /c SN /n /m "  Confirma? [S/N] "
if errorlevel 2 goto fim

powershell -NoProfile -Command ^
  "$w = New-Object -ComObject WScript.Shell;" ^
  "$s = $w.CreateShortcut('%ATALHO%');" ^
  "$s.TargetPath = '%~dp0LIGAR_DEMO.bat';" ^
  "$s.WorkingDirectory = '%~dp0';" ^
  "$s.WindowStyle = 7;" ^
  "$s.Description = 'Sobe o gateway do projeto SOMPO';" ^
  "$s.Save()"

if exist "%ATALHO%" (
  echo.
  echo  [ok] Pronto. Na proxima vez que ligar o notebook, o gateway sobe sozinho.
  echo       Para desfazer, rode este mesmo arquivo de novo.
) else (
  echo.
  echo  [X] Nao consegui criar o atalho. Use o LIGAR_DEMO.bat na mao.
)

:fim
echo.
pause
