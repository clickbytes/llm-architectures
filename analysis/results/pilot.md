# Results of all series with agents

Written by `benchmark/pilot_tables.py`. Do not edit. The method is in [I-0002](../../iterations/I-0002.md), [I-0003](../../iterations/I-0003.md), [I-0004](../../iterations/I-0004.md) and [I-0006](../../iterations/I-0006.md).

## Size series

232 sessions, 21.58 USD at list prices, 232 accepted, 1 of them graded twice because the service started too slowly the first time. Local tasks L1 and L2. Intervals of 95%.

| Measure | Pairs | Saving of slices, small | Saving of slices, large | Change in points |
|---|---|---|---|---|
| All tokens | 40 of 40 | 4% (0% to 8%) | -8% (-17% to 1%) | -12 (-23 to 0) |
| Requests | 40 of 40 | 3% (0% to 7%) | -2% (-7% to 3%) | -5 (-12 to 1) |
| Tokens added before the first edit | 40 of 40 | -2% (-10% to 5%) | -10% (-24% to 3%) | -7 (-24 to 8) |
| Output tokens | 40 of 40 | 3% (-3% to 9%) | -1% (-6% to 5%) | -4 (-11 to 4) |
| List price | 40 of 40 | 3% (-2% to 8%) | -5% (-12% to 2%) | -8 (-17 to 1) |
| Duration | 40 of 40 | -1% (-9% to 5%) | -16% (-31% to -3%) | -14 (-30 to 0) |

Change of the log ratio, tokens: -0.113, bootstrap -0.223 to 0.001, t interval -0.232 to 0.005.

By the rule: **speaks against an advantage that matters**.

Each task alone, all tokens. This table was added after the result was known:

| Task | Pairs | Saving of slices, small | Saving of slices, large | Change in points | Change of the log ratio, t interval |
|---|---|---|---|---|---|
| L1 | 20 | -2% (-9% to 5%) | 7% (-5% to 18%) | 9 (-7 to 25) | 0.09 (-0.09 to 0.28) |
| L2 | 20 | 10% (4% to 14%) | -25% (-38% to -11%) | -34 (-50 to -18) | -0.32 (-0.48 to -0.16) |

On the busy computer a check of the agent ended on a time limit in 9 sessions, all large: 3 in layers and 6 in slices. Without the pairs they belong to, 33 remain, also a look back: small 4% (-1% to 8%), large -12% (-22% to -2%), change -16 (-28 to -3) points.

The same tasks at a larger size over the small one, as factors:

| Size | Design | Sessions | Tokens | Requests | List price |
|---|---|---|---|---|---|
| area | layers | 12 | 1.38 | 1.12 | 1.28 |
| area | slices | 12 | 1.64 | 1.33 | 1.35 |
| large | layers | 40 | 2.53 | 1.57 | 1.95 |
| large | slices | 40 | 2.83 | 1.65 | 2.12 |

Median share of the small service read before the first edit, layers: 56% of 40 sessions.
Median share of the small service read before the first edit, slices: 76% of 40 sessions.

Through the middle size, the grown inventory area alone:

| Measure | Step | Pairs | Saving before | Saving after | Change in points |
|---|---|---|---|---|---|
| All tokens | small to area | 12 | 7% (1% to 12%) | -11% (-29% to 4%) | -18 (-35 to -3) |
| All tokens | area to large | 12 | -11% (-29% to 4%) | -3% (-16% to 10%) | 7 (-14 to 31) |
| Tokens added before the first edit | small to area | 12 | 0% (-13% to 13%) | 20% (8% to 31%) | 20 (5 to 34) |
| Tokens added before the first edit | area to large | 12 | 20% (8% to 31%) | -3% (-27% to 15%) | -24 (-53 to 1) |

Cards K1, K2, S1 and S2, without a verdict:

| Measure | Pairs | Saving of slices, small | Saving of slices, large | Change in points |
|---|---|---|---|---|
| All tokens | 12 of 12 | 4% (-2% to 10%) | -9% (-26% to 6%) | -12 (-33 to 6) |
| Requests | 12 of 12 | 0% (-6% to 5%) | 0% (-13% to 11%) | 0 (-16 to 15) |
| Tokens added before the first edit | 12 of 12 | 19% (14% to 23%) | -1% (-9% to 6%) | -20 (-30 to -11) |

