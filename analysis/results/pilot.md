# Results of the size, tool and path series

Written by `benchmark/pilot_tables.py`. Do not edit. The method is in [I-0002](../../iterations/I-0002.md), [I-0003](../../iterations/I-0003.md) and [I-0004](../../iterations/I-0004.md).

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
