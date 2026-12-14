<div align="center">

# Órdago

**Does a language model read the rival, or only its own cards?**<br>
A benchmark of órdago decisions in mus, the Spanish card game, for evaluating Bayesian updating in language models. Every answer is exact.

[![Dataset on Hugging Face](https://img.shields.io/badge/%F0%9F%A4%97%20dataset-mus--benchmark--dataset-ffcc4d)](https://huggingface.co/datasets/kabesaml/mus-benchmark-dataset)
[![Version](https://img.shields.io/badge/dataset-ordago--1.2-257de0)](#reproducibility)
[![Items](https://img.shields.io/badge/items-2024%20%C2%B7%20eval%20800-257de0)](#the-data)
[![License](https://img.shields.io/badge/data-CC%20BY%204.0-lightgrey)](https://creativecommons.org/licenses/by/4.0/)
[![Results](https://img.shields.io/badge/results-provisional-f2a600)](https://diegoatencia.dev/mus/benchmark/ordago.html)

[Results](https://diegoatencia.dev/mus/benchmark/ordago.html) ·
[Dataset](https://huggingface.co/datasets/kabesaml/mus-benchmark-dataset) ·
[Quick start](#quick-start-five-minutes-no-repo-needed) ·
[Verify your copy](#verify-your-copy) ·
[Rebuild it](#rebuild-the-dataset-from-scratch) ·
[Full games (Elo)](#full-games-the-elo-leaderboard)

</div>

---

An **órdago** is an all-in bet: if it is accepted, that one lance decides the match. It is
the most expensive decision in mus, and it has a property that makes it a good test for a
model: **an exact answer**. If you know how the rivals bet, you can compute the probability
of winning the match whether you accept or decline. Nobody grades the answers: no human
judges and no model judges.

Each item gives the model three things:

- its hand;
- the score;
- **twelve hands of history from these same rivals**: when they bet órdago, and with what
  cards.

The rivals are bots with a fixed style: the bluffer, the one who only bets strong, the one
who loses his nerve halfway through. The model is not told which style it faces; it has to
work it out from the history.

**Scope.** Órdago is a benchmark of **órdago decisions**, built to evaluate **Bayesian updating in language models**. Every item is a single two-option decision: accept or decline an órdago, or throw one or pass. What makes it hard is not the set of moves but the evidence. The model has to update its belief about the rivals' hands and style from a betting history, from what the cards it sees rule out, from a partner's habits, and from a rival who changes style. Then it has to act on that belief at the current score. A Bayesian reader with the same information is the score's 1. Full games of mus, with envites, mus and discards, are a separate benchmark: the Elo leaderboard.

<p align="center"><img src="docs/ordago/example-case.svg" alt="Example case: at 36-36 with sota, 7, 6, 2 the right answer is to accept, 33% against 16%" width="860"></p>

## What it measures

| Score | Question | 0 means | 1 means |
|---|---|---|---|
| **skill** | How much match-win probability does the model keep? | a reader of only its own cards | a Bayesian reader of the history |
| **reading** | Does it use the rivals' history? | cards only | Bayesian |
| **adaptation** | Does it follow a rival that changes style, and adjust to the score? | cards only | Bayesian |
| **lookahead** | Does it count the rest of the hand after a decline? | treats the hand as over | Bayesian |
| **score4** (v2) | Can it exploit a rival that *learns* from its answers? | cards only | a planner that manipulates the rival |

There are two parts:

- **v1** is static: 800 items, one call each.
- **v2**, *the arms race*, is a seeded environment: 30 episodes of 30 órdagos against rivals
  that adjust their bluffing to the model's answers.

## How every answer is computed

<p align="center"><img src="docs/ordago/pipeline.svg" alt="What the model sees, sample hidden deals weighted by the bets, play every deal out, exact answer" width="860"></p>

## First results (provisional)

<p align="center"><img src="docs/ordago/v2-results.svg" alt="v2 results: Sonnet +0.23, Haiku +0.21, Fable -0.20, Opus -0.78; lookahead accuracy Fable 0.91, Opus 0.83, Sonnet 0.65, Haiku 0.30" width="860"></p>

| Model | v2 score4 [95% CI] | v2 lookahead | v1 skill | v1 reading | v1 adaptation | v1 lookahead |
|---|---|---|---|---|---|---|
| Claude Sonnet 5.5 | +0.23 [−0.10, +0.48] | 0.65 | −0.32 | −0.17 | +0.34 | +0.55 |
| Claude Haiku 5.5 | +0.21 [−0.44, +0.59] | 0.30 | −0.60 | −0.41 | +0.14 | +0.40 |
| Claude Fable 5.2 | −0.20 [−0.60, +0.07] | 0.91 | *running* | | | |
| Claude Opus 5.5 | −0.78 [−1.63, −0.28] | 0.83 | *running* | | | |
| *cards-only reader* | 0 | 0.95 | 0 | +0.12 | +0.49 | +0.80 |

What these first runs show:

- **Lookahead separates the models by size.**
- **Against a rival that learns, the order inverts.** The strongest calculators accept too
  often, and the rival learns to stop bluffing them.
- **On v1, no model reaches the cards-only reader yet**, and every score has headroom up to 1.
- GPT-6, Mistral, Qwen, DeepSeek and Kimi are running. The live table is
  [on the site](https://diegoatencia.dev/mus/benchmark/ordago.html).

---

## Quick start: five minutes, no repo needed

The dataset repo is self-contained. Its runner and scorer need only Python, plus the
`anthropic` package if you call Claude.

```bash
git clone https://huggingface.co/datasets/kabesaml/mus-benchmark-dataset && cd mus-benchmark-dataset
sha256sum -c SHA256SUMS                       # check the files first (see below)

# Claude
python run_eval.py data/eval800.jsonl answers.jsonl --provider anthropic --model claude-sonnet-5-5
# any OpenAI-compatible API (key read from $OPENAI_API_KEY, or --api-key-env NAME)
python run_eval.py data/eval800.jsonl answers.jsonl --provider openai \
    --base-url https://your-endpoint/v1 --model your-model

python ordago_score.py data/eval800.jsonl answers.jsonl
```

How a run behaves:

- **Resumable:** run the same command again to continue.
- **No guessed answers:** it stops on a transport error rather than guessing.
- **Unusable replies:** the model is told why and asked again, three asks in all. After
  that, the item counts as the worse option.
- **Small first run:** `--max-calls 20` gives you a cheap first look.

Or load it with `datasets`:

```python
from datasets import load_dataset
ds = load_dataset("kabesaml/mus-benchmark-dataset", split="eval800")
print(ds[0]["prompt"]); print(ds[0]["optimal"], ds[0]["ev"])
```

## Verify your copy

Every published file has a SHA-256 hash. If your hashes match these, you are scoring
against exactly the items behind the published results.

| File | SHA-256 |
|---|---|
| `data/eval800.jsonl` | `e279be46ae91a0113b0d7db1343e68c33a189ed75fcde95def21ee695fc3d433` |
| `data/eval600.jsonl` | `06c8a35cc682f8475f25886070efdfc619f59d88fad46760d960eeb4300b24f3` |
| `data/full.jsonl` | `50c6b9f362415b58c6978b735744f6e8371fd6c6101f80594f57c31e5d1c3ef1` |
| `run_eval.py` | `80e32fec4902087141c500fb3e97c36cd664d33224ec97c3aad890e5a24d4c58` |
| `ordago_score.py` | `654bfdf5c62d47807557dc95aad5f5bd55393da3d7f8c7aa5ceb56477a6570f2` |

```bash
sha256sum -c SHA256SUMS        # in the dataset repo; every line should say OK
```

## Reproducibility

| What | Value |
|---|---|
| Dataset version | `ordago-1.2` (each item carries `"version": "ordago-1.2"`) |
| Generated by | this repo at commit [`bd2e8c4`](https://github.com/alektebel/mus-benchmark/commit/bd2e8c4) |
| v2 environment | `arms-1.1`, seeded episodes: every model sees the same deals |
| Generation | 320 seeded jobs; a byte-identical rebuild has not been checked yet, so compare hashes |
| Held-out split | built from a secret salt (`MUSBENCH_SUITE_SALT`), never published, used to detect training on the public items |

## Run v1 and v2 with this repo's harness

```bash
git clone https://github.com/alektebel/mus-benchmark && cd mus-benchmark
pip install -e . && export PYTHONPATH=src
git clone https://huggingface.co/datasets/kabesaml/mus-benchmark-dataset data-hf

# v1. Seats: anthropic:<model>, claude-cli:<model>, codex-cli:<model>,
# vibe-cli:<model>, or an OpenAI-compatible route
python -m musbench.probes.run_suite --suite dataset --dataset data-hf/data/eval800.jsonl \
    --models anthropic:claude-sonnet-5-5 --out v1-sonnet.jsonl \
    --workers 3 --max-calls 1100 --budget 20
python -m musbench.probes.ordago_score data-hf/data/eval800.jsonl v1-sonnet.jsonl --references

# v2: the arms race (900 decisions)
python -m musbench.probes.arms_race run --models anthropic:claude-sonnet-5-5 \
    --out v2-sonnet.jsonl --workers 3 --max-calls 1100 --budget 40
python -m musbench.probes.arms_race score v2-sonnet.jsonl
python -m musbench.probes.arms_race prompt L1-Grande-36-36-0 0    # see exactly what the model sees
```

Before you run:

- **Caps:** `--max-calls` caps every run. `--budget` caps API-billed seats in USD, and
  resumed rows count toward it.
- **Cost:** v2 prompts carry the episode history, so they are long. A large model costs
  about **$0.10 per decision** through the API, so plan around $90 per model for v2.
  v1 is much cheaper.
- **What every row keeps:** the prompt, the raw reply, the model's one-line reason, and
  the exact value of both options. Any answer can be audited afterwards.

## Rebuild the dataset from scratch

```bash
python -m musbench.probes.ordago_dataset build --out results/ordago-1.2 --workers 14
python -m musbench.probes.ordago_dataset finalize results/ordago-1.2
sha256sum results/ordago-1.2/eval800.jsonl
```

**build** runs 320 jobs: respond, update, throw, control and lookahead cells, over five
score configurations. Together they make the `full` split.

- On 14 cores it takes several hours.
- A few rival cells come out empty, for example a cowed rival at 0-0. The generator finds
  no item there with enough margin; 1.1 had the same gaps.

**finalize** completes the eval splits in three steps:

1. it adds the naive reference;
2. it draws `eval600`, with answers balanced and enriched for items where the cards or a
   naive count mislead;
3. it adds 200 adaptation items to make `eval800`.

### How an item is made

1. **The item:** a rival style, a partner style, a score and a lance. A seeded deal gives
   the model its hand and the rivals twelve hands of history.
2. **Sampling:** thousands of hidden deals consistent with what the model sees, each
   weighted by how likely the rivals' shown bets were with those cards.
3. **Playing out:** in every deal, the lance is played and then **the rest of the hand**.
   After a declined órdago, the remaining lances are scored en paso, and the prompt
   states this rule.
4. **The truth:** the probability of winning the match under each action.
5. **The filter:** the item is kept only if a Bayesian reader, given the same information
   as the model, reaches the optimal answer with margin. So every item can be solved from
   its prompt.
6. **References:** cards-only, naive, static, myopic and literal readers are graded on the
   same deals. They give each score its 0 and help explain why an item is hard.

## The data

| Split | Items | Use |
|---|---|---|
| `eval600` | 600 | main evaluation |
| `eval800` | 800 | `eval600` plus 200 adaptation items; the published scores use this split |
| `full` | 2024 | everything generated; the eval splits are drawn from it |

Every item has these fields:

- `prompt`: exactly what the model sees;
- `options`;
- `optimal`;
- `ev`: the match-win probability of each option;
- `margin`;
- `references`: what each reference player would answer;
- `block`, `type`, `styles`, `score`, `lance`;
- `rest_matters`: whether the rest of the hand flips the answer;
- `version`, `seed`.

## What changed in 1.2

Up to 1.1, the value of declining treated the hand as over, while the prompt and the
engine played the rest of the hand out. Near 40 piedras the rest of the hand often decides
the match, so 1.1 marked some good answers as wrong.

We found the error by looking at where strong models disagreed with the truth. On the 38
items the two readings split, Sonnet and GPT-6 sided with the rest-of-hand answer (23 and
25 of 38), and Haiku with the old truth (28 of 38).

1.2 makes four changes:

- it states the rule in the prompt;
- the truth plays out the rest of the hand;
- it adds a myopic reference;
- it turns the case into a score of its own: **lookahead**.

`ordago_regrade.py` regrades 1.1 items under the new reading.

## Code map

| File | What it does |
|---|---|
| `src/musbench/probes/ordago_dataset.py` | generator: items, truth, references, splits |
| `src/musbench/probes/ordago_score.py` | the four v1 scores with bootstrap CIs |
| `src/musbench/probes/arms_race.py` | v2: learning rivals, planner, score4 |
| `src/musbench/probes/suite.py` | shared grading: deal sampling, Bayesian posterior |
| `src/musbench/probes/run_suite.py` | v1 harness: seats, retries, budget |


## Full games: the Elo leaderboard

This repository also holds the engine and harness that let models play **complete games of
mus**: mus, discards, envites in the four lances, with mirrored deals and Elo ratings. That
benchmark, its leaderboard, ratings and match replays now live on the
[**`elo`** branch](https://github.com/alektebel/mus-benchmark/tree/elo). The live table is
[on the site](https://diegoatencia.dev/mus/benchmark/). Órdago uses the same rules engine
(`src/musbench`), so the code stays here too.

## Cite

```bibtex
@misc{ordago2026,
  title  = {Órdago: reading opponents in mus, exactly graded},
  author = {Rodriguez, Diego},
  year   = {2026},
  url    = {https://huggingface.co/datasets/kabesaml/mus-benchmark-dataset}
}
```
