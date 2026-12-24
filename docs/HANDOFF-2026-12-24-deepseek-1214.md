# Handoff: DeepSeek V4.1 Flash 1214, 2026-12-24 02:35

Worktree `~/orca/workspaces/mus-benchmark/megamouth`, branch `megamouth`, results committed after 16e49e9.
**The runs are complete and scored. Nothing needs resuming after the reboot; no model calls are left to make.**
Results are in the README and figures on this branch; see below for what is not public yet.

## Result

1214 plays the same as the previous DeepSeek V4.1 Flash with reasoning, within the error margins.

| | 1214 | Previous (`deepseek-v4.1-flash@high`) |
|---|---|---|
| v2 score (0 = cards-only rule, 1 = planner) | +0.07 [-0.30, +0.35] | -0.02 [-0.49, +0.31] |
| v2 points lost per órdago | 1.11 [0.85, 1.39] | 1.25 [0.93, 1.60] |
| v2 lookahead | 0.77 of 222 | 0.79 of 218 |
| v2 best action chosen | 774/900 | 762/900 |
| v2 mean output tokens per decision | 7,302 | 12,896 |
| v1 skill (eval645) | -0.09 [-0.34, +0.12] | -0.07 [-0.31, +0.12] |
| v1 reading | -0.01 [-0.14, +0.10] | +0.00 [-0.15, +0.12] |
| v1 adaptation | +0.41 [+0.30, +0.50] | +0.43 [+0.33, +0.51] |
| v1 lookahead | +0.54 [+0.38, +0.68] | +0.54 [+0.39, +0.69] |

The clear difference is length: about 43% fewer output tokens per v2 decision.

## Run

- Route `subscription:deepseek/deepseek-v4.1-flash-1214@high`, `QDIV_MAX_TOKENS=48000`, same settings as the previous version.
- v1: 645/645. v2: 900/900 (30 episodes), 0 invalid.
- v2 stopped at 873 on 2026-12-23 07:45 with HTTP 401 "invalid api key". The same key worked on 2026-12-24 and the last 27 decisions were run then. Cause not confirmed.

Files in `results/suite/` (`results/` is gitignored, so committing needs `git add -f`):

- `deepseek-1214.sh`, `deepseek-1214.log`
- `v1-13-deepseek-v4.1-flash-1214-high.{jsonl,log,score.txt}`
- `arms11-deepseek-v4.1-flash-1214-high.{jsonl,log,score.txt}`

In the v1 score file both DeepSeek names are cut to the same text: 1214 is the first of the two, the previous version the second.

## Added to the README and figures (2026-12-24, morning)

- 1214 has its own row; the previous DeepSeek row stays. Diego has not yet confirmed that choice.
- Same list price as before, 0.30/1.20 at peak (DeepSeek's 1214 release note): 0.92 US cents per v2 decision against 1.6.
- Every earlier row rescored unchanged (v1, v2 and learning).
- Still to do, with Diego's OK: push, and update the site, the Hugging Face card, the blog and the preprint.

To reproduce the v2 score (about 1 minute; with one worker it takes over 2):

```bash
cd ~/orca/workspaces/mus-benchmark/megamouth && S=results/suite
PYTHONPATH=src ~/Desarrollo/mus-benchmark/.venv/bin/python -m musbench.probes.arms_race score \
  $S/arms11-deepseek-v4.1-flash-high.jsonl $S/arms11-deepseek-v4.1-flash-1214-high.jsonl --workers 8
```

## Already in the worktree, not from this run

Leave as they are: modified `results/ordago-review/cases.json`; untracked `docs/blog-ordago.md`, `tools/deepseek_recheck.py`, `tools/run_suite_recheck.py`.

General rules and older pending items: `docs/HANDOFF-2026-12-20.md`.
