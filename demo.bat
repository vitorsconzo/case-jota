@echo off
rem Demo ao vivo: roda o agente sobre a base e abre as mensagens na simulacao do WhatsApp do Jota.
rem Uso: duplo clique, ou no terminal:  .\demo   (plano B sem rodar o agente:  .\demo --sem-rodar)
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" src\demo_whatsapp.py %*
) else (
    python src\demo_whatsapp.py %*
)
