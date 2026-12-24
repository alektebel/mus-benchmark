#!/usr/bin/env bash
# ExecStartPre (root) of mus-table: AWS Parameter Store `/mus/live` ->
# /etc/mus/secrets.env (mode 600), read by systemd right before the server
# starts. The instance role may read only this parameter (encrypted). Rotate a key by
# updating the parameter and restarting the service. Values are never printed.
set -euo pipefail
out=/etc/mus/secrets.env
if ! json=$(aws ssm get-parameter --region "${AWS_REGION:-eu-west-1}" \
      --name "${MUS_SECRETS_PARAMETER:-/mus/live}" --with-decryption \
      --query Parameter.Value --output text 2>/dev/null); then
  echo "secrets: fetch from Parameter Store failed; keeping the previous file" >&2
  exit 0
fi
umask 077
printf '%s' "$json" | python3 -c '
import json, sys
for k, v in json.load(sys.stdin).items():
    print(f"{k}={v}")' > "$out.tmp"
mv "$out.tmp" "$out"
echo "secrets: $(cut -d= -f1 "$out" | paste -sd, -) loaded from Parameter Store"
