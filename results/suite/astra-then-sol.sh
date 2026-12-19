#!/bin/bash
# After the 2026-12-19 reboot: Astra v2 (resumes at its rows), then GPT-6 Sol v1. Codex, not QDivZero. Stops on any API failure.
cd /home/diego/orca/workspaces/mus-benchmark/megamouth || exit 1
export PATH="$HOME/.local/share/codex-npm/node_modules/.bin:$PATH" PYTHONPATH=src
PY=~/Desarrollo/mus-benchmark/.venv/bin/python; S=results/suite
echo "$(date +%T) v2 resume after reboot" >> $S/gpt63.log
$PY -u -m musbench.probes.arms_race run --models codex-cli:gpt-6.3-astra@medium --out $S/arms11-gpt-6.3-astra.jsonl \
    --workers 3 --max-calls 1100 >> $S/arms11-gpt-6.3-astra.log 2>&1
echo "$(date +%T) v2: $(tail -1 $S/arms11-gpt-6.3-astra.log | cut -c1-120)" >> $S/gpt63.log
[ "$(wc -l < $S/arms11-gpt-6.3-astra.jsonl)" -ge 850 ] || exit 0
$PY -u -m musbench.probes.run_suite --suite dataset --dataset results/ordago-1.2/eval800.jsonl --models codex-cli:gpt-6-sol \
    --max-calls 500 --workers 3 --out $S/v1-12-codex.jsonl >> $S/v1-12-codex.log 2>&1
