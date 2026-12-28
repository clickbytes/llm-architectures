## 3. Method

### 3.1 The code

The service is Stockroom, an HTTP service in C# on .NET 10 with a SQLite database. It has five routes for stock, reservations and
their history. Two designs of it offer the same routes and the same behavior. In *layers* an operation runs from an endpoint file through a service file to a repository file.
The endpoint file holds all routes of a business area, the other two hold all operations of one entity. In *slices* each feature has one file with its request, handler, SQL
and route. The rules for both were fixed before the large code was written ([LARGE.md](../benchmark/LARGE.md)).
Placement brings other differences along. Paths are longer in slices, the large slices have 19% more lines because each handler repeats its opening and the reading of rows, and a few
SQL statements are sent in another way.

| Size | Layers | Slices |
|---|---|---|
| small | 194 lines, 12 files | 159 lines, 7 files |
| grown area | 912 lines, 16 files | 1,062 lines, 47 files |
| large | 101,396 lines, 1,171 files | 120,584 lines, 4,440 files |

Lines and files of C#, without the project file.

The large service adds 63 business areas around the same inventory, and the inventory itself grows by the same rule from
5 to 42 routes. One specification produces both designs. They answered 37,946 scripted requests alike. The middle size holds the
grown inventory alone. It shows what longer files do without thousands of other files around them.

### 3.2 The tasks

The [task cards](../benchmark/tasks.md) hold the full wording. The main tasks touch one feature. L1 adds a filter to the history route. L2 limits the size of a reservation. Four further cards, K1 and K2 across
features and S1 and S2 with new logic, ran less often and are reported without a verdict. Each prompt states the requirement and the behavior
to preserve, names routes but no files, asks for regression tests, and gives one command, `stockroom-test`, that builds the
service and runs the supplied tests and those the agent wrote.

A session counts as accepted if its code builds and passes a hidden acceptance test and a test that the old behavior still works, twice each, after the session has ended.
The hidden test accepts the reference solution in both large designs and refuses the unchanged services.
It is not published, so nobody can repeat the grading from the repository alone. Its checksum is in [inputs.tsv](../data/inputs.tsv).

### 3.3 The agent

Claude Code 2.1.358 with Claude Sonnet 5.6 at medium effort, without plugins, instructions files, memory or user settings. It
can read, search and edit in its working directory with the tools Read, Glob, Grep, Edit, Write and Bash, where Bash may run `stockroom-test` and commands that only read. The
[pinned settings](../benchmark/pins/claude-code.env) and the [runner](../benchmark/pilot.py) are published. A session may take 30 minutes and 3 USD, a single command 10 minutes. Every session starts in a fresh directory with a fresh
conversation. It ran on the author's Windows computer under a subscription login, not in a container. Up to six sessions ran at once. Each task and repetition formed a block, whose cells ran in random order from a saved seed.

### 3.4 Measure and rule

The measure is the total of input and output tokens that the client reports for a session, with repeated input counted each time it is sent. Failed
sessions stay in the sums. The saving of slices is one minus the ratio of geometric means, paired by task and repetition, with both tasks
weighted equally. The size effect is the difference of the log ratios at the large and the small size. Its 95% interval comes from a bootstrap over pairs within each
task, with a t interval beside it, because in simulated series with 10 repetitions the bootstrap interval held the truth in 91% of cases and not in 95%.

The rule was fixed before the first session. An interval above zero supports a growing advantage of slices. If the whole interval lies below a gain of 10
percentage points, we read it as evidence against an advantage that matters. Anything else is inconclusive.

The number of sessions rose from 10 to 20 per cell before the first of them, after a review had simulated the power of
the rule. With a usual spread, 10 repetitions would find a true change of 0.2 in the log ratio in 44% of cases and 25 in 76%. Fourteen calibration sessions on another card do not count.

Usage per session and per request is published in two tables, [size-sessions.csv](../analysis/results/size-sessions.csv) and [size-steps.csv](../analysis/results/size-steps.csv). The recordings behind
them stay private because they name the account. The [analysis guide](../analysis/README.md) gives the command for each table and figure.

### 3.5 Who did the work

AI models, mainly Claude Opus 5.6, wrote the services, the runner, the analysis and this text under the direction of the author, who set the question and the budget. The reviews mentioned here were done by separate instances
of such a model that had not written the part under review. One of them recomputed the main result from the recordings with a script of its own and found the same values. No person has checked the analysis
independently. The tested agent comes from the same vendor.
