# Do CodeGraph, RTK and the project's command print less than they replace?

CodeGraph 1.6.7 prints less than the whole service already today. Against a reader
who searches for the exact route and opens the files behind it, its advantage is
small, shows fewer of the needed files and fades as the code grows. RTK 1.4.0 has
almost nothing left to remove from the pilot's test report. The project's own `read`
prints about half of what that reader sees, but misses a third of the edited places
on the very cards it was tuned on. No agent ran. These are tokens printed once, not
tokens used. This is the offline half of [Q-0004](../questions/Q-0004.md).

## CodeGraph today

Means over the six cards in o200k_base, commit `cc183b8`. Queries follow a fixed
rule: the card's title and first sentence, or its route. K2 names no route, so
the closest route of the common instructions stands in.

| Design | Whole service | Files a patch edits | Guided reader | `explore`, title / route | Edited files it shows in full |
|---|---|---|---|---|---|
| layered | 1,648 | 587 | 1,376 | 1,119 / 1,234 | 10 / 15 of 19 |
| vertical-slice | 1,367 | 422 | 758 | 1,126 / 889 | 8 / 7 of 12 |
| modular-monolith | 1,416 | 473 | 1,071 | 1,022 / 893 | 11 / 11 of 19 |
| moduleapps | 2,108 | 692 | 1,147 | 1,137 / 937 | 9 / 8 of 19 |

The guided reader searches `*.cs` for the first segment of the route, opens the
file with the matching route, then every file that declares a type named there
or reached from there. It opens 64 of the 69 edited files. It is mechanical and
reads more than a person would. `explore` is shorter on 17 of 24 route queries. Add
the edited files that each one missed, and it costs at least as much on 53 of 72
queries, counting a third kind that pastes the whole card. It does not recognize
the routes of ModuleApps, where one route query returns no source.

Telling an agent about the tool costs 32 tokens for two lines, 763 for `--help`
and 1,983 for the MCP tool with its server text. The last exceeds three of the
four services and is part of every request.

## The project's own command

[`stockroom read`](../implementations/cli/README.md) compiles the service and prints the
methods, records and constants on the path of one route. `startup` adds schema and
registration. Same commit, cards and counts. It got each route as the source writes it.

| Mean over six cards | layered | vertical-slice | modular-monolith | moduleapps |
|---|---|---|---|---|
| Guided reader | 1,376 | 758 | 1,071 | 1,147 |
| `explore`, route | 1,234 | 889 | 893 | 937 |
| `read` | 650 | 460 | 485 | 532 |
| `read` and `startup` | 974 | 881 | 804 | 1,212 |
| **Edited places shown** | of 35 | of 26 | of 28 | of 30 |
| Guided reader | 35 | 23 | 26 | 27 |
| `explore`, route | 25 | 17 | 16 | 11 |
| `read` | 25 | 18 | 19 | 18 |
| `read` and `startup` | 30 | 23 | 25 | 25 |
| **Tokens with every file that lacks a place** | | | | |
| Guided reader | 1,376 | 789 | 1,089 | 1,185 |
| `explore`, route | 1,385 | 1,042 | 1,070 | 1,375 |
| `read` | 863 | 612 | 650 | 814 |
| `read` and `startup` | 1,082 | 922 | 840 | 1,377 |

An edited place is one run of lines that the reference patch changes. It counts as shown
when all its lines are printed, or for an insertion one line next to it. Asking for both
neighbours lowers `read` from 80 to 70 of 119 and `read` with `startup` from 103 to 99.
The others print whole files and do not change. The last block assumes that the
agent knows which files are missing, which flatters whatever prints little.

Telling an agent costs 38 tokens for two lines and 160 for `--help`. What speaks against it:

* **It was tuned on these cards.** Its author knew them and added `startup` after seeing which
  places were missing. The coverage is no forecast for other tasks.
* **It shows no edited file in full**, 0 of 69, and 5 with `startup`. By the rule used for CodeGraph
  above, which adds every such file, it beats the guided reader on 13 of 24 cards, not 21.
  Nothing marks the lines it leaves out.
