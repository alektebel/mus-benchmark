#!/usr/bin/env bash
# Runs ON the live-table instance (piped over ssh): deploy one commit.
#   ssh host 'bash -s' -- <sha> < deploy/live-remote.sh
# Secrets never pass through here: on every start the service runs
# deploy/fetch-secrets.sh, which reads AWS Parameter Store `/mus/live` with the
# instance role and writes /etc/mus/secrets.env (mode 600).
set -euo pipefail
SHA="${1:?commit sha}"
APP=/opt/mus/app

echo "--- code -> $SHA"
sudo -u mus git -C "$APP" fetch -q origin
sudo -u mus git -C "$APP" checkout -q master
sudo -u mus git -C "$APP" reset -q --hard "$SHA"
# service reads the pipeline's secrets and keeps the Claude spend total on
# disk that survives reboots and deploys (/tmp does not)
sudo mkdir -p /var/lib/mus /etc/systemd/system/mus-table.service.d
sudo chown mus:mus /var/lib/mus
sudo tee /etc/systemd/system/mus-table.service.d/10-pipeline.conf >/dev/null <<'CONF'
[Service]
ExecStartPre=+/opt/mus/app/deploy/fetch-secrets.sh
EnvironmentFile=-/etc/mus/secrets.env
Environment=MUS_ANTHROPIC_SPEND_STATE=/var/lib/mus/anthropic-spend.json
Environment=MUS_ANTHROPIC_BUDGET_EUR=10
# Claude sits out until mus/live has a working key; delete this line to seat it
Environment=MUS_ANTHROPIC_POOL=
CONF
sudo systemctl daemon-reload

echo "--- dependencies"
sudo -u mus /opt/mus/venv/bin/pip install -q -r "$APP/requirements.txt"
echo "--- restart"
sudo systemctl restart mus-table
for i in $(seq 1 15); do
  curl -fsS http://127.0.0.1:8080/healthz >/dev/null 2>&1 && break
  sleep 1
done
systemctl is-active mus-table
sudo journalctl -u mus-table --since "-2 min" -o cat | grep "loaded from Parameter Store" >/dev/null \
  && echo "secrets: loaded from Parameter Store" \
  || echo "::warning::secrets were not fetched on this start; the previous file is in use"
curl -fsS http://127.0.0.1:8080/healthz && echo
curl -fsS http://127.0.0.1:8080/api/status && echo
