# Do layers cost more steps to read?

Usually one or two more, for a reader that follows names from file to file. What slices save
then depends on how the agent reads: between 1% and 27% of a session on L1 and L2
with 8 requests after reading. Only a reader that opens one file per request passes 20% there.
No agent ran. These are mechanical readers and a price list at the measured
[client overhead](OVERHEAD.md), not a forecast of agents.

## Steps before the first edit

Requests used for reading, and source tokens received, at `cc183b8` in o200k_base.

| Card | Follow, layers | slices | Hit, layers | slices | Follow and stop, layers | slices |
|---|---|---|---|---|---|---|
| L1 | 5, 899 | 3, 593 | 4 | 3 | 4, 585 | 2, 172 |
| L2 | 5, 1,620 | 3, 835 | 4 | 3 | 3, 647 | 2, 414 |
| K1 | 5, 874 | 3, 582 | 4 | 3 | 4, 560 | 3, 582 |
| K2 | 5, 1,620 | 3, 871 | 4 | 3 | 5, 1,620 | 4, 1,014 |
| S1 | 5, 1,620 | 3, 835 | 4 | 3 | 5, 1,620 | 3, 835 |
| S2 | 5, 1,620 | 3, 835 | 4 | 3 | 3, 647 | 4, 873 |

* **Follow** searches for the route, opens its file, then opens in one request every
  file that declares a type named by the last step, until no name is new.
* **Hit** also uses the line that the search printed. In layers that line already names the
  service, so its file opens together with the endpoints. Tokens equal those of follow.
* **Single** opens the files of follow one per request: 7 to 10 in layers, 4 in slices.
* **Stop** knows which files the reference patch edits and stops there. An agent does not
  know that. On S2 it needs more steps in slices.
* The modular monolith takes 5 steps to follow and 4 with the hit line, ModuleApps 4 and 3.

The six cards are only four observations, because L2, S1 and S2 start at the same call path. One
step of the gap comes from the slices keeping the route in the handler's file.

## What slices save on L1 and L2

Percent of all session tokens. Each request after reading has 300 output and 700 result
tokens. The range covers Claude Code with Sonnet 5.6 and Codex, default and pinned.

| Reader | 4 requests | 8 requests | 16 requests | 8, knows when to stop |
|---|---|---|---|---|
| Whole service at once | 1.5 to 2.9 | 1.4 to 2.5 | 1.2 to 1.9 | |
| Hit | 14 to 16 | 10 to 11 | 6 to 7 | 5 to 6 |
| Follow | 23 to 24 | 16 | 9 | 13 |
| Single | 37 to 38 | 27 | 16 to 17 | 21 to 22 |

A reviewer recomputed these values with a separate script and token counter and got the same. The
script is not in this repository. It also tried a reader that lists the files and guesses by name (10%
to 11% at 8 requests, 2% to 3% if it knows when to stop) and one that searches a keyword and
opens every hit (10%, and nothing if it knows when to stop).

**The way of reading and the design have effects of similar size.** At 8 requests,
opening the whole service at once is 20% to 25% cheaper than following names in layers and 8% to
13% cheaper in slices. The design changes the cost of following names by 16%.

| Thousands of tokens, 8 requests | Follow | Hit | Whole | One `stockroom read` |
|---|---|---|---|---|
| Claude Code, layers | 112.4 | 105.9 | 89.3 | 83.4 |
| Claude Code, slices | 94.3 | 94.4 | 87.1 | 83.0 |
| Codex default, layers | 211.7 | 197.6 | 158.1 | 152.2 |
| Codex default, slices | 178.3 | 178.4 | 155.9 | 151.7 |

The lead of `stockroom read` is fragile. [It leaves out](TOOLING.md) 16 of 119 edited places, 14 of
them on K2. If one is missing and costs one more step, the session becomes 4% to 8% dearer than
reading everything. Today's services are too small for the tool to matter.

## Larger services

Following names costs the same at any size if new features use other names. Reading everything
does not. The two cost the same for these service sizes:

| Tokens per service | Layers, follow | Layers, hit | Slices, follow or hit |
|---|---|---|---|
| Claude Code, 8 requests | 4.5k | 3.7k | 2.3k |
| Codex pinned, 8 requests | 6.6k | 5.3k | 3.3k |
| Codex default, 8 requests | 8.3k | 6.6k | 4.2k |
| Claude Code, 16 requests | 3.1k | 2.6k | 1.6k |
| Codex default, 16 requests | 5.0k | 4.1k | 2.5k |

Each value lies above the present size of its service, 1.6k in layers and 1.4k in slices. So reading everything is the
cheapest choice, and then the design hardly shows. A larger service makes following names
the cheaper choice. Whether agents then do so is unknown. Growth beyond that point does not
raise the saving: follow stays at 16% with 8 requests, whatever the size.

## What a recorded session can show

`benchmark.reading` takes the requests before the first edit and the files printed until then from
a real session. After E000 compare them with the table of steps. About one or two requests in both
designs, with all files printed, match the reader that opens the whole service. More requests in
layers than in slices match a reader that follows names.

## Forecasts

Registered at c5e246a in [Q-0003](../questions/Q-0003.md).

* One step more in layers on each card: **held** for follow (two) and hit (one). For the reader
  that knows when to stop it failed on S2.
* Savings above any reading without extra steps, but below 20% at 8 requests: **held** for the
  registered reader. A reader that opens single files exceeds 20%.
* Reading all at once is cheaper than following names: **held**. Against the informed reader it
  failed for slices in Claude Code by 3% at 8 requests, and for slices in every client at 16.
* Following pays only from 5k to 20k tokens: **failed**. It pays earlier in slices and with
  Claude Code in both designs.
* `stockroom read` is cheapest by less than 10%: **held** against reading everything (2% to 8%). The
  informed reader beat it once, by 1% (slices, Claude Code, 16 requests).

## Limits

All readers are invented. Layers were written by one author, slices by another. The number of
requests after reading is the same in every design, though L1 edits three files in layers and one
in slices. Line numbers, caching discounts and instructions about the tool are left out.
`stockroom read` prints parts of files, which an agent may not trust. The overhead includes the prompt
of L1. Enlarged services are renamed copies and were not compiled.

The first version of this page described only follow. It said that how an agent reads matters
more than the design, which the other readers do not support, and it started K2 at the wrong route.

```sh
python -B -m benchmark.navigation --vocab "$VOCAB" --edited EDITED.json --commit cc183b8 --stockroom TOOL/stockroom.dll
python -B -m unittest benchmark.test_navigation
```

It takes about a minute with the tool and seconds without. The names of edited files stay
private because the tasks are active.
