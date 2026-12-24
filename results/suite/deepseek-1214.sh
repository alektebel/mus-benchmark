#!/bin/bash
# DeepSeek V4.1 Flash 1214 with reasoning (user, 2026-12-23): v1 on eval645 (2 workers) and v2 (3 workers), in
# parallel = the 5-call QDivZero cap. Same settings as deepseek-v4.1-flash-high (@high, 48000 tokens).
# Usage: deepseek-1214.sh v1|v2. Resumable: rerun it. Stops on any API failure or a 402.
cd /home/diego/orca/workspaces/mus-benchmark/megamouth || exit 1
export PYTHONPATH=src MUSBENCH_QDIV_ALLOW=subscription:deepseek/deepseek-v4.1-flash-1214 QDIV_MAX_TOKENS=48000
eval "$(grep -E '^export QDIV_key=' ~/.bashrc)"
PY=~/Desarrollo/mus-benchmark/.venv/bin/python; S=results/suite; D=results/ordago-1.3/eval645.jsonl
M=subscription:deepseek/deepseek-v4.1-flash-1214@high; N=deepseek-v4.1-flash-1214-high
log() { echo "$(date '+%F %T') $*" >> $S/deepseek-1214.log; }
case "$1" in
v1) log "start v1, 2 workers"; L=$S/v1-13-$N.log
    $PY -u -m musbench.probes.run_suite --suite dataset --dataset $D --models $M \
        --max-calls 1000 --workers 2 --out $S/v1-13-$N.jsonl >> $L 2>&1 ;;
v2) log "start v2, 3 workers"; L=$S/arms11-$N.log
    $PY -u -m musbench.probes.arms_race run --models $M --out $S/arms11-$N.jsonl \
        --workers 3 --max-calls 1300 >> $L 2>&1 ;;
*) echo "v1|v2"; exit 2 ;;
esac
log "$1 ended: $(tail -1 $L | cut -c1-200)"
