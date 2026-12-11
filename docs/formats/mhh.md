# MHH: Mus Hand History, version 1 (`mhh/1`)

A plain, versioned record of one hand of mus. Any program can replay it without this codebase.
It is modelled on the Poker Hand History format (PHH) for poker. As far as we know there is no
standard for mus. Writer and validator: `src/musbench/records/mhh.py`. Converted from the
benchmark's match replays (`mus-replay/1`) with `mhh.from_replay`.

One JSON object per hand. Files are JSON Lines, one hand per line.

## Fields

| Field | Type | Meaning |
|---|---|---|
| `format` | `"mhh/1"` | this spec |
| `match_id` | string | the match the hand belongs to |
| `hand` | int | hand number in the match, from 1 |
| `protocol` | string | the harness protocol it was played under (`v3-menu`, `v4-menu`, `v5-vacas`, …) |
| `variant` | object or null | rule flags in force (below); null if the protocol is unknown |
| `seats` | list | `{seat, team, player, name}` for seats 0–3; seats 0+2 are team A, 1+3 team B |
| `mano` | int | the seat that is mano this hand (speaks first; wins ties) |
| `score_before` | object | `{piedras: [A, B], vacas: [A, B]}` at the start of the hand |
| `dealt` | object | seat → four card codes, as dealt |
| `actions` | list of strings | every action in order (below) |
| `shown` | object | seat → the cards at the end of the hand (after any draw) |
| `lances` | object | lance → `"A"`, `"B"` or null: who took the lance's points as played (a declined bet goes to the bettor) |
| `truth` | object | lance → who holds the better jugada with the cards as they lie |
| `locked_envites` | list | accepted bets settled at the showdown: `[lance, stake, holder seat]` |
| `ordago_caller` | int or null | the seat whose órdago decided the hand, if any |
| `payoff` | `[A, B]` | piedras won by each team in this hand |
| `score_after` | object | `{piedras, vacas}` after the hand |

### Variant flags

| Flag | Meaning |
|---|---|
| `tres_is_rey` | the tres counts as a rey (and the dos does not count as an as) |
| `as_dos_pair` | whether as + dos make a pair (false here) |
| `la_real` | 31 made of three sietes and a sota beats any other 31 |
| `perete` | a 4-5-6-7 hand may be exchanged for a fresh one |
| `vaca` | piedras per vaca (40) |
| `accepted_lance_ordago` | an accepted órdago in a lance is decided by that lance alone |
| `match` | match length when it is not a fixed number of hands (`v5-vacas`: first to 2 vacas) |

## Card codes

Each card is a rank code followed by a suit code.

| Rank | Code | | Suit | Code |
|---|---|---|---|---|
| as | `1` | | oros | `o` |
| dos | `2` | | copas | `c` |
| tres | `3` | | espadas | `e` |
| cuatro–siete | `4`–`7` | | bastos | `b` |
| sota | `S` | | | |
| caballo | `C` | | | |
| rey | `R` | | | |

For example, `Ro` is the rey de oros and `1e` is the as de espadas.

## Actions

Each action is `s<seat> <verb> [arguments]`.

| Phase | Actions |
|---|---|
| Mus request | `s1 mus`, `s1 no` (no hay mus: nobody changes cards), `s1 perete`, `s1 ordago` (a pre-draw órdago, if the mano calls it) |
| Mus draw | `s1 discard 5e 2c`, then `s1 draw Ce Rb` (the cards received) |
| Declarations | `s1 Pares tengo`, `s1 Juego no-tengo`; these are forced by the cards and truthful |
| Betting | `s1 Grande paso`, `s1 Grande envido 2`, `s2 Grande y-yo 4`, `s1 Grande reenvido 8`, `s2 Grande quiero`, `s2 Grande no-quiero`, `s1 Grande ordago` |

Notes:
- The number after `envido`, `y-yo` and `reenvido` is the new total stake. The ladder is
  envido 2, y-yo +2, reenvido ×2.
- A `paso` while facing a bet folds that seat, exactly like `no-quiero`. A bet is declined only
  when every seat of the other team has folded. An órdago is accepted by a single `quiero` from
  either seat of the team that faces it.
- The lance name is `Punto` instead of `Juego` when nobody has juego.

## Example

Hand 2 of an elo-2 match, abridged:

```json
{"format": "mhh/1", "hand": 2, "mano": 1, "protocol": "v4-menu",
 "score_before": {"piedras": [1, 9], "vacas": [0, 0]},
 "dealt": {"0": ["5e","2c","3o","Rb"], "1": ["2e","6e","3b","3c"],
           "2": ["1o","4b","Ce","Co"], "3": ["So","6c","5o","Sb"]},
 "actions": ["s1 no", "s1 Grande envido 2", "s2 Grande no-quiero", "s3 Grande paso",
             "s0 Grande no-quiero", "s1 Chica paso", "...", "s1 Pares tengo", "...",
             "s1 Pares envido 2", "s2 Pares no-quiero", "s3 Pares paso", "s0 Pares quiero",
             "s1 Juego no-tengo", "s2 Juego no-tengo", "s3 Juego tengo", "s0 Juego no-tengo"],
 "lances": {"Grande": "B", "Chica": "A", "Pares": "B", "Juego": "B"},
 "payoff": [1, 9], "score_after": {"piedras": [2, 18], "vacas": [0, 0]}}
```

## Known limits of the converted data

- `v3-menu` (elo-1) was played on an engine that ranked rey and tres as middling Chica cards.
  For those hands, `truth.Chica` is as the engine judged it then. `paper/analysis/build_data.py`
  recomputes it.
- Hands a match stopped inside (provider failure, no valid answer) are left out.
