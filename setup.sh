#!/usr/bin/env bash
# Prepara o projeto num clone novo (Mac/Linux): cria o .venv, instala as dependências e monta o cubo de dados.
# Uso: ./setup.sh   (o ./demo.sh chama este script sozinho na primeira vez)
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -x ".venv/bin/python" ]; then
  PY=""
  for c in python3 python; do
    if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)'; then
      PY="$c"; break
    fi
  done
  if [ -z "$PY" ]; then
    echo "Python 3.10+ não encontrado. Instale em https://www.python.org/downloads/ e rode ./setup.sh de novo."
    exit 1
  fi
  echo "[1/3] criando o ambiente .venv ..."
  "$PY" -m venv .venv
fi

echo "[2/3] instalando as dependências (requirements-dev.txt) ..."
.venv/bin/python -m pip install --disable-pip-version-check -q --upgrade pip >/dev/null
.venv/bin/python -m pip install --disable-pip-version-check -q -r requirements-dev.txt

echo "[3/3] montando o cubo de dados (src/cube.py) ..."
.venv/bin/python src/cube.py

echo
echo "Pronto. Rode ./demo.sh para ver o agente ao vivo."