Means per cell:

| Task | Size | Design | Accepted | Tokens | Requests | before the first edit | Files opened before it | Output tokens | USD | Seconds |
|---|---|---|---|---|---|---|---|---|---|---|
| K1 | large | layers | 3 of 3 | 182,659 | 9.0 | 7.0 | 6.7 | 5,540 | 0.144 | 145 |
| K1 | large | slices | 3 of 3 | 257,991 | 10.3 | 6.7 | 7.0 | 7,324 | 0.197 | 279 |
| K1 | small | layers | 3 of 3 | 66,191 | 5.3 | 3.0 | 10.7 | 4,835 | 0.077 | 64 |
| K1 | small | slices | 3 of 3 | 63,259 | 5.3 | 3.0 | 6.0 | 4,424 | 0.071 | 64 |
| K2 | large | layers | 3 of 3 | 291,260 | 10.7 | 7.7 | 8.7 | 12,677 | 0.257 | 131 |
| K2 | large | slices | 3 of 3 | 303,366 | 10.7 | 7.7 | 13.3 | 13,722 | 0.276 | 153 |
| K2 | small | layers | 3 of 3 | 79,762 | 5.7 | 3.3 | 12.0 | 8,318 | 0.123 | 66 |
| K2 | small | slices | 3 of 3 | 64,726 | 5.0 | 3.0 | 6.3 | 7,483 | 0.108 | 57 |
| L1 | area | layers | 6 of 6 | 95,095 | 6.5 | 4.5 | 10.0 | 3,869 | 0.081 | 36 |
| L1 | area | slices | 6 of 6 | 96,580 | 7.0 | 4.7 | 3.8 | 3,803 | 0.073 | 39 |
| L1 | large | layers | 20 of 20 | 181,842 | 9.2 | 6.6 | 3.2 | 4,560 | 0.118 | 96 |
| L1 | large | slices | 20 of 20 | 167,545 | 9.1 | 6.6 | 3.8 | 4,396 | 0.109 | 124 |
| L1 | small | layers | 20 of 20 | 64,235 | 5.5 | 3.2 | 6.6 | 3,665 | 0.061 | 37 |
| L1 | small | slices | 20 of 20 | 65,301 | 5.7 | 3.3 | 5.1 | 3,567 | 0.060 | 38 |
| L2 | area | layers | 6 of 6 | 86,432 | 6.5 | 3.5 | 5.0 | 2,861 | 0.065 | 34 |
| L2 | area | slices | 6 of 6 | 105,094 | 7.5 | 3.7 | 1.7 | 3,264 | 0.069 | 44 |
| L2 | large | layers | 20 of 20 | 143,902 | 8.3 | 5.3 | 2.0 | 3,536 | 0.095 | 117 |
| L2 | large | slices | 20 of 20 | 177,459 | 8.8 | 5.5 | 2.5 | 3,647 | 0.111 | 127 |
| L2 | small | layers | 20 of 20 | 61,727 | 5.7 | 3.0 | 3.5 | 2,718 | 0.047 | 38 |
| L2 | small | slices | 20 of 20 | 56,117 | 5.2 | 2.8 | 3.2 | 2,634 | 0.045 | 38 |
| S1 | large | layers | 3 of 3 | 182,742 | 9.3 | 7.0 | 8.3 | 7,643 | 0.168 | 220 |
| S1 | large | slices | 3 of 3 | 175,193 | 8.7 | 6.7 | 6.7 | 7,398 | 0.169 | 271 |
| S1 | small | layers | 3 of 3 | 66,070 | 5.0 | 3.0 | 11.7 | 6,979 | 0.104 | 91 |
| S1 | small | slices | 3 of 3 | 66,612 | 5.3 | 3.3 | 6.7 | 6,136 | 0.092 | 80 |
| S2 | large | layers | 3 of 3 | 212,761 | 9.7 | 7.0 | 9.0 | 7,312 | 0.164 | 190 |
| S2 | large | slices | 3 of 3 | 211,813 | 9.3 | 7.0 | 4.7 | 7,580 | 0.166 | 225 |
| S2 | small | layers | 3 of 3 | 64,501 | 5.0 | 3.0 | 11.7 | 6,308 | 0.096 | 56 |
| S2 | small | slices | 3 of 3 | 69,927 | 5.3 | 3.3 | 7.7 | 6,842 | 0.102 | 70 |

