# Órdago: run it, score it, rebuild it

Órdago is a benchmark of all-in bets (*órdagos*) in mus. Each item has an exact answer:
the probability of winning the match if you accept and if you decline. The answer is
computed by simulation against scripted rivals. The model never sees the rivals'
policies, only a history of how they bet.

- **Dataset:** <https://huggingface.co/datasets/kabesaml/ordago> (version `ordago-1.2`)
- **Results:** <https://diegoatencia.dev/mus/benchmark/ordago.html>

There are two parts:

| Part | What it is | Scores |
|---|---|---|
| v1 | 800 static items (`eval800`), one call per item | skill, reading, adaptation, lookahead |
| v2 | arms race: 30 episodes × 30 órdagos against rivals that learn from your answers | score4, lookahead |

Every score is scaled between two reference players, so that 0 and 1 mean something
concrete:

- **v1:** cards-only reader = 0, Bayesian reader = 1. For lookahead, the myopic reader is 0.
- **v2:** cards-only reader = 0, planner = 1.

## 1. Evaluate a model on v1, without this repo

The dataset repo is self-contained. Its runner and scorer need only Python, plus the
`anthropic` package if you call Claude.

```bash
git clone https://huggingface.co/datasets/kabesaml/ordago && cd ordago
python run_eval.py data/eval800.jsonl answers.jsonl --provider anthropic --model claude-sonnet-5-5
python run_eval.py data/eval800.jsonl answers.jsonl --provider openai \
    --base-url https://your-endpoint/v1 --model your-model     # any OpenAI-compatible API
python ordago_score.py data/eval800.jsonl answers.jsonl
```

The run is resumable: run the same command again to continue. It stops on a transport
error instead of guessing an answer. If a reply cannot be used, the model is asked
again, three asks in all. After that, the item counts as the worse option.

## 2. Evaluate with this repo's harness (v1 and v2)

```bash
pip install -e .
export PYTHONPATH=src

# v1: one call per item; seats are anthropic:<model>, claude-cli:<model>,
# codex-cli:<model>, vibe-cli:<model> or an OpenAI-compatible route
python -m musbench.probes.run_suite --suite dataset --dataset data/eval800.jsonl \
    --models anthropic:claude-sonnet-5-5 --out v1-sonnet.jsonl --workers 3 \
    --max-calls 1100 --budget 20
python -m musbench.probes.ordago_score data/eval800.jsonl v1-sonnet.jsonl --references

# v2: the arms race (900 decisions; the episodes are seeded, so every model sees the same deals)
python -m musbench.probes.arms_race run --models anthropic:claude-sonnet-5-5 \
    --out v2-sonnet.jsonl --workers 3 --max-calls 1100 --budget 40
python -m musbench.probes.arms_race score v2-sonnet.jsonl
```

Notes on the runs:

- **Spending caps:** `--max-calls` and `--budget` (USD, API-billed seats only) cap every
  run. Resumed rows count toward the budget.
- **Cost:** v2 prompts carry the episode history, so they are long. A large model costs
  about $0.10 per decision through the API.
- **What gets saved:** every row keeps the prompt, the raw reply, the model's one-line
  reason, and the exact value of both options.
- **Prompt check:** `arms_race prompt EPISODE DECISION` prints a v2 prompt, so you can
  check it.

## 3. Rebuild the dataset

```bash
python -m musbench.probes.ordago_dataset build --out results/ordago-1.2 --workers 14
python -m musbench.probes.ordago_dataset finalize results/ordago-1.2
```

What the two steps do:

- **build** runs 320 seeded generation jobs: respond, update, throw, control and
  lookahead cells. Together they make the `full` split, about 2000 items. On 14 cores
  this takes several hours. A few rival cells can come out empty, for example a cowed
  rival at 0-0; that is expected.
- **finalize** adds the naive reference, then draws `eval` (600 items) and the 200
  adaptation items that complete `eval800`.

How an item gets its answer:

- The deals are sampled to match what the model sees. Each deal is weighted by how
  likely the rivals' shown bets were with those cards.
- The truth plays the lance and **the rest of the hand** in every deal. After a
  declined órdago the remaining lances are scored en paso, and the prompt states this
  rule.
- An item is kept only if a Bayesian reader, given the same information as the model,
  reaches the optimal answer with margin.

`ordago_dataset private` builds a held-out split from a secret salt
(`MUSBENCH_SUITE_SALT`). That split is never published; it exists to detect training
on the public items.

## 4. What changed in 1.2

Up to 1.1, the value of declining treated the hand as over, while the prompt and the
engine played the rest of the hand out. Near 40 piedras, the rest of the hand often
decides the match, so 1.1 marked some good answers as wrong. 1.2 fixes this:

- it states the rule in the prompt;
- the truth plays out the rest of the hand;
- a myopic reference is added, which treats the hand as over at the decline;
- a fourth score, **lookahead**, counts the items where the rest of the hand changes
  the answer.

`ordago_regrade.py` regrades 1.1 items under the new reading.
