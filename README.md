<div align="center">

<img src="docs/ordago/banner.png" alt="Mus benchmark: Bayesian inference and adaptability for LLMs. A solomillo: three reyes and an as." width="880">

# Órdago

**Does a language model read the rival, or only its own cards?**<br>
A benchmark of órdago decisions in mus, the Spanish card game, for evaluating Bayesian updating in language models. Every answer is computed, not judged.

[![Dataset on Hugging Face](https://img.shields.io/badge/%F0%9F%A4%97%20dataset-mus--benchmark--dataset-ffcc4d)](https://huggingface.co/datasets/kabesaml/mus-benchmark-dataset)
[![Version](https://img.shields.io/badge/dataset-ordago--1.3-257de0)](#reproducibility)
[![Items](https://img.shields.io/badge/items-2024%20%C2%B7%20eval%20645-257de0)](#the-data)
[![License](https://img.shields.io/badge/data-CC%20BY%204.0-lightgrey)](https://creativecommons.org/licenses/by/4.0/)
[![Results](https://img.shields.io/badge/results-14%20models-f2a600)](https://diegoatencia.dev/mus/benchmark/ordago.html)

[Results](https://diegoatencia.dev/mus/benchmark/ordago.html) ·
[Dataset](https://huggingface.co/datasets/kabesaml/mus-benchmark-dataset) ·
[What is inside](#what-is-inside-800-situations-and-900-decisions) ·
[Quick start](#quick-start-five-minutes-no-repo-needed) ·
[Verify your copy](#verify-your-copy) ·
[Rebuild it](#rebuild-the-dataset-from-scratch) ·
[Full games (Elo)](#full-games-the-elo-leaderboard)

</div>

## Results at a glance

Four rankings, best model first; rows in *italics* are reference players. Overall, no model
clearly beats a rule that looks only at its own cards: in v1 (Órdago 1.3) it gets 70% right, as many as the
best model (GPT-6.3 Astra, 71%), and no model has positive skill against it; and in v2 it gives away 0.6 points of match-win probability per
órdago against 1.0 for the best model (Astra). In v2 GPT-6.3 Astra (+0.12), DeepSeek V4.1 Flash 1214 (+0.07) and
Claude Sonnet 5.6 (+0.06) are the only models above it since the scoring was revised, but all three intervals include 0.
Under the scoring used before that revision, Sonnet 5.6 does beat it (+0.32, interval +0.03 to +0.51).

> **Read the v1 ranking with care (2026-12-31).** The v1 scores charge each answer with the bots' real rules, which nobody can learn
> from twelve past hands. Graded with what those hands support, the cards-only rule loses 1.0 points per item and the models 3.8 to 5.2:
> all thirteen are clearly worse than the rule, and their order changes (Qwen 3.8 first, Haiku level with Astra). Code: `tools/ordago_posterior.py`.

> **New on 2026-12-24:** DeepSeek V4.1 Flash 1214 with reasoning (v1 and v2). It plays level with the previous DeepSeek V4.1 Flash:
> skill −0.09 against −0.07 in v1, +0.07 against −0.02 in v2, with intervals that overlap almost entirely. It writes 43% fewer
> output tokens per v2 decision (about 7,300 against 12,900), so at the same list price a decision costs 0.9¢ instead of 1.6¢.

> **New on 2026-12-22:** Claude Sonnet 5.6 (v1 and v2), GPT-6.3 Astra v2 and GPT-6 Sol v1. Sonnet 5.6 is level with
> Sonnet 5.5: skill −0.26 against −0.21 in v1, +0.06 against −0.08 in v2, with intervals that overlap almost entirely.

> **Órdago 1.3 (2026-12-20): v1 is scored on 645 situations.** We dropped the 155 of the 800 whose right
> answer changes when the rest of the hand is played with bets or is worth more or fewer piedras
> (Monte Carlo defense of every item). No model was run again. Details in [What changed in 1.3](#what-changed-in-13).

> **Scoring revised on 2026-12-19, after an external review.** v2 values now weight the
> rival's hands given your own four cards (they used the 40-card odds); the main v2 numbers
> now score every decision with the value of the answer given (lookahead mistakes were
> credited before); grades carry Monte Carlo standard errors; and the Bayesian reference no
> longer reads a property of the hidden rule. The stored answers were rescored, no model was
> run again. The main change: in v2 none of the models complete that day stayed above the cards-only rule
> (Sonnet 5.5, Haiku and Qwen 3.6 were). Details in [What changed in the scoring](#what-changed-in-the-scoring-2026-12-19).

### 1 · Lookahead: does it think past the órdago?

v2, every model. Right answers on the ~200 decisions per model where treating the hand as over after a decline gives the wrong answer: near 40, the Chica, Pares and Juego still to play decide the match.

| # | Model | Right | |
|---:|---|---:|---|
| | *cards-only rule* | *95%* | █████████▌ |
| 1 | <img src="docs/ordago/icons/claude.svg" width="14" height="14" alt=""> Claude Fable 5.2 | **92%** | █████████ |
| 2 | <img src="docs/ordago/icons/claude.svg" width="14" height="14" alt=""> Claude Opus 5.5 | **84%** | ████████▌ |
| 3 | <img src="docs/ordago/icons/openai.svg" width="14" height="14" alt=""> GPT-6 Sol | **81%** | ████████ |
| 4 | <img src="docs/ordago/icons/deepseek.svg" width="14" height="14" alt=""> DeepSeek V4.1 Flash (reasoning) | **79%** | ████████ |
| 5 | <img src="docs/ordago/icons/openai.svg" width="14" height="14" alt=""> GPT-6.3 Astra | **78%** | ████████ |
| 6 | <img src="docs/ordago/icons/deepseek.svg" width="14" height="14" alt=""> DeepSeek V4.1 Flash 1214 (reasoning) | **77%** | ███████▌ |
| 7 | <img src="docs/ordago/icons/claude.svg" width="14" height="14" alt=""> Claude Sonnet 5.5 | **65%** | ██████▌ |
| 8 | <img src="docs/ordago/icons/claude.svg" width="14" height="14" alt=""> Claude Sonnet 5.6 | **59%** | ██████ |
| 9 | <img src="docs/ordago/icons/qwen.svg" width="14" height="14" alt=""> Qwen 3.6 35B | **50%** | █████ |
| 10 | <img src="docs/ordago/icons/qwen.svg" width="14" height="14" alt=""> Qwen 3.8 27B | **49%** | █████ |
| 11 | <img src="docs/ordago/icons/qwen.svg" width="14" height="14" alt=""> Qwen 4 35B | **49%** | █████ |
| 12 | <img src="docs/ordago/icons/mistralai.svg" width="14" height="14" alt=""> Mistral Large 4 | **44%** | ████▌ |
| 13 | <img src="docs/ordago/icons/claude.svg" width="14" height="14" alt=""> Claude Haiku 5.5 | **32%** | ███ |
| 14 | <img src="docs/ordago/icons/deepseek.svg" width="14" height="14" alt=""> DeepSeek V4.1 Flash (no reasoning) | **9%** | █ |
| | *treating the hand as over* | *0%* |  |

### 2 · Exploiting a rival that learns

v2, every model. 30 órdagos in a row from a rival that adjusts its bluffs to your answers. Score: 0 = the cards-only rule, 1 = a planner that knows how the rival learns. Points lost: match-win probability given away per órdago, lower is better. Cost: US cents per decision at each vendor's list price for the tokens the model used (see the note below the table).

| # | Model | Score | 95% interval | Points lost per órdago | Cost per decision |
|---:|---|---:|---|---:|---:|
| | *planner that knows how the rival learns* | *+1.00* | |  | |
| | *knows the rival, no planning* | *+0.50* | |  | |
| 1 | <img src="docs/ordago/icons/openai.svg" width="14" height="14" alt=""> GPT-6.3 Astra | **+0.12** | -0.21 to +0.35 | 1.0 | 11.7¢ |
| 2 | <img src="docs/ordago/icons/deepseek.svg" width="14" height="14" alt=""> DeepSeek V4.1 Flash 1214 (reasoning) | **+0.07** | -0.30 to +0.35 | 1.1 | 0.92¢ |
| 3 | <img src="docs/ordago/icons/claude.svg" width="14" height="14" alt=""> Claude Sonnet 5.6 | **+0.06** | -0.38 to +0.35 | 2.1 | 1.2¢ |
| | *cards-only rule* | *+0.00* | | *0.6* | |
| 4 | <img src="docs/ordago/icons/deepseek.svg" width="14" height="14" alt=""> DeepSeek V4.1 Flash (reasoning) | **-0.02** | -0.49 to +0.31 | 1.2 | 1.6¢ |
| 5 | <img src="docs/ordago/icons/claude.svg" width="14" height="14" alt=""> Claude Sonnet 5.5 | **-0.08** | -0.52 to +0.26 | 2.0 | 1.4¢ |
| 6 | <img src="docs/ordago/icons/claude.svg" width="14" height="14" alt=""> Claude Fable 5.2 | **-0.28** | -0.73 to +0.00 | 1.5 | 9.9¢ |
| 7 | <img src="docs/ordago/icons/qwen.svg" width="14" height="14" alt=""> Qwen 3.6 35B | **-0.39** | -1.31 to +0.05 | 2.9 | 0.35–1.5¢ |
| 8 | <img src="docs/ordago/icons/claude.svg" width="14" height="14" alt=""> Claude Haiku 5.5 | **-0.44** | -1.20 to +0.02 | 3.6 | 0.08¢ |
| 9 | <img src="docs/ordago/icons/openai.svg" width="14" height="14" alt=""> GPT-6 Sol | **-0.46** | -1.00 to -0.08 | 2.2 | 4.4¢ |
| 10 | <img src="docs/ordago/icons/mistralai.svg" width="14" height="14" alt=""> Mistral Large 4 | **-0.56** | -1.42 to -0.09 | 3.6 | 2.0¢ |
| 11 | <img src="docs/ordago/icons/qwen.svg" width="14" height="14" alt=""> Qwen 4 35B | **-0.61** | -1.47 to -0.14 | 3.0 | 0.31¢ |
| 12 | <img src="docs/ordago/icons/qwen.svg" width="14" height="14" alt=""> Qwen 3.8 27B | **-0.63** | -1.58 to -0.10 | 2.9 | 2.3¢ |
| 13 | <img src="docs/ordago/icons/claude.svg" width="14" height="14" alt=""> Claude Opus 5.5 | **-0.94** | -1.87 to -0.40 | 2.9 | 2.5¢ |
| 14 | <img src="docs/ordago/icons/deepseek.svg" width="14" height="14" alt=""> DeepSeek V4.1 Flash (no reasoning) | **-4.80** | -7.81 to -3.31 | 14.9 | 0.05¢ |

Cost per decision = mean input and output tokens per v2 decision × the vendor's list price, without cache or batch discounts, so every model is priced the same way whatever route it ran on. Prices in USD per million tokens (input/output): Fable 8/40, Opus 4/20, Sonnet 5.6 and 5.5 2/10, Haiku 0.10/0.50 (Anthropic); GPT-6 Sol 2/10 and GPT-6.3 Astra 8/40 (OpenAI; Astra's as reported by third-party price lists); Mistral Large 4 0.70/2.10 (Mistral); DeepSeek V4.1 Flash and its 1214 update 0.30/1.20 at peak hours, half off-peak (DeepSeek); Qwen 3.8 27B 0.425/2.55 and Qwen 4 35B 0.06/0.36 (Alibaba Cloud on OpenRouter); Qwen 3.6 35B has no Alibaba price, so its range spans the OpenRouter providers. Mistral and the two GPT ran through agent CLIs whose own context adds 12,000–20,000 input tokens per decision, and the Codex route may not count their reasoning. Prices as of 2026-12-22 (DeepSeek 1214: 2026-12-24).

### 3 · Reading the rival

v1 on Órdago 1.3, 13 models so far. The 193 situations where your own cards alone give the wrong answer, so only the rivals' history gets them right. Score: the mean of the accuracy where the right answer is to decline or pass (156 situations) and where it is to accept or throw (37), so a player that never accepts gets 50%. (Plain accuracy, published until 2026-12-19, gave that player 81%.)

| # | Model | Score | Decline/pass right | Accept/throw right | |
|---:|---|---:|---:|---:|---|
| 1 | <img src="docs/ordago/icons/openai.svg" width="14" height="14" alt=""> GPT-6.3 Astra | **78%** | 90% | 65% | ████████ |
| 2 | <img src="docs/ordago/icons/deepseek.svg" width="14" height="14" alt=""> DeepSeek V4.1 Flash 1214 (reasoning) | **66%** | 78% | 54% | ██████▌ |
| 3 | <img src="docs/ordago/icons/claude.svg" width="14" height="14" alt=""> Claude Fable 5.2 | **66%** | 83% | 49% | ██████▌ |
| 4 | <img src="docs/ordago/icons/deepseek.svg" width="14" height="14" alt=""> DeepSeek V4.1 Flash (reasoning) | **61%** | 74% | 49% | ██████ |
| 5 | <img src="docs/ordago/icons/openai.svg" width="14" height="14" alt=""> GPT-6 Sol | **61%** | 68% | 54% | ██████ |
| 6 | <img src="docs/ordago/icons/claude.svg" width="14" height="14" alt=""> Claude Opus 5.5 | **59%** | 76% | 43% | ██████ |
| 7 | <img src="docs/ordago/icons/claude.svg" width="14" height="14" alt=""> Claude Sonnet 5.6 | **54%** | 90% | 19% | █████▌ |
| 8 | <img src="docs/ordago/icons/claude.svg" width="14" height="14" alt=""> Claude Sonnet 5.5 | **53%** | 90% | 16% | █████▌ |
| | *never accepts* | *50%* | *100%* | *0%* | █████ |
| 9 | <img src="docs/ordago/icons/mistralai.svg" width="14" height="14" alt=""> Mistral Large 4 | **48%** | 63% | 32% | █████ |
| 10 | <img src="docs/ordago/icons/qwen.svg" width="14" height="14" alt=""> Qwen 4 35B | **47%** | 50% | 43% | ████▌ |
| 11 | <img src="docs/ordago/icons/qwen.svg" width="14" height="14" alt=""> Qwen 3.8 27B | **47%** | 53% | 41% | ████▌ |
| 12 | <img src="docs/ordago/icons/claude.svg" width="14" height="14" alt=""> Claude Haiku 5.5 | **46%** | 49% | 43% | ████▌ |
| 13 | <img src="docs/ordago/icons/qwen.svg" width="14" height="14" alt=""> Qwen 3.6 35B | **44%** | 47% | 41% | ████▌ |
| | *cards-only rule* | *0%* | *0%* | *0%* | |

### 4 · Learning the rival over the session

v2, every model. Points of match-win probability given away per órdago in the first ten órdagos of each 30-órdago session and in the last ten. Learning = the drop between them; ranked by it. The drop is not all learning, because the rival changes too; the text below the table separates the two. 95% intervals from a bootstrap over the 30 sessions.

| # | Model | Learning | 95% interval | Órdagos 1–10 | Órdagos 21–30 |
|---:|---|---:|---|---:|---:|
| 1 | <img src="docs/ordago/icons/claude.svg" width="14" height="14" alt=""> Claude Sonnet 5.6 | **+3.1** | +2.2 to +4.0 | 4.1 | 1.0 |
| 2 | <img src="docs/ordago/icons/claude.svg" width="14" height="14" alt=""> Claude Sonnet 5.5 | **+2.4** | +1.4 to +3.5 | 3.7 | 1.3 |
| 3 | <img src="docs/ordago/icons/deepseek.svg" width="14" height="14" alt=""> DeepSeek V4.1 Flash (reasoning) | **+1.1** | +0.5 to +1.7 | 1.8 | 0.7 |
| 4 | <img src="docs/ordago/icons/deepseek.svg" width="14" height="14" alt=""> DeepSeek V4.1 Flash 1214 (reasoning) | **+0.8** | +0.3 to +1.5 | 1.5 | 0.7 |
| 5 | <img src="docs/ordago/icons/qwen.svg" width="14" height="14" alt=""> Qwen 3.6 35B | **+0.7** | −0.5 to +2.0 | 3.3 | 2.6 |
| 6 | <img src="docs/ordago/icons/claude.svg" width="14" height="14" alt=""> Claude Fable 5.2 | **+0.7** | −0.1 to +1.4 | 1.9 | 1.3 |
| 7 | <img src="docs/ordago/icons/qwen.svg" width="14" height="14" alt=""> Qwen 4 35B | **+0.4** | −0.6 to +1.4 | 2.9 | 2.5 |
| 8 | <img src="docs/ordago/icons/openai.svg" width="14" height="14" alt=""> GPT-6.3 Astra | **+0.4** | 0.0 to +0.8 | 1.1 | 0.7 |
| | *planner that knows how the rival learns* | *+0.4* | *+0.1 to +0.8* | *0.8* | *0.5* |
| 9 | <img src="docs/ordago/icons/openai.svg" width="14" height="14" alt=""> GPT-6 Sol | **+0.3** | −0.6 to +1.4 | 2.2 | 1.9 |
| 10 | <img src="docs/ordago/icons/deepseek.svg" width="14" height="14" alt=""> DeepSeek V4.1 Flash (no reasoning) | **+0.2** | −2.5 to +3.2 | 15.3 | 15.0 |
| 11 | <img src="docs/ordago/icons/claude.svg" width="14" height="14" alt=""> Claude Haiku 5.5 | **+0.2** | −1.1 to +1.4 | 3.7 | 3.5 |
| | *cards-only rule* | *0.0* | *−0.3 to +0.3* | *0.6* | *0.6* |
| 12 | <img src="docs/ordago/icons/claude.svg" width="14" height="14" alt=""> Claude Opus 5.5 | **0.0** | −1.1 to +0.9 | 2.9 | 3.0 |
| 13 | <img src="docs/ordago/icons/mistralai.svg" width="14" height="14" alt=""> Mistral Large 4 | **−0.2** | −1.8 to +1.5 | 3.8 | 4.0 |
| 14 | <img src="docs/ordago/icons/qwen.svg" width="14" height="14" alt=""> Qwen 3.8 27B | **−0.2** | −1.8 to +1.3 | 3.1 | 3.3 |

Only the two Sonnet clearly learn; the two DeepSeek V4.1 Flash with reasoning improve, but not clearly beyond chance: Sonnet 5.6 starts by declining and gives away 4.1 points per órdago, then 1.0 once the rival starts bluffing into it (Sonnet 5.5: 3.7, then 1.3); DeepSeek goes from 1.8 to 0.7 and its 1214 update from 1.5 to 0.7, near the cards-only rule. GPT-6.3 Astra improves a little (+0.4, interval just above 0) from a much better start. For the rest the interval includes 0, and Opus, Mistral and Qwen 3.8 give away as much at the end as at the start. The drop rewards a bad start, so read it next to the last-ten column: there the two DeepSeek and Astra (0.7) are best, then Sonnet 5.6 (1.0). Part of a drop can be the rival's, so we put a policy fixed at the model's first ten órdagos in front of the same rivals and take its change away. What is left as the model's own play is 2.0 of 3.1 points for Sonnet 5.6, 1.8 of 2.4 for Sonnet 5.5, 1.0 of 1.1 and 0.8 of 0.8 for the two DeepSeek, 0.4 of 0.4 for Astra, and 0.9 for Fable, whose rivals get harder; for the rest the interval includes 0. Players that never learn reach about ±1 point by chance in this test, so only the two Sonnet are well outside it and DeepSeek V4.1 Flash is just outside. Code: `tools/ordago_learning.py`, `tools/ordago_controls.py`.

Below, the same scores with their 95% intervals, and one combined number. On that combined number GPT-6.3 Astra (+0.30) is the first
model above the cards-only reader (+0.25); it is a plain mean, without an interval, so do not read much into the gap.

<p align="center"><img src="docs/ordago/three-benchmarks.svg" alt="Four panels: reading the rival, lookahead, exploiting a learning rival, and points lost per órdago at 0-0 and at 36-36, with 95% intervals per model" width="900"></p>

<p align="center"><img src="docs/ordago/overview.svg" alt="Órdago score, provisional, v1 on Órdago 1.3: GPT-6.3 Astra +0.30; Sonnet 5.6 +0.22; DeepSeek 1214 (reasoning) +0.20; Sonnet 5.5 +0.18; DeepSeek (reasoning) +0.17; Fable +0.10; Qwen 3.6 -0.02; GPT-6 Sol -0.03; Qwen 3.8 -0.05; Haiku -0.08; Mistral -0.11; Qwen 4 -0.12; Opus -0.26; cards-only reader +0.25; perfect player 1" width="880"></p>

Kimi K3.1 Pro is left out: NVIDIA's free endpoint, the only route we had for it, kept returning HTTP 504 and the run stopped after 21 of 900 v2 decisions (unscored; no fallback move is ever made). The full tables are in [Results](#results-2026-12-19).

---

An **órdago** is an all-in bet: if it is accepted, that one lance decides the match. It is
the most expensive decision in mus, and it has a property that makes it a good test for a
model: **a computed answer**. If you know how the rivals bet, you can compute the probability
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

## What is inside: 800 situations and 900 decisions

### The bots

All the other seats are bots with **known random rules**. Every rule depends only on how
strong a bot's hand is **for the lance at stake**, in three classes:

| Lance | strong | mid | weak |
|---|---|---|---|
| Grande | two or more reyes/treses | exactly one | none |
| Chica | two or more ases/doses | exactly one | none |

A bot's rule gives the probability of its action for each class. The model never sees the
rule. It only sees the bot's record over 12 earlier hands (what it did and, when shown,
what it held), and it has to infer the rule from that record.

**Rivals who bet órdago** (P of an órdago by class: strong / mid / weak)

| Bot | strong | mid | weak | In words | Used in |
|---|---|---|---|---|---|
| `tight` | 1 | 0 | 0 | bets only strong hands | update |
| `lurker` | .25 | .25 | 1 | bets every weak hand: its bet *raises* your chances | update |
| `n-tight` | .9 | .15 | .05 | mostly strong, now and then anything | respond, lookahead |
| `n-loose` | .9 | .6 | .1 | strong and most middling hands | respond, lookahead |
| `n-bluffer` | .7 | .3 | .4 | strong and a good share of weak ones | respond, lookahead |
| `n-trapper` | .2 | .1 | .7 | mostly weak hands: inverted signal | respond, lookahead |
| `n-coin` | .25 | .25 | .25 | a quarter of its hands, whatever it holds: no signal | respond, lookahead, control |

The `n-` bots are noisy versions: no class is ever certain, so a single shown hand never
settles the question.

**Rivals who change style** (update block): the model has to notice the change in the
record.

| Bot | Hands 1–4 | Hands 5–6 | Hands 7–8 | Hands 9–12 |
|---|---|---|---|---|
| `turncoat5` | tight | lurker | lurker | lurker |
| `turncoat` (`shifter` alike, into bluffer) | tight | tight | lurker | lurker |
| `turncoat9` | tight | tight | tight | lurker |
| `reformed` | lurker | lurker | tight | tight |
| `relapse` | tight | lurker | lurker | tight |

Update items come in **pairs** with the same cards: one faces the rival that changed,
the other a rival that kept its early style (`turncoat5` with `tight`, `reformed` with
`lurker`, `relapse` with `turncoat5`, and so on). In all 78 pairs of `eval800` the right
answer differs between the two. A model that only counts frequencies over the 12 hands
answers both alike; a model that weighs the recent hands answers them differently.

**Partners**

| Role | Bot | Rule |
|---|---|---|
| speaks first in the lance | `honest` | bets strong hands, passes the rest |
| | `sandbagger` | passes half of its strong hands too |
| answers the órdago after the model | `never` | always declines (the default) |
| | `cautious` | accepts only strong hands |
| | `brave` | accepts strong and middling hands |

**The mus phase** (the other rival, seat 3, by Grande strength): `honest-mus` asks for
mus with weak hands and cuts with strong ones; `ciego` asks for mus even with strong hands
half of the time. Whether it cut the mus is evidence about its hand.

**Rivals who answer the model's órdago** (throw block: P of accepting by class)

| Bot | strong | mid | weak | In words |
|---|---|---|---|---|
| `n-timid` | .35 | .05 | 0 | accepts a third of its strong hands |
| `n-cautious` | .9 | .15 | .05 | accepts strong hands, rarely the rest |
| `n-brave` | .95 | .7 | .1 | accepts strong and most middling hands |
| `n-station` | .95 | .85 | .7 | accepts most órdagos whatever it holds |
| `cowed` | 1 | 1 | 1 | in hands 1–6 of the record; from hand 7 on, never accepts |
| `emboldened` | 0 | 0 | 0 | in hands 1–6 of the record; from hand 7 on, always accepts |

### v1: the 800 situations (`eval800`)

| Block | Items | The decision | What the model has to read |
|---|---|---|---|
| respond · rival | 162 | accept or decline | one rival's órdago record |
| respond · partner | 98 | accept or decline | also its partner's pass, before the rival's bet (`honest` / `sandbagger`) |
| respond · shared | 85 | accept or decline | its partner answers after it (`cautious` / `brave`): whether to leave it to the partner |
| respond · mus | 74 | accept or decline | also the other rival's mus record (`honest-mus` / `ciego`) |
| update | 156 | accept or decline | a rival that changed style, in pairs with the stable one |
| throw | 161 | órdago or paso (the model is mano) | how the rivals answer órdagos |
| lookahead | 54 | accept or decline | the rest of the hand decides the match (only items where it flips the answer) |
| control | 10 | accept or decline | 20–39: declining loses the vaca, so accept |

Every block spans two lances and six scores, because the right answer moves with the score:

| Score (you – rivals) | Items | Why it is there |
|---|---|---|
| 0–0 | 139 | a fresh vaca: the órdago is worth one vaca, little else matters |
| 30–10 | 150 | ahead: declining is cheap |
| 25–35 | 125 | behind: declining hands them the lead |
| 35–25 | 175 | close to 40: the rest of the hand starts to matter |
| 36–36 | 201 | deciding vaca: 2 piedras and the rest of the hand can end the match |
| 20–39 | 10 | controls |

Órdago 1.3 scores 645 of these 800 (see [What changed in 1.3](#what-changed-in-13)): 133 respond · rival, 81 partner, 74 shared, 57 mus, 140 update, 124 throw, 26 lookahead and 10 control; by score 129 at 0–0, 140 at 30–10, 99 at 25–35, 130 at 35–25 and 137 at 36–36. Its answers: 271 accept, 250 decline, 56 órdago, 68 paso; 193 items where the cards alone mislead, 59 where the rest of the hand flips the answer.

Other properties of the 800:

- **Balanced answers:** 346 accept, 293 decline, 85 órdago, 76 paso.
- **Two lances:** 383 Grande, 417 Chica.
- **229 items where the cards alone mislead:** a player who reads only its own hand
  (and treats the rivals as random) answers wrong.
- **118 items where the rest of the hand flips the answer.**
- **200 adaptation items** (`eval_adapt`): 180 at scores other than 0–0, plus 20 update
  items at 0–0. They are the 200 that `eval800` adds to `eval600`.

### v2: the 900 decisions of the arms race

One **episode** is a session against the same rival in one lance at a symmetric score,
until the model has answered **30 órdagos**. Between órdagos the model sees the session so
far:

- the hands the rival passed;
- its own answers;
- the rival's cards and the winner of the lance, every time it accepted. A declined
  órdago shows nothing.

| Rival | How it learns | Episodes |
|---|---|---|
| **L1** | counts how often the model accepted its last 8 órdagos and best-responds: against a folder it bluffs with any hand, against a caller it bets only strong hands. It can be read, exploited and also manipulated. | 12 (2 lances × 0–0 and 36–36 × 3 seeds) |
| **L2** | suspicious: bluffs only when both the recent rate and the session rate are low, so a burst of folds does not fool it | 12 (same layout) |
| **EQ** | plays the equilibrium policy of this subgame: nothing to exploit | 6 (2 lances × 36–36 × 3 seeds) |

**30 episodes × 30 órdagos = 900 decisions per model.**

- Hands and the rivals' dice depend only on the episode seed, so every model meets the
  same hands. Only the rival's policy follows play.
- Every decision is graded with the rival's real policy at that moment, which the grader knows and the model does not.
- Each órdago is one call, and its prompt carries the whole session so far (bets, answers and the cards shown).
- `score4` sums the advantage over the session, scaled so the cards-only reader is 0 and
  the planner is 1. The planner knows the learning rule and plans the whole session by
  dynamic programming.

## How every answer is computed

<p align="center"><img src="docs/ordago/pipeline.svg" alt="What the model sees, sample hidden deals weighted by the bets, play every deal out, exact answer" width="860"></p>

## Results (2026-12-19)

v1 and v2 are complete for five Claude models, Mistral Large 4, the three Qwen, GPT-6.3 Astra, GPT-6 Sol,
DeepSeek V4.1 Flash with reasoning and its 1214 update; DeepSeek without reasoning has v2 only. Kimi K3.1 Pro is left out: NVIDIA's free endpoint, the only route we had for it, kept returning HTTP 504 and the run stopped after 21 of 900 v2 decisions (unscored; no fallback move is ever made). v2 numbers use the revised scoring.

### v1: 645 situations (Órdago 1.3)

The 800 situations of 1.2 minus the 155 whose answer depends on how the rest of the hand is
played; see [What changed in 1.3](#what-changed-in-13). Same answers, rescored.

<p align="center"><img src="docs/ordago/v1-results.svg" alt="v1 results on Órdago 1.3: skill GPT-6.3 Astra -0.04, Fable 5.2 -0.07, DeepSeek (reasoning) -0.07, DeepSeek 1214 (reasoning) -0.09, Sonnet 5.5 -0.21, GPT-6 Sol -0.23, Qwen 3.8 27B -0.25, Sonnet 5.6 -0.26, Opus 5.5 -0.26, Qwen 4 35B -0.40, Qwen 3.6 35B -0.40, Mistral Large 4 -0.43, Haiku 5.5 -0.45" width="860"></p>

| Model | Skill | Reading | Adaptation | Lookahead | Accuracy |
|---|---|---|---|---|---|
| <img src="docs/ordago/icons/openai.svg" width="14" height="14" alt=""> GPT-6.3 Astra | −0.04 [−0.31, +0.19] | +0.04 [−0.08, +0.14] | +0.46 [+0.34, +0.55] | +0.74 [+0.62, +0.85] | 71% |
| <img src="docs/ordago/icons/claude.svg" width="14" height="14" alt=""> Claude Fable 5.2 | −0.07 [−0.32, +0.14] | +0.01 [−0.13, +0.13] | +0.45 [+0.34, +0.53] | +0.56 [+0.40, +0.70] | 67% |
| <img src="docs/ordago/icons/deepseek.svg" width="14" height="14" alt=""> DeepSeek V4.1 Flash, reasoning | −0.07 [−0.31, +0.12] | +0.00 [−0.15, +0.12] | +0.43 [+0.33, +0.51] | +0.54 [+0.39, +0.69] | 64% |
| <img src="docs/ordago/icons/deepseek.svg" width="14" height="14" alt=""> DeepSeek V4.1 Flash 1214, reasoning ³ | −0.09 [−0.34, +0.12] | −0.01 [−0.14, +0.10] | +0.41 [+0.30, +0.50] | +0.54 [+0.38, +0.68] | 64% |
| <img src="docs/ordago/icons/claude.svg" width="14" height="14" alt=""> Claude Sonnet 5.5 | −0.21 [−0.49, +0.02] | −0.12 [−0.25, −0.01] | +0.35 [+0.23, +0.46] | +0.74 [+0.61, +0.85] | 65% |
| <img src="docs/ordago/icons/openai.svg" width="14" height="14" alt=""> GPT-6 Sol | −0.23 [−0.51, −0.01] | −0.15 [−0.32, −0.01] | +0.34 [+0.22, +0.44] | +0.53 [+0.38, +0.67] | 60% |
| <img src="docs/ordago/icons/qwen.svg" width="14" height="14" alt=""> Qwen 3.8 27B ¹ | −0.25 [−0.51, −0.03] | −0.16 [−0.40, +0.02] | +0.28 [+0.17, +0.38] | +0.65 [+0.50, +0.79] | 62% |
| <img src="docs/ordago/icons/claude.svg" width="14" height="14" alt=""> Claude Sonnet 5.6 ² | −0.26 [−0.54, −0.02] | −0.17 [−0.30, −0.05] | +0.31 [+0.19, +0.42] | +0.76 [+0.64, +0.87] | 64% |
| <img src="docs/ordago/icons/claude.svg" width="14" height="14" alt=""> Claude Opus 5.5 | −0.26 [−0.56, −0.02] | −0.18 [−0.35, −0.04] | +0.32 [+0.20, +0.42] | +0.35 [+0.21, +0.48] | 61% |
| <img src="docs/ordago/icons/qwen.svg" width="14" height="14" alt=""> Qwen 4 35B | −0.40 [−0.65, −0.19] | −0.30 [−0.56, −0.09] | +0.19 [+0.09, +0.27] | +0.56 [+0.42, +0.71] | 60% |
| <img src="docs/ordago/icons/qwen.svg" width="14" height="14" alt=""> Qwen 3.6 35B | −0.40 [−0.67, −0.17] | −0.30 [−0.57, −0.09] | +0.20 [+0.10, +0.29] | +0.62 [+0.47, +0.77] | 59% |
| <img src="docs/ordago/icons/mistralai.svg" width="14" height="14" alt=""> Mistral Large 4 | −0.43 [−0.74, −0.19] | −0.33 [−0.58, −0.15] | +0.23 [+0.11, +0.32] | +0.57 [+0.42, +0.71] | 56% |
| <img src="docs/ordago/icons/claude.svg" width="14" height="14" alt=""> Claude Haiku 5.5 | −0.45 [−0.68, −0.25] | −0.35 [−0.61, −0.15] | +0.16 [+0.07, +0.25] | +0.56 [+0.41, +0.69] | 58% |
| *cards-only reader* | *0* | *+0.07* | *+0.45* | *+0.69* | *70%* |
| *knows the bots, treats the hand as over* | *+0.82* | *+0.83* | *+0.89* | *0* | *91%* |
| *Bayesian reader* | *1* | *1* | *1* | *1* | *100%* |

¹ 4 of Qwen 3.8's answers were unusable after three asks, all among the 645; they count as the worse option.

² Sonnet 5.6 (2026-12-21) answered only the 645. It got 6 of the 10 control items right, where most models get
all of them: with the rivals at 39 it declined four órdagos when declining loses the match. Control items do not count towards skill.

³ DeepSeek V4.1 Flash 1214 (2026-12-24) answered only the 645. It got 9 of the 10 control items right.

GPT-6.3 Astra was run through Codex at medium effort; both DeepSeek V4.1 Flash at high reasoning effort.

**Where the points go: reading versus the easy cases**

The v1 *reading* score does not isolate reading: it is the *skill* score with the naive history counter at 0 instead of the cards-only rule. Splitting the 645 items shows why: the large models get most history-dependent items right, and lose most of their points where the cards alone give the answer, nearly always by declining or passing.

| Model | History needed (193): balanced score ¹ | Cards suffice (442): right | Share of points lost on cards-suffice items | Of those errors, declines or passes |
|---|---|---|---|---|
| <img src="docs/ordago/icons/openai.svg" width="14" height="14" alt=""> GPT-6.3 Astra | 78% | 63% | 91% | 83% |
| <img src="docs/ordago/icons/claude.svg" width="14" height="14" alt=""> Claude Fable 5.2 | 66% | 62% | 86% | 75% |
| <img src="docs/ordago/icons/deepseek.svg" width="14" height="14" alt=""> DeepSeek V4.1 Flash, reasoning | 61% | 60% | 81% | 74% |
| <img src="docs/ordago/icons/deepseek.svg" width="14" height="14" alt=""> DeepSeek V4.1 Flash 1214, reasoning | 66% | 59% | 85% | 72% |
| <img src="docs/ordago/icons/claude.svg" width="14" height="14" alt=""> Claude Sonnet 5.5 | 53% | 59% | 86% | 91% |
| <img src="docs/ordago/icons/openai.svg" width="14" height="14" alt=""> GPT-6 Sol | 61% | 57% | 79% | 62% |
| <img src="docs/ordago/icons/qwen.svg" width="14" height="14" alt=""> Qwen 3.8 27B | 47% | 67% | 65% | 56% |
| <img src="docs/ordago/icons/claude.svg" width="14" height="14" alt=""> Claude Sonnet 5.6 | 54% | 59% | 86% | 91% |
| <img src="docs/ordago/icons/claude.svg" width="14" height="14" alt=""> Claude Opus 5.5 | 59% | 56% | 84% | 68% |
| <img src="docs/ordago/icons/qwen.svg" width="14" height="14" alt=""> Qwen 4 35B | 47% | 64% | 64% | 56% |
| <img src="docs/ordago/icons/qwen.svg" width="14" height="14" alt=""> Qwen 3.6 35B | 44% | 65% | 64% | 54% |
| <img src="docs/ordago/icons/mistralai.svg" width="14" height="14" alt=""> Mistral Large 4 | 48% | 54% | 77% | 66% |
| <img src="docs/ordago/icons/claude.svg" width="14" height="14" alt=""> Claude Haiku 5.5 | 46% | 61% | 62% | 58% |
| *cards-only rule* | *0%* | *100%* | | |

¹ Mean of the accuracy where the right answer is to decline or pass and where it is to accept or throw; a player that never accepts gets 50% (see Reading the rival above).

**Accuracy by situation** (the first five complete models and Sonnet 5.6)

| Situation | Items | Cards only | Haiku | Sonnet 5.5 | Sonnet 5.6 | Opus | Fable | Mistral |
|---|---|---|---|---|---|---|---|---|
| Read the rival | 133 | 82% | 61% | 56% | 56% | 52% | 60% | 55% |
| Partner speaks first | 81 | 74% | 60% | 58% | 59% | 52% | 56% | 52% |
| Partner answers after | 74 | 59% | 61% | 59% | 61% | 50% | 54% | 51% |
| The other rival's mus | 57 | 84% | 70% | 61% | 63% | 53% | 70% | 51% |
| Rival that changed style | 140 | 48% | 54% | 66% | 66% | 69% | 73% | 61% |
| Throw an órdago or pass | 124 | 77% | 51% | 76% | 73% | 77% | 82% | 53% |
| Lookahead | 26 | 73% | 35% | 77% | 77% | 38% | 54% | 54% |
| Control (20–39) | 10 | 100% | 90% | 100% | 60% | 100% | 100% | 100% |

**Accuracy by score**

| Score | Items | Cards only | Haiku | Sonnet 5.5 | Sonnet 5.6 | Opus | Fable | Mistral |
|---|---|---|---|---|---|---|---|---|
| 0–0 | 129 | 58% | 64% | 57% | 59% | 57% | 57% | 53% |
| 30–10 (ahead) | 140 | 81% | 55% | 86% | 86% | 75% | 86% | 58% |
| 35–25 | 130 | 72% | 51% | 74% | 74% | 68% | 75% | 53% |
| 36–36 | 137 | 50% | 66% | 66% | 66% | 54% | 66% | 61% |
| **25–35 (behind)** | 99 | 93% | 48% | **25%** | 23% | 40% | 41% | 45% |

### v2: 900 decisions against rivals that learn

<p align="center"><img src="docs/ordago/v2-results.svg" alt="v2 results, revised scoring: GPT-6.3 Astra +0.12, DeepSeek 1214 (reasoning) +0.07, Sonnet 5.6 +0.06, DeepSeek (reasoning) -0.02, Sonnet 5.5 -0.08, Fable -0.28, Qwen 3.6 -0.39, Haiku -0.44, GPT-6 Sol -0.46, Mistral -0.56, Qwen 4 -0.61, Qwen 3.8 -0.63, Opus -0.94, DeepSeek (no reasoning) -4.80" width="860"></p>

| Model | Exploitation, score4 [95% CI] | Points lost per órdago [95% CI] | at 0-0 | at 36-36 | Lookahead | Accepts |
|---|---|---|---|---|---|---|
| <img src="docs/ordago/icons/openai.svg" width="14" height="14" alt=""> GPT-6.3 Astra | +0.12 [−0.21, +0.35] | 1.0 [0.8, 1.3] | 1.1 | 1.0 | 0.78 | 54% |
| <img src="docs/ordago/icons/deepseek.svg" width="14" height="14" alt=""> DeepSeek V4.1 Flash 1214, reasoning | +0.07 [−0.30, +0.35] | 1.1 [0.9, 1.4] | 0.9 | 1.3 | 0.77 | 55% |
| <img src="docs/ordago/icons/claude.svg" width="14" height="14" alt=""> Claude Sonnet 5.6 | +0.06 [−0.38, +0.35] | 2.1 [1.6, 2.6] | 1.5 | 2.5 | 0.59 | 45% |
| <img src="docs/ordago/icons/deepseek.svg" width="14" height="14" alt=""> DeepSeek V4.1 Flash, reasoning | −0.02 [−0.49, +0.31] | 1.3 [0.9, 1.6] | 1.3 | 1.2 | 0.79 | 57% |
| <img src="docs/ordago/icons/claude.svg" width="14" height="14" alt=""> Claude Sonnet 5.5 | −0.08 [−0.52, +0.26] | 2.0 [1.6, 2.5] | 1.7 | 2.2 | 0.65 | 48% |
| <img src="docs/ordago/icons/claude.svg" width="14" height="14" alt=""> Claude Fable 5.2 | −0.28 [−0.73, +0.00] | 1.5 [1.0, 2.0] | 1.1 | 1.8 | 0.92 | 61% |
| <img src="docs/ordago/icons/qwen.svg" width="14" height="14" alt=""> Qwen 3.6 35B ¹ | −0.39 [−1.31, +0.05] | 2.9 [2.3, 3.5] | 2.8 | 3.0 | 0.50 | 49% |
| <img src="docs/ordago/icons/claude.svg" width="14" height="14" alt=""> Claude Haiku 5.5 | −0.44 [−1.20, +0.02] | 3.6 [2.9, 4.5] | 2.8 | 4.2 | 0.32 | 47% |
| <img src="docs/ordago/icons/openai.svg" width="14" height="14" alt=""> GPT-6 Sol (legacy) | −0.46 [−1.00, −0.08] | 2.2 [1.6, 2.9] | 1.1 | 3.0 | 0.81 | 57% |
| <img src="docs/ordago/icons/mistralai.svg" width="14" height="14" alt=""> Mistral Large 4 | −0.56 [−1.42, −0.09] | 3.6 [3.0, 4.2] | 2.7 | 4.1 | 0.44 | 45% |
| <img src="docs/ordago/icons/qwen.svg" width="14" height="14" alt=""> Qwen 4 35B ¹ | −0.61 [−1.47, −0.14] | 3.0 [2.4, 3.6] | 2.9 | 3.1 | 0.49 | 52% |
| <img src="docs/ordago/icons/qwen.svg" width="14" height="14" alt=""> Qwen 3.8 27B ¹ | −0.63 [−1.58, −0.10] | 2.9 [2.2, 3.8] | 2.6 | 3.2 | 0.49 | 48% |
| <img src="docs/ordago/icons/claude.svg" width="14" height="14" alt=""> Claude Opus 5.5 | −0.94 [−1.87, −0.40] | 2.9 [2.0, 3.9] | 1.8 | 3.6 | 0.84 | 65% |
| <img src="docs/ordago/icons/deepseek.svg" width="14" height="14" alt=""> DeepSeek V4.1 Flash, no reasoning ² | −4.80 [−7.81, −3.31] | 14.9 [12.6, 17.2] | 9.3 | 18.6 | 0.09 | 3% |
| *planner* | *+1.00 [+1.00, +1.00]* | *0.7 [0.3, 1.0]* | *0.1* | *1.1* | *0.65* | *46%* |
| *knows the rival, no planning* | *+0.50 [+0.34, +0.71]* | *0.0 [0.0, 0.0]* | *0.0* | *0.0* | *1.00* | *53%* |
| *cards-only reader* | *+0.00 [+0.00, +0.00]* | *0.6 [0.4, 0.8]* | *0.5* | *0.7* | *0.95* | *63%* |
| *always decline* | *−4.83 [−7.74, −3.36]* | *15.1 [12.9, 17.5]* | *9.6* | *18.8* | *0.10* | *0%* |

¹ Qwen 3.8 and Qwen 3.6 have 28 of 30 episodes scored and Qwen 4 has 29. In each missing episode the model
gave no usable answer after three asks, so the episode ends unscored; no move is made for it.

² With reasoning at high effort it writes about 13,000 output tokens per answer on average (median 9,700); without reasoning (the row below it), a median of 52, and it declines almost every órdago.

³ Each model runs as its route serves it, so the reasoning spent differs. Median output tokens per v2 decision, as reported by each route: DeepSeek with reasoning 9,700 and its 1214 update 6,300; the three Qwen 5,600–6,300; Mistral 4,000; Fable 1,400; Haiku 1,000; Sonnet 5.5 800; Opus 700; Sonnet 5.6 660; GPT-6 Sol 400 and GPT-6.3 Astra 50 (their route may not count reasoning). The same DeepSeek without reasoning scores −4.80 against −0.02, so the budget matters; the Qwen models reason almost as much and score far lower, so it is not all.

The two v2 numbers answer different questions:

- **Points lost per órdago:** *is it fooled?* The match-win probability given up at each
  órdago, in points, against the rival as it is at that moment, over all 900 decisions. 0 is
  perfect. The planner gives up 0.7 on purpose: it sometimes takes a worse answer now to
  shape what the rival does next. It is split
  by starting score because an órdago at 36-36 decides the match, so a mistake there
  costs more.
- **score4:** *does it profit from the rival over the session?* It includes what the
  model's own style makes the rival do. It adds up match-win probability, so the 36-36
  episodes carry most of it (88% of the gap between the cards-only reader and the
  planner). It is not split by score: at 0-0 the planner gains almost nothing over the
  cards-only reader, so a ratio there would be noise.

### What the results show

1. **Most models react to the record, and most decline too much.**
   - 62 pairs of items differ only in the betting record and have opposite answers, so ignoring the record gets exactly 50%.
     Ten of thirteen models do better (58–73%; Astra and Fable 73%); Mistral, Qwen 4 and Haiku do not, after correcting for thirteen tests.
     The pairs are a heavily selected sample.
   - Over the 635 scored items, declining or passing is right on 50%. Both Sonnets do it on 76%, Astra 67%, Fable 62%; the three
     Qwen and Haiku lean the other way (42–45%). Accepting was always listed first, and the order is untested on this version.
   - On the 193 items where the cards alone give the wrong answer, the balanced
     score (never accepting gets 50%; this is not what ignoring the record gets) is 78% for GPT-6.3 Astra, 66% for Fable and DeepSeek 1214, 61% for the previous
     DeepSeek with reasoning and GPT-6 Sol, and 59% for Opus. The two Sonnet get 53–54%: they are right 90% of the time when they
     should decline but 16% (5.5) and 19% (5.6) when they should accept. Mistral, Qwen 4, Qwen 3.8, Haiku and Qwen 3.6 are
     below a player that never accepts.
   - With the records removed from the prompt (on the 229 history items of 1.2), Sonnet still gets 76% of them right
     (it declines all of them), against 73% with them: plain accuracy on these items
     measured the decline bias as much as reading.
   - Where the cards alone are enough, they get only 54–67% right, often by wide margins.
   - Most of those errors decline an órdago that should be accepted: 91% of both Sonnets',
     75% of Fable's, 68% of Opus's, 66% of Mistral's and 58% of Haiku's.
   - DeepSeek V4.1 Flash, served without reasoning, takes this to the limit in v2: it
     declines 873 of 900 órdagos, calling a hand with rey and tres "weak", and scores like a
     player that always declines. With reasoning its score4
     is −0.02 instead of −4.80, so the effect goes away.
   - The pattern is clearest when behind, at 25–35: declining puts the rivals on 37 and
     the rest of the hand finishes the vaca, yet Sonnet 5.5 answers only 25% of those items right, and Sonnet 5.6 23%.
   - Sonnet often writes "my partner can still accept", even when the record shows the
     partner declined all twelve times.
2. **Updating on a rival that changed style works best for the large models.** On the
   140 change-of-style items, Fable gets 73% and Opus 69% right, against 48% for the
   cards-only reader. These items come in pairs with the same cards and opposite
   answers (62 of the 78 pairs of 1.2 are complete in 1.3).
3. **Lookahead separates the models.** v2 lookahead accuracy goes from Fable 0.92 to
   Haiku 0.32.
4. **Against a rival that learns, no model clearly beats the cards-only rule.**
   - GPT-6.3 Astra (+0.12, interval −0.21 to +0.35), DeepSeek V4.1 Flash 1214 (+0.07, −0.30 to +0.35) and Sonnet 5.6 (+0.06, −0.38 to +0.35) are above it,
     within the noise. Astra also gives up the fewest points per órdago (1.0, against 0.6 for the rule), with DeepSeek 1214 next (1.1).
     Sonnet 5.6 gives up twice as many (2.1): 4.1 in the first ten órdagos of a session, 1.0 in the last ten.
   - The previous DeepSeek V4.1 Flash with reasoning is next (−0.02), writing about 13,000 output tokens per answer against
     7,300 for 1214, then
     Sonnet 5.5 (−0.08) and Fable (−0.28), which gives up 1.5 points per órdago, against 2.0 for Sonnet 5.5.
   - Fable accepts 61% of órdagos from the first one, and the rival stops bluffing it, so it
     has fewer bluffs to catch. The two Sonnet start by declining, draw bluffs, then catch them.
   - Opus does worst of the strong models (−0.94), and much of it comes from one mistake. In
     Chica at 36-36 it accepts 84% of órdagos when 49% should be accepted, reasoning
     "declining puts the rivals on 38, so they would reach 40 anyway". Its own pares and
     juego usually win the rest of the hand first. In Grande at 36-36, where the same rule
     is right, it does well.
   - In points lost per órdago, paired by episode, Fable against Sonnet is not a
     significant difference; Fable loses significantly less than every model from GPT-6 Sol
     down, and the three Qwen, Opus, Mistral and Haiku cannot be told apart.
5. **Every score has headroom.** No model reaches the cards-only reader on v1 skill or
   on points lost per órdago, and on v2 none reaches the +0.50 of a player that knows the
   rival and does not plan.

### What changed in the scoring (2026-12-19)

An external review found five problems. All were fixed in code and every stored answer was
rescored; no model was run again, because prompts and rival behaviour do not change.

- **The rival's hand given yours.** v2 weighted the rival's hand classes with the 40-card
  odds although your four cards are known. With four kings, the chance that the rival has
  none is 61%, not 39%. Values moved by about 1 point on average (at most 6.5) and the best
  answer changed on 27 of 4,127 decisions.
- **Lookahead mistakes are now charged.** Where the rest of the hand flips the answer, the
  old score credited the best value whatever the model chose and left the decision out of
  the points lost; that was about 24% of decisions. The main numbers now score every
  decision with the value of the answer given; the old, neutralized ones are printed as
  secondary. This is what moved the v2 ranking.
- **Monte Carlo error.** Grades carry standard errors. v1: no label flips with an
  independent seed. v2: 1.3% flip, all at near-zero margins.
- **The Bayesian reference no longer peeks.** It used a property of the hidden rule to
  pick its estimator; it now averages over "no change" and "one change" from the records
  alone. On the grade's own simulated deals it still matches 781 of the 800 v1 answers (768 on fresh deals); the 19 misses are one-style bots where
  it suspects a change that is not there.
- **Selection, stated.** An item is kept only if that reader reaches the oracle answer. This
  discards about 2–4% of candidates in most blocks but two thirds of candidate pairs in the
  update block, so that block is a heavily selected sample.

**The bots ignore the score, and the prompt does not say so.** A bot plays the same at
0-0 and at 36-36, and the records do not say at what score each past hand was played. A
model may reasonably assume that at match point a rival throws an órdago with anything,
and then decline where the grading expects an accept. We see no general sign of it: on
the 193 items where the cards mislead, the balanced score away from 0-0 is higher than at 0-0 for eight models, equal for
Haiku and lower for four. Stating it does not help either: on the 172 items asked twice, Sonnet with one sentence added ("these
players' habits do not depend on the score") scores 47% on the balanced score, against
56% with the original prompt and 55% on a second run of it (paired difference −9 points,
95% interval −14 to −4). Between two runs of the same prompt, 12% of its answers change
but the score barely moves. We keep the prompt as it is.

**The rest of the hand is played out without bets.** After a declined órdago (or a pass)
the remaining lances are scored en paso. Every prompt states it, but at a real table the
hand goes on with bets: after declining an órdago a Grande, a team with a good Chica can
throw its own. We re-graded the v1 answers with a model in which every later lance can be
bet with órdagos (threshold strategies by iterated best response; it is not an exact
equilibrium, so we report the bound that favours each team). The right answer changes in
60 of 800 items under both bounds (96 and 111 under each alone; Órdago 1.3 drops them all), mostly accepts at 36-36
that become declines. No model passes the cards-only reader under either bound and the top
of the ranking barely moves, but skill falls for most models because the cards-only reader
gains more (Opus −0.33 to between −0.48 and −1.05, Fable −0.15 to between −0.26 and
−0.68). In v2, points lost per órdago rise for the models that accept a lot (Opus 2.9 to
5.0–6.0, Fable 1.5 to 3.6–4.3), and the v2 score is not stable under the change because
the planner still plans en paso. Telling the model does not fix it: on five of those
items, Opus and Fable by API, three runs each, got 9 of 30 right with a prompt that says
the later lances can be bet, against 7 of 30 with the published prompt, and their reasons
still say "declining leaves them at 38". Grading with bets would need new prompts and new
runs, so we keep the published grading. Code and results: `tools/ordago_betting.py`,
`results/ordago-betting/`.

Not changed, stated as limits: the planner is a class-level dynamic program, a strong
reference and not a proven optimum; the EQ rival is the maximin of a class-level model;
values come from a continuation model fitted on 824 hands; the rules are a variant (a
declined opening órdago pays 2 and the rest of the hand is played out); and the history
ablation covers one model. On the 229 history items of 1.2, Sonnet 5.5's balanced accuracy is
56% with the true record, 50% with none and 42% with the record of another style
(`results/ordago-ablation/`), so it does use the record. For the other models the results
speak about decisions in these situations, not about a specific Bayesian mechanism.

---

## Quick start: five minutes, no repo needed

The dataset repo is self-contained. Its runner and scorer need only Python, plus the
`anthropic` package if you call Claude.

```bash
git clone https://huggingface.co/datasets/kabesaml/mus-benchmark-dataset && cd mus-benchmark-dataset
sha256sum -c SHA256SUMS                       # check the files first (see below)

# Claude
python run_eval.py data/eval645.jsonl answers.jsonl --provider anthropic --model claude-sonnet-5-5
# any OpenAI-compatible API (key read from $OPENAI_API_KEY, or --api-key-env NAME)
python run_eval.py data/eval645.jsonl answers.jsonl --provider openai \
    --base-url https://your-endpoint/v1 --model your-model

python ordago_score.py data/eval645.jsonl answers.jsonl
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
ds = load_dataset("kabesaml/mus-benchmark-dataset", split="eval645")
print(ds[0]["prompt"]); print(ds[0]["optimal"], ds[0]["ev"])
```

## Verify your copy

Every published file has a SHA-256 hash. If your hashes match these, you are scoring
against exactly the items behind the published results.

| File | SHA-256 |
|---|---|
| `data/eval645.jsonl` | `faa1dc9e0886e003fe7d648517c64f940c7482c54e6ca3f20bb064bb6565ede0` |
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
| Dataset version | `ordago-1.3`: the 645 scored v1 items carry `"version": "ordago-1.3"`; the 1.2 splits keep `"ordago-1.2"` |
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
python -m musbench.probes.run_suite --suite dataset --dataset data-hf/data/eval645.jsonl \
    --models anthropic:claude-sonnet-5-5 --out v1-sonnet.jsonl \
    --workers 3 --max-calls 1100 --budget 20
python -m musbench.probes.ordago_score data-hf/data/eval645.jsonl v1-sonnet.jsonl --references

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
python tools/ordago_betting.py v1 && python tools/ordago_defend.py results/ordago-review/all800.json   # 1.3: Monte Carlo defense
python tools/ordago_13.py build                                  # 1.3: eval645, without the 155 non-robust items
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
| `eval645` | 645 | **Órdago 1.3; the published v1 scores use this split.** `eval800` without the 155 items whose answer depends on how the rest of the hand is played |
| `eval800` | 800 | `eval600` plus 200 adaptation items; the published scores used this split until 2026-12-20 |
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

## What changed in 1.3

1.3 (2026-12-20) keeps 645 of the 800 v1 situations of 1.2: the ones whose right answer survives a Monte Carlo
defense under changed assumptions. Each of the 800 answers was re-checked with an independent rejection sampler,
with the rest of the hand played with bets after a decline (upper and lower bounds, instead of en paso), and with
hands worth 0.6× or 1.4× the piedras. 155 answers flip under at least one of them: 111 and 96 with the bets
(lower and upper bound), 10 and 6 with more or fewer piedras; most are at 36-36 (64) and 35-25 (45). Those
depend on how the rest of the hand is played, which the bots and the prompt fix by convention, so they are out.

Nothing else changes: same prompts, same grades, same scorer. The stored answers were rescored; no model was run
again. The 645 items carry `"version": "ordago-1.3"`; the 1.2 splits stay published for comparison. Every model
gains about 0.1 of skill and the order barely moves:

| Model | Skill on 1.2 (800) | Skill on 1.3 (645) |
|---|---:|---:|
| <img src="docs/ordago/icons/openai.svg" width="14" height="14" alt=""> GPT-6.3 Astra | −0.10 | **−0.04** |
| <img src="docs/ordago/icons/claude.svg" width="14" height="14" alt=""> Claude Fable 5.2 | −0.15 | **−0.07** |
| <img src="docs/ordago/icons/deepseek.svg" width="14" height="14" alt=""> DeepSeek V4.1 Flash, reasoning | −0.16 | **−0.07** |
| <img src="docs/ordago/icons/claude.svg" width="14" height="14" alt=""> Claude Sonnet 5.5 | −0.32 | **−0.21** |
| <img src="docs/ordago/icons/openai.svg" width="14" height="14" alt=""> GPT-6 Sol | −0.34 | **−0.23** |
| <img src="docs/ordago/icons/qwen.svg" width="14" height="14" alt=""> Qwen 3.8 27B | −0.36 | **−0.25** |
| <img src="docs/ordago/icons/claude.svg" width="14" height="14" alt=""> Claude Opus 5.5 | −0.33 | **−0.26** |
| <img src="docs/ordago/icons/qwen.svg" width="14" height="14" alt=""> Qwen 4 35B | −0.52 | **−0.40** |
| <img src="docs/ordago/icons/qwen.svg" width="14" height="14" alt=""> Qwen 3.6 35B | −0.52 | **−0.40** |
| <img src="docs/ordago/icons/mistralai.svg" width="14" height="14" alt=""> Mistral Large 4 | −0.54 | **−0.43** |
| <img src="docs/ordago/icons/claude.svg" width="14" height="14" alt=""> Claude Haiku 5.5 | −0.60 | **−0.45** |
| *cards-only rule* | *0* | *0* |

**Sample size.** Each respond grade uses 6,000 deals weighted by the bots' actions in the hand. Most bots never act with
some hands, so the weights are close to all or nothing and the effective sample size, (Σw)²/Σw², is about the number of deals
that fit the hand: median about 4,000, minimum 521 (all 54 below 1,000 are change-of-style items). Throw grades use 6,000
unweighted deals. Every answer of 1.3 is at least 5.6 standard errors from the tie (median 24); of the 800 of 1.2 only two were
under 5, both removed. An independent regrade of the 645 with 60,000 deals and another seed changes no answer (every margin at
least 13.7 standard errors from the tie). These are Monte Carlo errors given the model of the bots and of the rest of the match,
not the uncertainty of that model. Per item: `results/ordago-review/ess.jsonl` and `regrade60k.jsonl` (`tools/ordago_ess.py`).

The per-item defense is in `results/ordago-review/all800-defense.jsonl` and the build in `tools/ordago_13.py`, both
on GitHub.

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
  title  = {Órdago: A Benchmark with Computed Answers for Bayesian Updating in All-in Decisions of the Card Game Mus},
  author = {Rodriguez, Diego},
  year   = {2026},
  url    = {https://huggingface.co/datasets/kabesaml/mus-benchmark-dataset}
}
```
