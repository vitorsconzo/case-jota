@echo off
rem Prepara o projeto num clone novo: cria o .venv, instala as dependencias e monta o cubo de dados.
rem Uso: .\setup   (o .\demo chama este script sozinho na primeira vez)
setlocal
cd /d "%~dp0"

if exist ".venv\Scripts\python.exe" goto instalar

rem acha um Python 3.10+ de verdade (o "python" da Microsoft Store e so um atalho vazio)
set "PY="
python -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul && set "PY=python"
if not defined PY py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul && set "PY=py -3"
if not defined PY (
    echo.
    echo Python 3.10+ nao encontrado. Instale em https://www.python.org/downloads/
    echo e marque "Add python.exe to PATH" na instalacao. Depois rode .\setup de novo.
    exit /b 1
)
echo [1/3] criando o ambiente .venv ...
%PY% -m venv .venv || exit /b 1

:instalar
echo [2/3] instalando as dependencias (requirements-dev.txt) ...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q --upgrade pip >nul
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements-dev.txt || exit /b 1

echo [3/3] montando o cubo de dados (src\cube.py) ...
".venv\Scripts\python.exe" src\cube.py || exit /b 1

echo.
echo Pronto. Rode .\demo para ver o agente ao vivo.
exit /b 0
