## 4. Results

### 4.1 No overall gain from size, and two tasks that disagree

All 232 planned sessions ran, for 21.58 USD at list prices, and all solutions were accepted. One of them needed a second grading, because the service started too slowly on a busy computer during the first. The rule
uses the 160 sessions on L1 and L2 at the small and the large size.

| Saving of slices | Small | Large | Change in points |
|---|---|---|---|
| All tokens, L1 and L2, 40 pairs | 4% (0% to 8%) | -8% (-17% to 1%) | -12 (-23 to 0) |
| L1 alone, 20 pairs | -2% (-9% to 5%) | 7% (-5% to 18%) | 9 (-7 to 25) |
| L2 alone, 20 pairs | 10% (4% to 14%) | -25% (-38% to -11%) | -34 (-50 to -18) |
| List price, L1 and L2 | 3% (-2% to 8%) | -5% (-12% to 2%) | -8 (-17 to 1) |

Negative values mean that slices used more.

![All tokens of every session on L1 and L2 by size and design. Lines and numbers are geometric means.](../analysis/size-tokens.png)

The interval of the change lies below a gain of 10 points. By the rule this speaks against an advantage of slices that grows with the
code base in a way that matters. The estimate points the other way, but its interval just reaches zero. At both sizes the interval excludes the saving of 20% that the hypothesis of the project
names, for these two tasks together. All tables are in [pilot.md](../analysis/results/pilot.md).

The rule judges both tasks together. The rows for each task were added after the result was known. L2 alone carries the verdict, and L1 is undecided. The intervals describe
the spread between repetitions of these two tasks. They say nothing about a third task.

In 9 large sessions, 3 in layers and 6 in slices, a test run started by the agent timed out because the computer was busy. Without the pairs they belong to, 33
remain, the saving at the large size is -12% (-22% to -2%) and the verdict is the same.

### 4.2 Slices saved source and received more search output

![Characters that reached the agent before its first edit, means over L1 and L2.](../analysis/size-received.png)

What the agent received before its first edit on the large service, in thousand characters:

| Task | Design | Source | Search results and file lists | Refusals and errors | Together |
|---|---|---|---|---|---|
| L1 | layers | 16.6 | 16.1 | 2.7 | 35.4 |
| L1 | slices | 4.9 | 23.2 | 1.8 | 29.8 |
| L2 | layers | 10.6 | 13.6 | 2.3 | 26.5 |
| L2 | slices | 7.5 | 24.6 | 1.7 | 33.8 |

Less source is the advantage that the hypothesis is about, and it is there in both tasks. On L1 it outweighs the longer lists and search results of slices. On L2 it does not. That matches the direction of the
token counts. The number of requests before the first edit was the same in both designs, 3.1 at the small and 6.0 at the large size. So layers did not
force the agent into extra steps, which was the other reason to expect a gain.

In the grown area alone the agent received 6 thousand characters of source in slices and 16 thousand in layers, and 20% (8% to 31%) fewer tokens were added before the first edit in 12 pairs. Over whole sessions slices
still used 11% more there (4% fewer to 29% more), with 7.3 requests against 6.5. We did not find out why.

The split by kind of text was not forecast. A review before the first session had warned that broad searches return more text in slices. The counts describe the sessions and do not prove a cause.

### 4.3 Names are a rival explanation

Slices repeat the name of a feature in its folder and its file. Over all files of the large service a path has 72 characters in slices and 27 in layers. The paths shown to the
agent had 48 to 54 and 28. The agent receives them in every list and search result and sends them again with every later request. A second model estimated from the private recordings that paths of equal
length would turn the -8% into about 5% (-3% to 12%), and that dropping only the repeated name would give -1%. This assumes that the agent would have done the same, it was made after the
result, and no published script repeats it. A separate series tests it with sessions ([I-0004](../iterations/I-0004.md)).

### 4.4 Size raises tokens more than the design does

A session on the large service used 2.5 times as many tokens in layers and 2.8 times as many in slices as on the small one. At list prices it cost 2.0 and 2.1 times as much, because most of the extra tokens are repeated
input. The larger inventory alone accounts for a factor of 1.4 in layers and 1.6 in slices, in 12 sessions each. The number of requests rose from between 5 and 6 to about 9. Of the input on the large service, about 44%
is the first context of 8 thousand tokens sent again with every request, and about half of all input is sent before the first edit.

### 4.5 Forecasts

| Forecast, committed before the sessions | Outcome |
|---|---|
| Small: slices save between -5% and 10% | Held, 4% |
| Small: most of the service is read before the first edit | Held, 56% in layers and 76% in slices, medians |
| Large: slices save between 5% and 25% | Failed, -8% |
| Large sessions use less than twice the tokens of small ones | Failed, 2.5 and 2.8 times. Calibration had already made this likely, and the forecast stayed as written. |
| At least 90% accepted in every design and size | Held, all accepted |
| Most of the change in tokens before the first edit appears from small to the grown area | Failed. Slices gained 20 points from small to the grown area and lost 24 from there to the large size |
| Tasks K1, K2, S1 and S2 show a smaller saving than L1 and L2 | Not decided, -9% against -8% at the large size in 12 pairs |
