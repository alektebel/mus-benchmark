#!/usr/bin/env bash
# ExecStartPre (root) of mus-table: AWS Secrets Manager `mus/live` ->
# /etc/mus/secrets.env (mode 600), read by systemd right before the server
# starts. The instance role may read only this secret. Rotate a key by updating
# the secret and restarting the service. Values are never printed.
set -euo pipefail
out=/etc/mus/secrets.env
if ! json=$(aws secretsmanager get-secret-value --region "${AWS_REGION:-eu-west-1}" \
      --secret-id "${MUS_SECRET_ID:-mus/live}" --query SecretString --output text 2>/dev/null); then
  echo "secrets: fetch from Secrets Manager failed; keeping the previous file" >&2
  exit 0
fi
umask 077
printf '%s' "$json" | python3 -c '
import json, sys
for k, v in json.load(sys.stdin).items():
    print(f"{k}={v}")' > "$out.tmp"
mv "$out.tmp" "$out"
echo "secrets: $(cut -d= -f1 "$out" | paste -sd, -) loaded from Secrets Manager"
