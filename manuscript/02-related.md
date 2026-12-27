## 2. What was known

Input makes up most of the tokens. In agent runs on several benchmarks it accounts for 97% to 99% of all tokens [@bai2026spend].
In another study, with Mini-SWE-Agent on SWE-bench Verified, read operations took 76% of all tokens [@wang2026swepruner]. Repeated runs of the same task differ widely: the most expensive
one takes about twice the tokens of the cheapest [@bai2026spend]. Small samples therefore show large effects only.

The closest study kept the agent and the tasks fixed and varied the code [@trivedi2026cleanliness]. In six pairs of
repositories with equal architecture, cleaner code cost 7% to 8% fewer tokens at the same pass rate.
Differences per task ran from -47% to +44%. It used the same client as we do with an older model. Its authors work for a company that sells a measure of cleanliness, and knew of no earlier work with this approach.

That slices suit agents has been stated without a measurement [@ustynov2026beyond]. A web search on 27 December 2026
found opinions and no controlled comparison of slices and layers. The queries are listed in the
[record of the series](../iterations/I-0002.md). This is a negative search result, not proof that none exists.
