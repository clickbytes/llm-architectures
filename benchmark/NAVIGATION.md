# Do layers cost more steps to read?

Yes, for a reader that follows names from file to file. It needs five requests in
layers and three in slices on every one of the six cards. At the measured
[client overhead](OVERHEAD.md) these two steps outweigh all source text. A reader that opens the
whole service at once needs no extra step, and then slices save 1% to 3%. No agent
ran. This is a mechanical reader and a price list, not a forecast of agents.

## Steps before the first edit

Requests used for reading, and source tokens received, at `cc183b8` in o200k_base.

| Card | Layers, follow | Slices, follow | Layers, stop | Slices, stop |
|---|---|---|---|---|
| L1 | 5, 899 | 3, 593 | 4, 585 | 2, 172 |
| L2 | 5, 1,620 | 3, 835 | 3, 647 | 2, 414 |
| K1 | 5, 874 | 3, 582 | 4, 560 | 3, 582 |
| K2 | 5, 899 | 3, 593 | 6, 1,213 | 4, 930 |
| S1 | 5, 1,620 | 3, 835 | 5, 1,620 | 3, 835 |
| S2 | 5, 1,620 | 3, 835 | 3, 647 | 4, 873 |

* **Follow** searches for the route, opens its file, then opens in one request every
  file that declares a type named by the last step, until no name is new.
* **Stop** does the same but knows which files the reference patch edits and stops there.
  An agent does not know that. On S2 it needs one step more in slices.
* The modular monolith takes five steps to follow and ModuleApps four.

## Price of a session on L1 and L2

Thousands of tokens at 8 requests after reading, each with 300 output and 700 result tokens.

| Client | Design | Follow | Stop | Whole service at once | One `stockroom read` |
|---|---|---|---|---|---|
| Claude Code, Sonnet 5.6 | layers | 112.4 | 96.6 | 89.3 | 83.4 |
| | slices | 94.3 | 84.6 | 87.1 | 83.0 |
| | **saved by slices** | 16.1% | 12.5% | 2.5% | 0.5% |
| Codex, default | layers | 211.7 | 184.4 | 158.1 | 152.2 |
| | slices | 178.3 | 161.0 | 155.9 | 151.7 |
| | **saved by slices** | 15.8% | 12.7% | 1.4% | 0.3% |

The lead of `stockroom read` is fragile. [It leaves out](TOOLING.md) 16 of 119 edited places, 14 of
them on K2. If one is missing and costs one more step, the session becomes 4% to 8% dearer than
reading everything. Today's services are too small for the tool to matter.

Pinned Codex lies between them. The saving depends on session length more than on the
client: at 4, 5, 6, 8 and 16 working requests, following names lets slices save about
24%, 21%, 19%, 16% and 9%. So 20% needs short sessions.

**How an agent reads matters more than the design.** At 8 working requests, reading all of the
layered service at once is 20% to 25% cheaper than following names in it. That is more than
slices save under any reader at the same length.

## Larger services

Following names costs the same at any size if new features use other names. Reading everything
does not. At 8 working requests the two cost the same for these service sizes:

| | Layers | Slices |
|---|---|---|
| Claude Code, Sonnet 5.6 | 4.5k | 2.3k |
| Codex, pinned | 6.6k | 3.3k |
| Codex, default | 8.3k | 4.2k |

Today's services hold 1.4k to 2.1k tokens, below every value. An economical agent
would read all of it, and the design would hardly show. Above about 8k tokens it
would follow names in both designs, and more growth adds nothing to the difference.

## Forecasts

Registered at c5e246a in [Q-0003](../questions/Q-0003.md).

* One step more in layers on each card: **held**, two steps. For the reader that knows when to stop
  it failed on S2.
* Savings above any reading without extra steps, but below 20% at 8 requests: **held**.
* Reading all at once is cheaper than following names: **held**. Against the informed reader it
  failed for slices in Claude Code by 3% at 8 requests, and for slices in every client at 16.
* Following pays only from 5k to 20k tokens: **failed** for slices, where it pays earlier.
* `stockroom read` is cheapest by less than 10%: **held** against reading everything (2% to 8%). The
  informed reader beat it once, by 1% (slices, Claude Code, 16 requests).

## Limits

A model can guess file names from a listing and skip steps, or read one file per request and add
them. Layers were written by one author, slices by another. The route file is found by one search.
Line numbers, caching discounts and instructions about the tool are left out. `stockroom read` prints
parts of files, which an agent may not trust. The overhead includes the prompt of L1. Enlarged services
are renamed copies and were not compiled.

```sh
python -B -m benchmark.navigation --vocab "$VOCAB" --edited EDITED.json --commit cc183b8 --stockroom TOOL/stockroom.dll
python -B -m unittest benchmark.test_navigation
```

It takes about a minute. The names of edited files stay private because the tasks are active.
