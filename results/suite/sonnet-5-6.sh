#!/bin/bash
# Claude Sonnet 5.6 (user, 2026-12-21): v1 on eval645 (ordago-1.3), then v2 (arms-1.1). Claude subscription (CLI),
# default effort, same seat as Sonnet 5.5. Resumable: rerun it. Stops on any API failure or usage limit.
cd /home/diego/orca/workspaces/mus-benchmark/megamouth || exit 1
export PYTHONPATH=src PATH="$HOME/.local/bin:$PATH"
unset ANTHROPIC_API_KEY ANTHROPIC_key
PY=~/Desarrollo/mus-benchmark/.venv/bin/python; S=results/suite; D=results/ordago-1.3/eval645.jsonl
M=claude-cli:claude-sonnet-5-6
log() { echo "$(date '+%F %T') $*" >> $S/sonnet-5-6.log; }
log "start, $(claude --version)"
$PY -u -m musbench.probes.run_suite --suite dataset --dataset $D --models $M \
    --max-calls 750 --workers 3 --out $S/v1-13-sonnet-5-6.jsonl >> $S/v1-13-sonnet-5-6.log 2>&1
log "v1: $(tail -1 $S/v1-13-sonnet-5-6.log | cut -c1-200)"
[ "$(wc -l < $S/v1-13-sonnet-5-6.jsonl)" -ge 645 ] || { log "v1 incomplete, stopping before v2"; exit 1; }
$PY -m musbench.probes.ordago_score $D $S/v1-12-sonnet.jsonl $S/v1-13-sonnet-5-6.jsonl --references > $S/v1-13-sonnet-5-6.score.txt 2>&1
$PY -u -m musbench.probes.arms_race run --models $M --out $S/arms11-sonnet-5-6.jsonl \
    --workers 3 --max-calls 1100 >> $S/arms11-sonnet-5-6.log 2>&1
log "v2: $(tail -1 $S/arms11-sonnet-5-6.log | cut -c1-200)"
[ "$(wc -l < $S/arms11-sonnet-5-6.jsonl)" -ge 900 ] || { log "v2 incomplete"; exit 1; }
$PY -m musbench.probes.arms_race score $S/arms11-sonnet.jsonl $S/arms11-sonnet-5-6.jsonl > $S/arms11-sonnet-5-6.score.txt 2>&1
log "all done"
