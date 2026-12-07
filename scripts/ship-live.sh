#!/usr/bin/env bash
# Ship the live table: tests → git push → EC2 pull/restart → optional static page.
#
# Usage:
#   scripts/ship-live.sh              # tests + push + backend deploy
#   scripts/ship-live.sh --page       # also rebuild diegoatencia.dev/mus/
#   scripts/ship-live.sh --dry-run    # tests only
#   SKIP_PUSH=1 scripts/ship-live.sh  # deploy whatever is already on origin/master
set -euo pipefail
cd "$(dirname "$0")/.."

HOST="${MUS_EC2_HOST:-34.253.36.5}"
USER="${MUS_EC2_USER:-ec2-user}"
PEM="${MUS_EC2_PEM:-$HOME/.ssh/mus-table.pem}"
APP_DIR="${MUS_APP_DIR:-/opt/mus/app}"
BACKEND_URL="${MUS_BACKEND:-https://${HOST}.sslip.io}"
PAGES_DIR="${PAGES_DIR:-$HOME/Github/alektebel.github.io}"
DRY=0
DO_PAGE=0
for arg in "$@"; do
  case "$arg" in
    --dry-run) DRY=1 ;;
    --page) DO_PAGE=1 ;;
    -h|--help)
      sed -n '2,12p' "$0"
      exit 0
      ;;
    *) echo "unknown arg: $arg" >&2; exit 2 ;;
  esac
done

echo "==> tests"
export PYTHONPATH=src
export MUS_ALLOW_NVIDIA=0
python -m unittest discover -s tests -q
MUS_BACKEND=https://example.test \
  bash publish/build_static_play.sh /tmp/mus-ship-check.html >/dev/null
rm -f /tmp/mus-ship-check.html
echo "    ok"

if [[ "$DRY" -eq 1 ]]; then
  echo "==> dry-run: skipping push/deploy"
  exit 0
fi

if [[ "${SKIP_PUSH:-0}" != "1" ]]; then
  echo "==> push origin"
  branch=$(git rev-parse --abbrev-ref HEAD)
  if [[ "$branch" != "master" && "$branch" != "main" ]]; then
    echo "refuse to ship from branch '$branch' (expected master/main)" >&2
    exit 1
  fi
  if [[ -n "$(git status --porcelain)" ]]; then
    echo "working tree dirty — commit first (or SKIP_PUSH=1 to deploy remote tip)" >&2
    git status --short
    exit 1
  fi
  git push origin HEAD
fi

remote_sha=$(git rev-parse origin/master 2>/dev/null || git rev-parse origin/main)
echo "==> deploy $remote_sha → ${USER}@${HOST}:${APP_DIR}"

_ssh() {
  if [[ -f "$PEM" ]]; then
    ssh -i "$PEM" -o StrictHostKeyChecking=accept-new "${USER}@${HOST}" "$@"
    return
  fi
  # EC2 Instance Connect when the PEM is missing (common on fresh laptops).
  if ! command -v aws >/dev/null; then
    echo "no PEM at $PEM and aws CLI missing" >&2
    exit 1
  fi
  local iid region az
  region="${AWS_REGION:-eu-west-1}"
  iid=$(aws ec2 describe-instances --region "$region" \
    --filters "Name=ip-address,Values=${HOST}" "Name=instance-state-name,Values=running" \
    --query 'Reservations[0].Instances[0].InstanceId' --output text)
  az=$(aws ec2 describe-instances --region "$region" --instance-ids "$iid" \
    --query 'Reservations[0].Instances[0].Placement.AvailabilityZone' --output text)
  aws ec2-instance-connect send-ssh-public-key --region "$region" \
    --instance-id "$iid" --availability-zone "$az" \
    --instance-os-user "$USER" \
    --ssh-public-key "file://$HOME/.ssh/id_ed25519.pub" >/dev/null
  ssh -o StrictHostKeyChecking=accept-new "${USER}@${HOST}" "$@"
}

_ssh "sudo -u mus git -C ${APP_DIR} fetch origin && \
      sudo -u mus git -C ${APP_DIR} checkout -q master && \
      sudo -u mus git -C ${APP_DIR} reset --hard ${remote_sha} && \
      sudo -u mus /opt/mus/venv/bin/pip install -q -r ${APP_DIR}/requirements.txt && \
      sudo systemctl restart mus-table && \
      sleep 1 && \
      curl -fsS ${BACKEND_URL}/healthz && echo"

echo "==> backend healthy at ${BACKEND_URL}/healthz"

if [[ "$DO_PAGE" -eq 1 ]]; then
  echo "==> rebuild static page → ${PAGES_DIR}/mus/index.html"
  MUS_BACKEND="$BACKEND_URL" bash publish/build_static_play.sh \
    "${PAGES_DIR}/mus/index.html"
  echo "    commit+push the site repo yourself when ready"
fi

echo "==> ship done"