* **`startup` does not pay as a habit.** It costs 320 to 681 tokens for 23 more places. Opening the
  files that `read` missed is cheaper in all four designs. In two of them both calls together
  print more than the guided reader, which shows as much or more.
* **One route is not one task.** 14 of the 16 places still missing belong to K2, mostly because
  it also changes what `GET /history` returns.
* **It needs the exact route.** The task text writes `{id}` for K2 where the source has `{id:long}`,
  and the route of S2 does not exist yet. Both fail in every design. The error lists the known
  routes in 50 to 52 tokens, at the price of a request. Searching for the route prints 62 to 86.
* **It needs code that compiles.** After a typing error in an unrelated method it printed only
  the compiler's message. `explore` still answered.
* **It has seen one code base.** It demands a `Stockroom.csproj`. The enlarged copies do not
  compile, so its growth is unmeasured. Following calls, it should not grow with
  unrelated features, but nothing here shows that.

## CodeGraph on larger services

The inventory is repeated with other names. "Overlapping" copies keep words such as
history and reservations (`/rooms/history`), "distinct" ones replace them. Ranges
cover the four design means. Real growth is less regular than this, and the
copies were not compiled.

| Copies, names | Whole service | Guided, loose search | Guided, quoted route | `explore`, route | Edited files shown |
|---|---|---|---|---|---|
| 1 | 1.4k to 2.1k | 758 to 1,376 | same | 889 to 1,234 | 41 of 69 |
| 4, overlapping | 5.2k to 8.2k | 1,063 to 1,791 | 758 to 1,544 | 853 to 1,522 | 15 |
| 16, overlapping | 20k to 33k | 2,213 to 4,727 | 758 to 3,476 | 710 to 2,882 | 13 |
| 64, overlapping | 82k to 131k | 5,639 to 16,441 | 758 to 11,182 | 1,112 to 2,117 | 8 |
| 4, distinct | 5.1k to 8.2k | 758 to 1,538 | same | 940 to 1,511 | 36 |
| 16, distinct | 20k to 33k | 758 to 3,446 | same | 1,008 to 2,407 | 36 |
| 64, distinct | 81k to 131k | 758 to 11,056 | same | 1,398 to 2,002 | 40 |

* **Against all files** the crossing lies below today's size. `explore` is shorter
  on 67 of 72 queries now and on all from four copies up.
* **Against a loose search** route queries are shorter on 14 of 24 cards at four overlapping
  copies and on all 24 at 16, because the hit list grows. A quote before the route
  removes that growth. Then title and route queries are shorter on at most 1 of 18 cards at 64
  copies outside the modular monolith, whose single `Program.cs` this growth inflates.
* **Shorter is not better.** With overlapping names it shows other features' files.
* **Exact names work.** Asked for the request type or service class, `explore` prints
  the same 120 to 424 tokens at every size. A whole-word search for that name prints
  78 to 188 (design means). Finding the name takes a request of its own.

## RTK

Saved logs, o200k_base. A star marks output that lost the result or a fact needed for a fix.

| Text | Raw | `rtk err` | `rtk test` | `rtk log` |
|---|---|---|---|---|
| Publish passed | 247 | 240 | 249 | 159 |
| Raw probe passed, with server log | 7,974 | 10 | 90 | 79* |
| `stockroom-test` passed | 14 | 10 | 14 | 14 |
| `stockroom-test`, build error (synthetic line) | 241 | 264 | 241 | 165* |
| `stockroom-test`, probe failed | 206 | 236 | 107 | 101* |
| `stockroom-test`, server exception | 497 | 514 | 159* | 134 |

The test command already drops routine server output, which was the large part.
The RTK hook leaves `stockroom-test` and `dotnet publish` unchanged. Its `dotnet build`
filter cuts the publish log to 102, but reports a passed run as "fail" when fed by
a stand-in that prints the log. `git diff` falls from 1,984 to 1,666 and `git status` from
264 to 145 with nothing lost. Reading C# files and searching save nothing, until
a search exceeds 200 hits: then 170 of 320 lines disappear.

