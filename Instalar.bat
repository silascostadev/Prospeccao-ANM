@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

set "VENV=C:\ProspeccaoANM\venv"
if defined PROSPEC_VENV set "VENV=%PROSPEC_VENV%"

rem Procura um Python 3.12 que realmente execute (o atalho da Microsoft Store não serve).
set "CHECAR=import sys; sys.exit(0 if sys.version_info[:2] == (3, 12) else 1)"

py -3.12 -c "%CHECAR%" >nul 2>&1
if not errorlevel 1 goto usar_py
python -c "%CHECAR%" >nul 2>&1
if not errorlevel 1 goto usar_python
"%LOCALAPPDATA%\Programs\Python\Python312\python.exe" -c "%CHECAR%" >nul 2>&1
if not errorlevel 1 goto usar_local

echo.
echo ERRO: o Python 3.12 não foi encontrado neste computador.
echo Instale com o comando:  winget install Python.Python.3.12
echo Depois feche esta janela e rode o Instalar.bat novamente.
goto falha

:usar_py
set PYTHON=py -3.12
goto criar_venv
:usar_python
set PYTHON=python
goto criar_venv
:usar_local
set PYTHON="%LOCALAPPDATA%\Programs\Python\Python312\python.exe"

:criar_venv
if exist "%VENV%\Scripts\python.exe" goto instalar
echo Criando o ambiente Python em "%VENV%"...
%PYTHON% -m venv "%VENV%"
if errorlevel 1 goto erro_venv

:instalar
echo Instalando as dependências (pode demorar alguns minutos)...
rem constraints.txt fixa as versões validadas (o outro PC fica igual ao de desenvolvimento)
"%VENV%\Scripts\python.exe" -m pip install -c constraints.txt -e .[dev]
if errorlevel 1 goto erro_pip

rem Tarefa diária no Agendador de Tarefas do Windows, no horário do config.json (padrão 07:00).
rem Com PROSPEC_SEM_TAREFA=1 a tarefa não é registrada. Se falhar, só avisa: o app funciona assim mesmo.
echo.
echo Agendando a atualização diária da base da ANM...
"%VENV%\Scripts\python.exe" -m prospec.agendador
if errorlevel 1 echo A instalação continua: o app atualiza a base quando é aberto.

echo.
echo Instalação concluída com sucesso.
pause
exit /b 0

:erro_venv
echo.
echo ERRO: não foi possível criar o ambiente Python em "%VENV%".
goto falha

:erro_pip
echo.
echo ERRO: falha ao instalar as dependências. Verifique a conexão com a internet e tente novamente.

:falha
pause
exit /b 1
