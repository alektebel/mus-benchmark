# Decision records, version 1 (`musbench.decision/1`)

One JSON object per decision a model made, whatever produced it:

- a tournament match (`tournament`);
- the opponent-reading probe, E4 in the paper (`probe`);
- the bot suite (`suite`).

All analyses read this one shape, and released runs ship in it.

- **Writer, converters and validator:** `src/musbench/records/decision.py`.
- **Native format:** the bot suite (`probes/run_suite.py`) writes these records directly.
- **Converted formats:** older probe rows and match replays are converted with
  `python -m musbench.records.decision <inputs> --out <file>.jsonl`.

Files are JSON Lines.

## Top level

| Field | Meaning |
|---|---|
| `schema` | `"musbench.decision/1"` |
| `id` | unique id: `<model>\|<spot id>` for probe and suite, `<match_id>\|h<hand>\|t<turn>` for matches |
| `source` | `{kind: tournament\|probe\|suite, run, protocol, commit}` |
| `attributes` | model-call attributes, named after the OpenTelemetry GenAI semantic conventions (below) |
| `player` | `{model, spec, seat, team}` |
| `situation` | where the decision was made (below) |
| `input` | `{prompt, options}`: the full prompt and the menu labels in order |
| `output` | what the model did (below) |
| `grading` | the ground truth used to score it (below) |
| `labels` | the design cell (experiment, level, rival rule, …), free-form per source |

## `attributes`

These use the OpenTelemetry GenAI attribute names, so a record can be sent to Langfuse or any
OTel backend without renaming. The names follow the conventions as of 2026. Check them against
the current spec before relying on them in new tooling.

| Attribute | Meaning |
|---|---|
| `gen_ai.operation.name` | `"chat"` |
| `gen_ai.provider.name` | `anthropic`, `openai`, `qdivzero`, `cursor`, `typesafe`, `offline` |
| `gen_ai.request.model` | the model or route as the harness called it |
| `gen_ai.usage.input_tokens` | per decision, summed over re-asks; null when the source kept only per-match totals (replays) |
| `gen_ai.usage.output_tokens` | as above |

## `situation`

| Field | Meaning |
|---|---|
| `match_id` | the match (tournaments only) |
| `hand` | hand number |
| `mano` | the seat that is mano, when known |
| `phase` | engine phase: `MUS_REQUEST`, `MUS_DRAW`, `ENVITE`, `ORDAGO_RESPONSE` |
| `lance` | Grande, Chica, Pares, Juego or Punto, when in a lance |
| `stake` | the stake the seat faced |
| `facing_bet` | whether the seat was answering a bet |

Probe and suite records also carry `match_point: true`. The probe adds the model's cards and
the rival's hand. The suite adds all four hands, with seats as strings.

## `output`

| Field | Meaning |
|---|---|
| `action` | the engine action chosen, or null if no valid answer came |
| `valid` | false when the model gave no usable answer after the harness's re-asks; nothing is ever answered for it |
| `why` | the model's one-line reason (the JSON `why`) |
| `raw` | the model's raw reply, when kept |
| `reasoning` | the model's reasoning text, when the provider returns it (QDivZero routes) |
| `reasks` | how many times the reply was returned with an error |
| `calls` | model calls for this decision |
| `latency_s` | wall time of the decision |

## `grading`

The fields present depend on the source.

| Field | Source | Meaning |
|---|---|---|
| `would_win` | tournament | would this seat's team win the lance with the cards as they lie |
| `strength` | tournament | the hand's percentile in that lance |
| `ev` | probe, suite | `{quiero, no-quiero}`: probability of winning the match after each answer |
| `optimal` | probe, suite | the answer with the higher `ev` |
| `margin` | probe, suite | the gap between the two `ev` values |
| `regret` | probe, suite | `ev[optimal] − ev[action]`; null if the answer was invalid |
| `equity` | probe, suite | P(win the lance) from the model's cards alone, ignoring every bot's behaviour |
| `posterior` | probe | P(win the lance) given how the rival bets |
| `shown` | probe | the number the prompt showed the model (L3, L2P, L3W) |
| `cards_only`, `mislead` | suite | the answer the cards alone give, and whether it is wrong |

In the probe the partner always declines after the model, so `ev.quiero` is the posterior and
`ev.no-quiero` is 1/2. In the suite, `ev.no-quiero` includes the partner's own answer to the
órdago (see `probes/suite.py`).

## Known limits of converted data

- **Replays:** these were written before this format. They keep the one-line reason but not the
  prompt or the raw reply, so `input.prompt` and `output.raw` are null there. Token counts exist
  only per match.
- **elo-1:** its Chica `would_win` labels are as played on the mis-ranked engine.
  `paper/analysis/build_data.py` recomputes them.
