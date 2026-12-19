#!/bin/bash
# Ship the committed API and a fresh web build to the server.
# usage: deploy/release.sh <ssh-host> <site-address>   e.g. deploy/release.sh andaaz 52-203-185-65.sslip.io
set -euo pipefail
HOST=$1 SITE=$2
SSH_OPTS=(${SSH_CONFIG:+-F "$SSH_CONFIG"})
cd "$(dirname "$0")/.."
TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT
npm --prefix web run build >/dev/null
git archive --format=tar.gz -o "$TMP/app.tgz" HEAD api requirements.lock
COPYFILE_DISABLE=1 tar czf "$TMP/web.tgz" -C web/dist .
scp -q ${SSH_OPTS[@]+"${SSH_OPTS[@]}"} "$TMP/app.tgz" "$TMP/web.tgz" deploy/andaaz.service deploy/Caddyfile "$HOST:/tmp/"
ssh ${SSH_OPTS[@]+"${SSH_OPTS[@]}"} "$HOST" SITE="$SITE" 'bash -s' <<'REMOTE'
set -euo pipefail
sudo rm -rf /opt/andaaz/app.new /opt/andaaz/web.new && sudo mkdir -p /opt/andaaz/app.new /opt/andaaz/web.new
sudo tar xzf /tmp/app.tgz -C /opt/andaaz/app.new && sudo tar xzf /tmp/web.tgz -C /opt/andaaz/web.new
[ -d /opt/andaaz/venv ] || sudo python3.12 -m venv /opt/andaaz/venv
sudo /opt/andaaz/venv/bin/pip install -q -r /opt/andaaz/app.new/requirements.lock
sudo rm -rf /opt/andaaz/app /opt/andaaz/web
sudo mv /opt/andaaz/app.new /opt/andaaz/app && sudo mv /opt/andaaz/web.new /opt/andaaz/web
sudo chmod -R a+rX /opt/andaaz/web && sudo chown -R andaaz:andaaz /opt/andaaz/app
sudo cp /tmp/andaaz.service /etc/systemd/system/andaaz.service
sed "s/{\$SITE}/$SITE/" /tmp/Caddyfile | sudo tee /etc/caddy/Caddyfile >/dev/null
sudo systemctl daemon-reload && sudo systemctl enable -q andaaz && sudo systemctl restart andaaz caddy
sleep 3 && curl -fsS 127.0.0.1:8000/health && echo
REMOTE
