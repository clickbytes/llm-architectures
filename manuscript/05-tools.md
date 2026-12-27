## 5. Further series

### 5.1 Navigation tools

If the search uses up what slices save, a tool that finds the place could matter more than the design. We gave the agent one of two tools on the large services, with two lines of
instruction. `stockroom read` is a small command of this project. It reads the compiled service, follows the calls of one route and prints only the methods on that path. `codegraph explore` belongs to CodeGraph,
a general index of symbols, and answers a question with source text. Forecast and rule were fixed before the first of 96 sessions: L1 and L2, both designs, three arms, 8 repetitions
([I-0003](../iterations/I-0003.md)).

| Saving against sessions without a tool | `stockroom read` | `codegraph explore` |
|---|---|---|
| All tokens, 32 pairs | 41% (33% to 48%) | -9% (-23% to 2%) |
| Layers, 16 pairs | 42% (32% to 51%) | -27% (-45% to -12%) |
| Slices, 16 pairs | 40% (26% to 51%) | 6% (-14% to 21%) |
| Requests, 32 pairs | 22% (17% to 26%) | 13% (7% to 19%) |
| List price, 32 pairs | 28% (18% to 36%) | -4% (-13% to 4%) |

![All tokens of every session on the large services by tool and design. Lines and numbers are geometric means.](../analysis/tool-tokens.png)

By the rule this supports a saving by `stockroom read` and speaks against a saving by CodeGraph that matters. Both forecasts held, 20% to 45% and -15% to 10%. All 96 solutions were accepted, three of them after a
second grading because of a slow start. The saving does not come from the busy computer: without disturbed pairs it is 44% (36% to 50%). CodeGraph then stands at -18% (-35% to -3%) in 18 pairs.
Its loss lies in layers, where its first answer was about 19 thousand characters long and came mostly from other business areas. In slices it made no clear difference. The rule judges both designs together, so this split is a hint for a later series and no result.

![Characters that reached the agent before its first edit, by tool and design, means over L1 and L2.](../analysis/tool-received.png)

The first call of `stockroom read` showed the method to change in 29 of 32 sessions, within a few thousand characters. The first answer of CodeGraph showed it in none of 32 and was much longer. The agents then searched as they do without a tool, and sent
that answer again with every later request. No agent asked CodeGraph with the route alone.

The result has narrow bounds. The tasks name the route as the source writes it, which is the best case for a tool that starts from a route. Building the compiled copy took 50 seconds per session in the median and is not
counted. And no arm tested the advice to look for the exact route without a tool.

With `stockroom read` the designs differ by -2% (-22% to 15%), without a tool by 1% (-16% to 14%). These fresh sessions without a tool also repeat the large cells of the size series. Their result agrees with no saving by slices, but they do not repeat the loss of
25% on L2: here it is a saving of 5% (-22% to 23%) in 8 pairs.

### 5.2 Shorter paths

Slices repeat the name of a feature in its folder and its file. A path of a feature has 75 characters on average, and an agent receives paths in every file list and search result. We moved every feature from
`Features/AREA/FEATURE/FEATUREHandler.cs` to `Features/AREA/FEATURE.cs`, which leaves 44 characters, and changed no contents. Forecast and rule were fixed before the first of 96 sessions: L1 and L2, three cells, 16 repetitions
([I-0004](../iterations/I-0004.md)).

| Saving in all tokens, 32 pairs | L1 and L2 | L1 | L2 |
|---|---|---|---|
| Slices, short over long paths | 10% (1% to 18%) | 11% (-2% to 22%) | 10% (-4% to 21%) |
| Slices with short paths over layers | 3% (-7% to 12%) | 14% (0% to 28%) | -10% (-22% to 0%) |
| Slices with long paths over layers | -8% (-20% to 1%) | 3% (-14% to 17%) | -22% (-34% to -10%) |

![All tokens of every session on the large services for layers, slices and slices with short paths. Lines and numbers are geometric means.](../analysis/path-tokens.png)

By the rule short paths save tokens. The support is weak: without the pairs that a time limit disturbed the gain is 8% (-3% to 18%). Whether slices with short paths differ from layers stays undecided. The forecasts of 3% to 15% and -5% to 10% held.
File lists and search results before the first edit fell by 20% and not by the expected quarter.

![Characters that reached the agent before its first edit, means over L1 and L2.](../analysis/path-received.png)

The last line of the table repeats the large cells of the size series with fresh sessions and finds the same average and the same loss on L2. All 88 pairs of the three series together, which was not planned, give -6% (-13% to 0%), 4% on L1 and -18% on L2.
