@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

rem Abre o Prospecção ANM: servidor em 127.0.0.1 (porta do config.json) e o navegador.
rem Se o app já está aberto, só abre o navegador.

set "VENV=C:\ProspeccaoANM\venv"
if defined PROSPEC_VENV set "VENV=%PROSPEC_VENV%"

if not exist "%VENV%\Scripts\python.exe" goto sem_venv

title Prospecção ANM
"%VENV%\Scripts\python.exe" -m prospec.iniciar
if errorlevel 1 goto falha
exit /b 0

:sem_venv
echo.
echo ERRO: o ambiente Python não foi encontrado em "%VENV%".
echo Rode o Instalar.bat primeiro (ou defina PROSPEC_VENV com a pasta do ambiente).
goto falha

:falha
echo.
echo O Prospecção ANM não pôde ser aberto. Leia a mensagem acima.
pause
exit /b 1
