#!/bin/bash
# DeepSeek V4.1 Flash with reasoning, v1 only (v2 complete). Resumes from its rows after the 2026-12-19 19:18 reboot. 3 workers.
cd /home/diego/orca/workspaces/mus-benchmark/megamouth || exit 1
export PYTHONPATH=src MUSBENCH_QDIV_ALLOW=subscription:deepseek/deepseek-v4.1-flash QDIV_MAX_TOKENS=48000
eval "$(grep -E '^export QDIV_key=' ~/.bashrc)"
PY=~/Desarrollo/mus-benchmark/.venv/bin/python; S=results/suite; D=results/ordago-1.2
M=subscription:deepseek/deepseek-v4.1-flash@high; N=deepseek-v4.1-flash-high
echo "$(date +%T) resume v1 $N with 3 workers" >> $S/qdiv-parallel.log
$PY -u -m musbench.probes.run_suite --suite dataset --dataset $D/eval800.jsonl --models $M \
    --max-calls 1300 --workers 3 --out $S/v1-12-$N.jsonl >> $S/v1-12-$N.log 2>&1
echo "$(date +%T) v1 $N: $(tail -1 $S/v1-12-$N.log | cut -c1-150)" >> $S/qdiv-parallel.log