## Price of one more request

With T requests, overhead H, output o and other results l per request, source S
and instructions g, the [scale model](SCALE.md) gives the saving that pays for one
extra request: D = (H + o + S + (T + 1)g) / T + o + l. A request avoided earns the same.
For T = 20 and S = 1,648, from no other history to o = 300 and l = 700:

| H (assumed) | No instructions | Two lines | MCP text |
|---|---|---|---|
| 5,000 | 332 to 1,347 | 366 to 1,381 | 2,415 to 3,430 |
| 10,000 | 582 to 1,597 | 616 to 1,631 | 2,665 to 3,680 |
| 20,000 | 1,082 to 2,097 | 1,116 to 2,131 | 3,165 to 4,180 |

Today `explore` prints 241 to 1,171 tokens less than the whole service (design means).
That repays the MCP text at no H shown. `read` prints 907 to 1,576 less than the whole
service, but only 298 to 726 less than the guided reader, so one extra request can cost more
than it saves. Whether either tool adds or avoids requests is unmeasured.

## Forecasts of Q-0004

* CodeGraph prints at least the whole service today: **failed** (5 of 72 queries).
  With the MCP text added it holds on 71 of 72.
* It becomes shorter only on enlarged services: **failed**, it is shorter now.
* RTK removes at least half of a build and test log: **failed** for the publish log
  and the test report, held only for the raw server log.
* Its gain stays below 500 tokens per successful run: **held** for what agents see
  (4 of 14 tokens), failed for the raw log (7,964).
* `read` prints less than half of the service for the route of each card: **held** on 24 of
  24, with 19% to 47%. With `startup` it holds on 4.
* On L1 and L2 the gap between layers and slices shrinks from 55% to below 25%: **failed**,
  narrowly, at 26%, on the code of that forecast (`6aa28c8`) and today. The files themselves
  now differ by 32%, because the layered service was reworked in between.

The forecasts on describing all features and on scaffolding are not judged here.

## Limits

One service, one author, six cards, and edited files from one reference patch each.
"In full" ignores useful excerpts. CodeGraph prints line numbers, `read` and source counts do not.
Numbered, the services hold 1,555 to 2,416 tokens and one query exceeds its service.
In cl100k_base the same five queries exceed theirs. Logs come from Windows. An agent
may ask better questions, ask twice or ignore the tool. Only a tool series can show a saving.
The command changed after this comparison, in 7f129a2 and 02558d4. For the four services `read` prints
the same source per route, but each file now has its line ranges in the header. That adds 33 to 83
tokens per route, 7% to 14%, so the counts above are too low for the present version.

## Reproduction

```sh
python -B -m benchmark.tooling --work DIR --vocab "$VOCAB" --commit cc183b8 --source 1648 \
  --logs LOGS --edited EDITED.json
python -B -m unittest benchmark.test_tooling
```

For the project's command, publish it and repeat this for every design, with one build
directory each. `STOCKROOM_RESTORE` names the package sources that moduleapps needs.

```sh
STOCKROOM_BUILD=BUILD/$DESIGN python -B -m benchmark.tooling --work DIR --vocab "$VOCAB" \
  --commit cc183b8 --designs $DESIGN --copies 1 --parts tools instructions \
  --stockroom TOOL/stockroom.dll --edited EDITED.json
```

A full run takes about four minutes. Repeated runs gave equal rows. A separate
JavaScript counter with Unicode classes matched on ten sample outputs in both encodings.
`--parts` and `--copies 1` shorten a run. The edited files and places stay private because the
tasks are active. Without `--edited` those columns are absent. Add a tool with
`--tool 'NAME=["program", "show", "{route}"]' --only NAME`. It runs in the directory of the copy.
`{query}` takes every query in turn. `{endpoint}` is the route as the source writes it.
`{symbol}`, `{copy}` and `{design}` also work, and `"&&"` joins two commands.
