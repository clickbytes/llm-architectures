## 3. Method

### 3.1 The code

The service is Stockroom, an HTTP service in C# on .NET 10 with a SQLite database. It has five routes for stock, reservations and
their history. Two designs of it differ in placement only. In *layers* an operation runs from an endpoint file through a service file to a repository file,
and each of these files holds all operations of its entity. In *slices* each feature has one file with its request, handler, SQL
and route. The rules for both were fixed before the large code was written ([LARGE.md](../benchmark/LARGE.md)).

| Size | Layers | Slices |
|---|---|---|
| small | 194 lines, 12 files | 159 lines, 7 files |
| grown area | 912 lines, 16 files | 1,062 lines, 47 files |
| large | 101,406 lines, 1,172 files | 120,594 lines, 4,441 files |

The large service adds 63 business areas around the same inventory, and the inventory itself grows by the same rule from
5 to 42 routes. One specification produces both designs. They answered 37,946 scripted requests alike. The middle size holds the
grown inventory alone. It separates longer files from more files.

### 3.2 The tasks

The main tasks touch one feature. L1 adds a filter to the history route. L2 limits the size of a reservation. Four further cards, K1 and K2 across
features and S1 and S2 with new logic, ran less often and are reported without a verdict. Each prompt states the requirement and the behavior
to preserve, names routes but no files, asks for regression tests, and gives one command, `stockroom-test`, that builds the
service and runs public and own tests.

A session counts as accepted if its code builds and passes a hidden acceptance test and the regression probe, twice each, after the session has ended.
The hidden test accepts the reference solution in both large designs and refuses the unchanged services.

### 3.3 The agent

Claude Code 2.1.358 with Claude Sonnet 5.6 at medium effort, without plugins, instructions files, memory or user settings. It
can read, search and edit in its working directory and run `stockroom-test`. Every session starts in a fresh directory with a fresh
conversation. It ran on the author's Windows computer under a subscription login, not in a container.

### 3.4 Measure and rule

The measure is the total of input and output tokens that the client reports for a session, with repeated input counted each time it is sent. Failed
sessions stay in the sums. The saving of slices is one minus the ratio of geometric means, paired by task and repetition, with both tasks
weighted equally. The size effect is the difference of the log ratios at the large and the small size. Its 95% interval comes from a bootstrap over pairs within each
task, with a t interval beside it.

The rule was fixed before the first session. An interval above zero supports a growing advantage of slices. An interval of the gain below 10
percentage points speaks against one that matters. Anything else is inconclusive.

The number of sessions rose from 10 to 20 per cell before the first of them, after a reviewer had simulated the power of
the rule. Eight calibration sessions on another card came before and do not count.
