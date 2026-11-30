@echo off
rem Demo ao vivo: roda o agente sobre a base e abre as mensagens na simulacao do WhatsApp do Jota.
rem Uso: duplo clique, ou no terminal:  .\demo   (plano B sem rodar o agente:  .\demo --sem-rodar)
rem Num clone novo, a primeira vez instala tudo sozinho (setup.bat): leva alguns minutos.
setlocal
cd /d "%~dp0"
rem caminho completo (%~dp0): funciona mesmo onde o Windows não procura scripts na pasta atual
if not exist ".venv\Scripts\python.exe" (
    call "%~dp0setup.bat" || goto erro
) else if not exist "outputs\tabelas\cube_conta_mes.csv" (
    call "%~dp0setup.bat" || goto erro
)
".venv\Scripts\python.exe" src\demo_whatsapp.py %*
exit /b %errorlevel%

:erro
echo.
echo Nao consegui preparar o ambiente. Veja a mensagem acima ou rode .\setup.
pause
exit /b 1
