#!/bin/bash
# Resume Qwen 4 and Qwen 3.6 v1 after the 2026-12-16 04:10 DNS outage: 2 workers each (4 QDivZero calls), after the 22:42 kill (OOM, 2026-12-19);
# DeepSeek is done.
cd /home/diego/orca/workspaces/mus-benchmark/megamouth || exit 1
export PYTHONPATH=src
eval "$(grep -E '^export QDIV_key=' ~/.bashrc)"
PY=~/Desarrollo/mus-benchmark/.venv/bin/python; S=results/suite; D=results/ordago-1.2
log() { echo "$(date +%T) $*" >> $S/qdiv-parallel.log; }
run() { log "resume v1 $2 with 2 workers"
  $PY -u -m musbench.probes.run_suite --suite dataset --dataset $D/eval800.jsonl --models "$1" \
      --max-calls 1300 --workers 2 --out $S/v1-12-$2.jsonl >> $S/v1-12-$2.log 2>&1
  log "v1 $2: $(tail -1 $S/v1-12-$2.log | cut -c1-150)"; }
run unlimited:qwen/qwen4-35b qwen4-35b &
run unlimited:qwen/qwen3.6-35b qwen3.6-35b &
wait
