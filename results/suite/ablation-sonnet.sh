#!/bin/bash
# History ablation (user OK 2026-12-19): Sonnet by subscription (CLI), 229 mislead + 120 control items,
# records removed (none) then records of another style (swap). Resumable; stops on any API failure.
cd /home/diego/orca/workspaces/mus-benchmark/megamouth || exit 1
export PYTHONPATH=src
PY=~/Desarrollo/mus-benchmark/.venv/bin/python; A=results/ordago-ablation
for c in none swap; do
  $PY -u -m musbench.probes.run_suite --suite dataset --dataset $A/$c.jsonl --models claude-cli:claude-sonnet-5-5 \
      --max-calls 400 --workers 2 --out $A/sonnet-$c.jsonl >> $A/sonnet-$c.log 2>&1
  echo "$(date +%T) $c: $(tail -1 $A/sonnet-$c.log | cut -c1-120)" >> $A/ablation.log
done