What the input consists of, means over L1 and L2. The kinds count what reached the agent before its first edit:

| Size | Design | Input tokens | first context sent again | added context sent again | share sent before the first edit | File lists, characters | Search results, characters | Source, characters | Tool output, characters | Refusals and errors, characters |
|---|---|---|---|---|---|---|---|---|---|---|
| area | layers | 87,399 | 52,918 | 34,481 | 46% | 511 | 279 | 15,593 | 0 | 727 |
| area | slices | 97,304 | 59,022 | 38,282 | 48% | 2,641 | 1,408 | 5,623 | 0 | 2,872 |
| large | layers | 158,824 | 71,646 | 87,177 | 53% | 4,264 | 10,596 | 13,603 | 0 | 2,467 |
| large | slices | 168,481 | 72,865 | 95,615 | 52% | 9,883 | 14,018 | 6,203 | 0 | 1,735 |
| small | layers | 59,789 | 45,591 | 14,198 | 46% | 438 | 148 | 4,585 | 0 | 672 |
| small | slices | 57,608 | 44,168 | 13,440 | 47% | 336 | 131 | 4,947 | 0 | 600 |

The same characters for each task alone at the large size, in thousands:

| Task | Design | Source | Search results | File lists | Refusals and errors | Together |
|---|---|---|---|---|---|---|
| L1 | layers | 16.6 | 11.3 | 4.9 | 2.7 | 35.4 |
| L1 | slices | 4.9 | 12.9 | 10.3 | 1.8 | 29.8 |
| L2 | layers | 10.6 | 9.9 | 3.7 | 2.3 | 26.5 |
| L2 | slices | 7.5 | 15.1 | 9.5 | 1.7 | 33.8 |

## Tool series, large services only

96 sessions, 9.99 USD at list prices, 96 accepted, 3 of them graded twice because the service started too slowly the first time. Saving against sessions without a tool.

| Tool | Measure | Designs | Pairs | Saving of the tool |
|---|---|---|---|---|
| `codegraph explore` | All tokens | layers and slices | 32 | -9% (-23% to 2%) |
| `codegraph explore` | All tokens | layers | 16 | -27% (-45% to -12%) |
| `codegraph explore` | All tokens | slices | 16 | 6% (-14% to 21%) |
| `codegraph explore` | Requests | layers and slices | 32 | 13% (7% to 19%) |
| `codegraph explore` | Requests | layers | 16 | 14% (7% to 21%) |
| `codegraph explore` | Requests | slices | 16 | 12% (3% to 20%) |
| `codegraph explore` | Tokens added before the first edit | layers and slices | 32 | -16% (-30% to -3%) |
| `codegraph explore` | Output tokens | layers and slices | 32 | 18% (10% to 25%) |
| `codegraph explore` | List price | layers and slices | 32 | -4% (-13% to 4%) |
| `codegraph explore` | Duration | layers and slices | 32 | 17% (-4% to 34%) |
| `stockroom read` | All tokens | layers and slices | 32 | 41% (33% to 48%) |
| `stockroom read` | All tokens | layers | 16 | 42% (32% to 51%) |
| `stockroom read` | All tokens | slices | 16 | 40% (26% to 51%) |
| `stockroom read` | Requests | layers and slices | 32 | 22% (17% to 26%) |
| `stockroom read` | Requests | layers | 16 | 27% (21% to 32%) |
| `stockroom read` | Requests | slices | 16 | 16% (7% to 24%) |
| `stockroom read` | Tokens added before the first edit | layers and slices | 32 | 75% (67% to 82%) |
| `stockroom read` | Output tokens | layers and slices | 32 | 2% (-8% to 11%) |
| `stockroom read` | List price | layers and slices | 32 | 28% (18% to 36%) |
| `stockroom read` | Duration | layers and slices | 32 | 2% (-19% to 19%) |

