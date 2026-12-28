#!/bin/bash
# Sobe o site inteiro em Docker (app, Caddy com HTTPS e um e-mail falso) e percorre o caminho de um cliente.
# Precisa das portas 18443 e 8025 livres. Não mexe no seu .env nem nos dados de produção.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p teste/tmp
openssl req -x509 -newkey rsa:2048 -nodes -days 2 -subj /CN=correio -addext "subjectAltName=DNS:correio" \
  -keyout teste/tmp/correio.key -out teste/tmp/correio.pem 2>/dev/null
chmod 644 teste/tmp/correio.key
sed -e 's#^DOMINIO=.*#DOMINIO=localhost#' -e 's#^PAPERO_URL=.*#PAPERO_URL=https://localhost:18443#' \
  -e "s#^PAPERO_SEGREDO=.*#PAPERO_SEGREDO=$(openssl rand -hex 32)#" -e 's#^PAPERO_SMTP=.*#PAPERO_SMTP=smtp://correio:1025#' \
  -e 's#^PAPERO_RESPONSAVEL=.*#PAPERO_RESPONSAVEL=Teste#' -e 's#^PAPERO_EXEMPLOS=.*#PAPERO_EXEMPLOS=#' \
  -e 's#^PAPERO_CONTRATOS=.*#PAPERO_CONTRATOS=nao#' exemplo.env > teste/tmp/env
dc() { docker compose -p papero-teste --env-file teste/tmp/env -f compose.yaml -f teste/compose.teste.yaml "$@"; }
export PAPERO_ENV=teste/tmp/env
trap 'dc logs --tail 40 app; dc down -v' EXIT
dc up -d --build
python3 teste/cliente.py
