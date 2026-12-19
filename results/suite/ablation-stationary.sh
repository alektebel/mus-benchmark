#!/bin/bash
# Score assumption check (2026-12-19): Sonnet on the 172 mislead items away from 0-0, with one sentence saying
# the players' habits do not depend on the score. Runs after the history ablation. Resumable; stops on API failure.
cd /home/diego/orca/workspaces/mus-benchmark/megamouth || exit 1
export PYTHONPATH=src
PY=~/Desarrollo/mus-benchmark/.venv/bin/python; A=results/ordago-ablation
while pgrep -f "^bash results/suite/ablation-sonnet.sh" >/dev/null; do sleep 30; done
$PY -u -m musbench.probes.run_suite --suite dataset --dataset $A/stationary.jsonl --models claude-cli:claude-sonnet-5-5 \
    --max-calls 200 --workers 2 --out $A/sonnet-stationary.jsonl >> $A/sonnet-stationary.log 2>&1
echo "$(date +%T) stationary: $(tail -1 $A/sonnet-stationary.log | cut -c1-120)" >> $A/ablation.log