Each task alone, all tokens, both designs. This table was added after the result was known:

| Tool | Task | Pairs | Saving of the tool |
|---|---|---|---|
| `codegraph explore` | L1 | 16 | -2% (-23% to 14%) |
| `codegraph explore` | L2 | 16 | -17% (-33% to -3%) |
| `stockroom read` | L1 | 16 | 49% (39% to 57%) |
| `stockroom read` | L2 | 16 | 33% (18% to 44%) |

On the busy computer a check of the agent ended on a time limit in some sessions: no tool 11, `stockroom read` 6, `codegraph explore` 4. Saving without the pairs they belong to, also a look back: `codegraph explore` -18% (-35% to -3%) in 18 pairs, `stockroom read` 44% (36% to 50%) in 17 pairs.

Saving of slices over layers within each arm:

| Tool | Pairs | No tool | With the tool | Change in points |
|---|---|---|---|---|
| `codegraph explore` | 16 | 1% (-16% to 14%) | 26% (14% to 37%) | 26 (6 to 45) |
| `stockroom read` | 16 | 1% (-16% to 14%) | -2% (-22% to 15%) | -3 (-26 to 18) |

Calls of the tool per session, median and range: `codegraph explore` 3 (2 to 5), `stockroom read` 2 (1 to 7).

Means per cell:

| Task | Tool | Design | Accepted | Tokens | Requests | before the first edit | Files opened before it | Output tokens | USD | Seconds |
|---|---|---|---|---|---|---|---|---|---|---|
| L1 | `codegraph explore` | layers | 8 of 8 | 246,910 | 8.9 | 5.5 | 1.8 | 4,532 | 0.144 | 166 |
| L1 | `codegraph explore` | slices | 8 of 8 | 168,685 | 7.9 | 4.2 | 0.6 | 3,894 | 0.106 | 257 |
| L1 | no tool | layers | 8 of 8 | 200,496 | 10.1 | 6.6 | 3.1 | 5,252 | 0.127 | 287 |
| L1 | no tool | slices | 8 of 8 | 209,549 | 10.2 | 6.9 | 3.9 | 5,274 | 0.127 | 276 |
| L1 | `stockroom read` | layers | 8 of 8 | 118,500 | 7.4 | 2.6 | 0.4 | 4,783 | 0.089 | 216 |
| L1 | `stockroom read` | slices | 8 of 8 | 99,597 | 7.1 | 2.8 | 0.5 | 4,850 | 0.084 | 254 |
| L2 | `codegraph explore` | layers | 8 of 8 | 197,818 | 7.6 | 2.8 | 0.0 | 3,338 | 0.125 | 218 |
| L2 | `codegraph explore` | slices | 8 of 8 | 162,941 | 7.8 | 4.1 | 0.4 | 2,734 | 0.093 | 159 |
| L2 | no tool | layers | 8 of 8 | 156,235 | 9.1 | 5.5 | 1.5 | 3,801 | 0.096 | 170 |
| L2 | no tool | slices | 8 of 8 | 149,972 | 7.8 | 4.6 | 1.6 | 3,399 | 0.100 | 184 |
| L2 | `stockroom read` | layers | 8 of 8 | 95,562 | 6.9 | 3.4 | 0.8 | 3,929 | 0.079 | 213 |
| L2 | `stockroom read` | slices | 8 of 8 | 116,045 | 7.9 | 2.8 | 0.2 | 3,662 | 0.078 | 245 |

What the input consists of, means over L1 and L2:

