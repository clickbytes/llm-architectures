## 4. Results

### 4.1 Slices did not gain from size

All 232 planned sessions ran, for 21.58 USD at list prices. 231 were accepted, among them all 184 on L1 and L2. The one that failed was stopped by a time limit of
the grader on a busy computer.
The rule uses the 160 of those at the small and the large size.

| Saving of slices in all tokens | Small | Large | Change in points |
|---|---|---|---|
| L1 and L2, 40 pairs | 4% (0% to 8%) | -8% (-17% to 1%) | -12 (-23 to 0) |
| L1 alone, 20 pairs | -2% (-9% to 5%) | 7% (-5% to 18%) | 9 (-7 to 25) |
| L2 alone, 20 pairs | 10% (4% to 14%) | -25% (-38% to -11%) | -34 (-50 to -18) |

![All tokens of every session on L1 and L2 by size and design. Lines and numbers are geometric means.](../analysis/size-tokens.png)

The interval of the change lies below a gain of 10 points. By the rule this speaks against an advantage of slices that grows with the
code base in a way that matters. The estimate even points the other way, with an interval that ends at zero, so a disadvantage is likely but not
established. All tables are in [pilot.md](../analysis/results/pilot.md).

The rule judges both tasks together. The rows for each task were added after the result was known, and they disagree at the large size. L2 alone
carries the verdict. The interval of the first row describes the spread between repetitions of these two tasks. It says nothing about a third task.

In 9 large sessions, 3 in layers and 6 in slices, a check of the agent ended on a time limit because the computer was busy. Without the pairs they belong to, 33
remain, the saving at the large size is -12% (-22% to -2%) and the verdict is the same.

### 4.2 What slices save in source they lose in the search

![Characters that reached the agent before its first edit, means over L1 and L2.](../analysis/size-received.png)

In the large service the agent received 6 thousand characters of source in slices and 14 thousand in layers. That is the advantage
that the hypothesis is about, and it is there. But the agent also received 24 thousand characters of file lists and search results in slices,
against 15 thousand in layers. Together both designs came to about the same, 32 and 31 thousand.

The grown area alone, without the code around it, shows the advantage undiluted: 6 thousand characters of source against 16 thousand, and
20% (8% to 31%) fewer tokens added before the first edit in 12 pairs. Even there slices saved no tokens overall, because the agent took more requests.

This part was not forecast. It describes the sessions and explains them only as far as a count can.

### 4.3 The names may matter more than the design

Slices repeat the name of a feature in its folder and its file. A path of the large service has 72 characters on average in slices and 27 in layers, and
the agent pays for each path in every list and search result, again with every later request. A reviewer recomputed the sessions with the paths
shown to the agent cut to equal length. The saving of slices at the large size then became about 5% (-3% to 12%) instead of -8%. This estimate assumes that
the agent would have done the same, and it was made after the result. If it is right, the series measured a naming convention.

### 4.4 Size itself costs more than the design

A code base 520 to 760 times as long made a session 2.5 times as expensive in layers and 2.8 times in slices. The number of requests rose from
between 5 and 6 to about 9. Of the input on the large service, about 44% is the first context of 8 thousand tokens sent again with every
request, and about half of all input is sent before the first edit.

### 4.5 Forecasts

| Forecast, committed before the sessions | Outcome |
|---|---|
| Small: slices save between -5% and 10% | Held, 4% |
| Small: most of the service is read before the first edit | Held, 56% in layers and 76% in slices, medians |
| Large: slices save between 5% and 25% | Failed, -8% |
| Large sessions use less than twice the tokens of small ones | Failed, 2.5 and 2.8 times |
| At least 90% accepted in every design and size | Held, the lowest is 51 of 52 |
| The change in tokens before the first edit appears from small to the grown area | Failed. It appears there, 20 points, and is gone at the large size |
| Tasks K1, K2, S1 and S2 show a smaller saving than L1 and L2 | Not decided, -9% against -8% at the large size in 12 pairs |
