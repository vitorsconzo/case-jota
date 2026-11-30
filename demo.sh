#!/usr/bin/env bash
# Demo ao vivo (Mac/Linux): roda o agente sobre a base e abre as mensagens na simulação do WhatsApp do Jota.
# Uso: ./demo.sh   (plano B sem rodar o agente: ./demo.sh --sem-rodar)
# Num clone novo, a primeira vez instala tudo sozinho (setup.sh): leva alguns minutos.
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -x ".venv/bin/python" ] || [ ! -f "outputs/tabelas/cube_conta_mes.csv" ]; then
  ./setup.sh
fi
.venv/bin/python src/demo_whatsapp.py "$@"