| Tool | Design | Input tokens | first context sent again | added context sent again | share sent before the first edit | File lists, characters | Search results, characters | Source, characters | Tool output, characters | Refusals and errors, characters |
|---|---|---|---|---|---|---|---|---|---|---|
| `codegraph explore` | layers | 218,429 | 67,593 | 150,836 | 36% | 172 | 2,408 | 4,104 | 37,315 | 5,384 |
| `codegraph explore` | slices | 162,499 | 64,002 | 98,497 | 41% | 4 | 1,446 | 2,610 | 23,966 | 5,287 |
| no tool | layers | 173,839 | 78,391 | 95,448 | 49% | 3,543 | 6,989 | 13,880 | 0 | 3,127 |
| no tool | slices | 175,424 | 73,307 | 102,118 | 49% | 6,318 | 14,332 | 7,566 | 0 | 2,806 |
| `stockroom read` | layers | 102,675 | 58,338 | 44,337 | 31% | 7 | 3,374 | 1,011 | 3,773 | 2,808 |
| `stockroom read` | slices | 103,565 | 61,406 | 42,159 | 27% | 1,766 | 2,225 | 668 | 2,740 | 425 |

## Path series, large services only

96 sessions, 10.28 USD at list prices, 96 accepted. All tokens, intervals of 95%.

| Comparison | Tasks | Pairs | Saving |
|---|---|---|---|
| slices, short paths over slices | L1 and L2 | 32 | 10% (1% to 18%) |
| slices, short paths over slices | L1 | 16 | 11% (-2% to 22%) |
| slices, short paths over slices | L2 | 16 | 10% (-4% to 21%) |
| slices, short paths over layers | L1 and L2 | 32 | 3% (-7% to 12%) |
| slices, short paths over layers | L1 | 16 | 14% (0% to 28%) |
| slices, short paths over layers | L2 | 16 | -10% (-22% to 0%) |
| slices over layers | L1 and L2 | 32 | -8% (-20% to 1%) |
| slices over layers | L1 | 16 | 3% (-14% to 17%) |
| slices over layers | L2 | 16 | -22% (-34% to -10%) |

By the rule, short over long paths: **supports that it saves tokens**. Short paths over layers: **inconclusive**.

Without pairs in which a check of the agent ended on a time limit, short over long paths: 8% (-3% to 18%) in 22 pairs.

Short over long paths in other measures:

| Measure | Pairs | Saving |
|---|---|---|
| Requests | 32 | 1% (-5% to 7%) |
| Tokens added before the first edit | 32 | 14% (2% to 25%) |
| Output tokens | 32 | 8% (0% to 14%) |
| List price | 32 | 12% (5% to 19%) |
| Duration | 32 | 11% (-6% to 25%) |

Means per cell:

| Task | Size | Design | Accepted | Tokens | Requests | before the first edit | Files opened before it | Output tokens | USD | Seconds |
|---|---|---|---|---|---|---|---|---|---|---|
| L1 | large | layers | 16 of 16 | 183,066 | 9.3 | 6.8 | 3.2 | 4,472 | 0.118 | 124 |
| L1 | large | slices, short paths | 16 of 16 | 156,857 | 8.9 | 6.2 | 3.3 | 4,165 | 0.100 | 147 |
| L1 | large | slices | 16 of 16 | 175,412 | 8.8 | 6.1 | 3.7 | 4,659 | 0.119 | 175 |
| L2 | large | layers | 16 of 16 | 145,123 | 8.5 | 5.5 | 2.3 | 3,505 | 0.093 | 104 |
| L2 | large | slices, short paths | 16 of 16 | 161,552 | 8.8 | 5.2 | 1.8 | 3,671 | 0.102 | 152 |
| L2 | large | slices | 16 of 16 | 178,923 | 9.1 | 5.4 | 2.1 | 3,813 | 0.111 | 166 |

What the input consists of, means over L1 and L2:

| Size | Design | Input tokens | first context sent again | added context sent again | share sent before the first edit | File lists, characters | Search results, characters | Source, characters | Tool output, characters | Refusals and errors, characters |
|---|---|---|---|---|---|---|---|---|---|---|
| large | layers | 160,106 | 72,532 | 87,574 | 54% | 3,832 | 8,911 | 17,111 | 0 | 2,118 |
| large | slices, short paths | 155,286 | 72,019 | 83,268 | 51% | 5,647 | 12,710 | 6,055 | 0 | 1,298 |
| large | slices | 172,932 | 72,782 | 100,150 | 48% | 8,448 | 14,558 | 6,301 | 0 | 2,229 |

## Slices over layers in the large service, the first three series together

