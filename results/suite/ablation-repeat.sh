#!/bin/bash
# Run-to-run noise (2026-12-19): Sonnet again on the same 172 mislead items away from 0-0, original prompt.
cd /home/diego/orca/workspaces/mus-benchmark/megamouth || exit 1
export PYTHONPATH=src
PY=~/Desarrollo/mus-benchmark/.venv/bin/python; A=results/ordago-ablation
$PY -u -m musbench.probes.run_suite --suite dataset --dataset $A/repeat172.jsonl --models claude-cli:claude-sonnet-5-5 \
    --max-calls 200 --workers 2 --out $A/sonnet-repeat.jsonl >> $A/sonnet-repeat.log 2>&1
echo "$(date +%T) repeat: $(tail -1 $A/sonnet-repeat.log | cut -c1-120)" >> $A/ablation.log