All sessions without a tool and with the usual paths, all tokens. This was not planned before the results.

| Tasks | Pairs | Saving |
|---|---|---|
| L1 and L2 | 88 | -6% (-13% to 0%) |
| L1 | 44 | 4% (-5% to 12%) |
| L2 | 44 | -18% (-27% to -8%) |

## Varied tasks, large services only, I-0006

48 sessions with claude-sonnet-5-6 in client 2.1.358, 5.10 USD at list prices, 48 accepted. Saving of slices over layers, the task as the unit, t intervals of 95%.

| Tasks | Number | Cheaper in slices | Saving in all tokens | Accepted in layers | Accepted in slices |
|---|---|---|---|---|---|
| Local | 18 | 11 | 1% (-16% to 15%) | 18 of 18 | 18 of 18 |
| Spread over features | 6 | 4 | 3% (-23% to 23%) | 6 of 6 | 6 of 6 |

By the rule, local tasks: **inconclusive**.

Without the new reports, a look back: 10% (-4% to 22%) over 14 local tasks. Only their cards name an address.

Slices over layers cost 0.98 times as much on spread tasks as on local ones (0.76 to 1.27).

Local tasks in other measures:

| Measure | Tasks | Saving |
|---|---|---|
| Requests | 18 | -2% (-12% to 8%) |
| Tokens added before the first edit | 18 | 10% (-5% to 23%) |
| Output tokens | 18 | -2% (-10% to 5%) |
| List price | 18 | 2% (-8% to 11%) |
| Duration | 18 | -28% (-44% to -14%) |

Characters that reached the agent before its first edit, means per session:

| Tasks | Design | Source | Search results | File lists | Refusals and errors |
|---|---|---|---|---|---|
| Local | layers | 22,310 | 8,419 | 2,996 | 1,927 |
| Local | slices | 12,131 | 9,018 | 5,594 | 1,561 |
| Spread over features | layers | 27,792 | 6,315 | 3,212 | 2,297 |
| Spread over features | slices | 19,264 | 8,568 | 4,276 | 2,400 |

Every task:

| Task | Kind | Saving | Accepted in layers | Accepted in slices |
|---|---|---|---|---|
| V01 | new small report | 5% | 1 of 1 | 1 of 1 |
| V02 | closed parent | 24% | 1 of 1 | 1 of 1 |
| V03 | lower limit of a field | 1% | 1 of 1 | 1 of 1 |
| V04 | lower limit of a field | -26% | 1 of 1 | 1 of 1 |
| V05 | at most three open | 1% | 1 of 1 | 1 of 1 |
| V06 | new small report | -43% | 1 of 1 | 1 of 1 |
| V07 | closed parent | 49% | 1 of 1 | 1 of 1 |
| V08 | new small report | -34% | 1 of 1 | 1 of 1 |
| V09 | at most three open | 33% | 1 of 1 | 1 of 1 |
| V10 | changes in the history | 5% | 1 of 1 | 1 of 1 |
| V11 | closed parent | -7% | 1 of 1 | 1 of 1 |
| V12 | step from one more state | 7% | 1 of 1 | 1 of 1 |
| V13 | new small report | -110% | 1 of 1 | 1 of 1 |
| V14 | lower limit of a field | 0% | 1 of 1 | 1 of 1 |
| V15 | changes only in the first state | -36% | 1 of 1 | 1 of 1 |
| V16 | step from one more state | 3% | 1 of 1 | 1 of 1 |
| V17 | changes in the history | 22% | 1 of 1 | 1 of 1 |
| V18 | changes only in the first state | -20% | 1 of 1 | 1 of 1 |
| V19 | at most three open | 33% | 1 of 1 | 1 of 1 |
| V20 | step from one more state | 11% | 1 of 1 | 1 of 1 |
| V21 | field in every short form | 19% | 1 of 1 | 1 of 1 |
| V22 | step from one more state | -20% | 1 of 1 | 1 of 1 |
| V23 | lower limit of a field | 1% | 1 of 1 | 1 of 1 |
| V24 | field in every short form | 15% | 1 of 1 | 1 of 1 |
