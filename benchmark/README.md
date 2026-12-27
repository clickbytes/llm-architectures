# Measuring coding agents on architecture changes

**Draft.** No measured agent results. [Task cards](tasks.md) cover local edits
(L1, L2), cross-module changes (K1, K2) and consistency under concurrency
(S1, S2). Each agent performs each task in each design three times in fresh
sessions. A trial is one autonomous session, including its internal retries.

[Exploratory source-token measurements](CONTEXT.md) cover matched reference
patches. Those counts are independent of agent usage and excluded from scoring.
The [scale model](SCALE.md) bounds the saving that these sizes allow. The
[client overhead](OVERHEAD.md) says how much every request carries besides. The
[reading steps](NAVIGATION.md) show why the number of requests can matter more than source size.

## What decides the comparison

1. **Tokens per delivered feature.** For one model and design, sum input and output
   across every scored attempt and divide by successful submissions. Include retries,
   failures and cache reads exactly once. For example, two wins at 8k and 10k plus
   a 6k failure cost 12k per delivery. Any missing usage or zero wins makes the ratio
   undefined. Report each task, each family (L, K, S) and all tasks separately.
2. **Reliability guardrail.** Require the same budget, build, acceptance, regression
   and integrity checks. Report wins over all attempts, three-of-three reliability
   and successes without architecture violations where checks exist. Flag a success
   loss above five percentage points. Never infer superiority from savings alone.
   Compare time per delivery and USD per delivery separately when measured.
3. **Diagnostics.** Report all-attempt median and nearest-rank p90 with observed
   counts. Short failures can lower median time. Always compare success rates
   alongside time. Report regression failures over evaluated regression suites
   separately, including failures also caught by acceptance tests.
   Report the number of attempts with measured wall time above the limit
   and the maximum excess. Keep actual times, including termination delays,
   even when integrity failure takes precedence over timeout. A controller
   deadline cannot guarantee that every external worker stops immediately.

For each agent and task compute target minus baseline success in percentage
points. Compare vertical slices with layers, modular with slices, and ModuleApps
with modular. Subtract Claude Code's difference from Codex's on the same pair.
For example, a gain of 20 points for Codex and a loss of 10 for Claude Code
give a 30-point interaction. A single pooled winner could hide this pattern.
Report all six task differences and their unweighted mean. Repeat counts
measure run variability. With six distinct tasks, keep the pilot descriptive.
Before a larger study, choose a practically meaningful difference and plan
sample size using variation across tasks. Resample whole tasks with all paired
observations together for uncertainty intervals in that study.

### How much can one task change the comparison?

Run `python -m benchmark.score --demo | python -m benchmark.sensitivity`
or pipe the scored pilot JSON into the sensitivity command. For each adjacent
pair, recompute both ratios after leaving out each task and all its repetitions
from both designs. Report the full contrast first, then show if the direction
or reliability flag depends on a single card. Preserve missing ratios in the
full comparison even if omitting the affected card produces a number.
This descriptive check supplies no confidence bounds or replacement estimates.

One additional failure changes overall success by 100/18 = 5.56 percentage
points, family success by 100/6 = 16.67 points, and single-task success by
100/3 = 33.33 points. In this pilot the five-point margin therefore permits
no net loss of wins at any level. An observed tie leaves uncertainty about
future tasks. See the [replication plan](../STUDY.md#collection-gates).

## Freeze before running

* Save schedule CSV, seed, Python version, baseline commits, prompt and evaluator
  hashes, container digest, resource limits, host and isolation configuration.
* Record one configuration per agent with exact client build, model snapshot,
  reasoning effort, tool allowlist, instructions, cache policy and dated prices.
  Freeze both for the entire schedule. Start a new series after version drift.
* Calibrate on a separate change such as adding a read-only SKU count. Check
  offline builds, logging, billing and timeout enforcement for both agents.
  Choose a common wall cap and, for paid API runs, USD limits before
  collecting results. For paid API runs reserve at least 144 times the per-trial cap plus calibration,
  provider overrun and retry allowances. Stop before exceeding the ceiling.
  The example limits below are synthetic. No budget is approved.
* Use one measured session at a time. Prepare dependencies before the clock.
  Reset the database and session, disable cross-run memory and prevent access
  to the parent repository. Keep network credentials on the host. Record
  provider outages separately. Rerun only verified infrastructure failures
  under the same run ID, keeping all attempts and separate infrastructure spend.
  Timeouts, agent crashes, invalid patches and test failures stay in the sample.
* Verify the baseline passes regressions and fails each new test for the
  expected reason. Verify a reference solution passes. Freeze deterministic
  concurrency checks and test timeouts before exposing any tasks.

## Data contract

Collect one JSON object per line in schedule order in a private directory.
The scorer joins by run ID and rejects missing, duplicate or unplanned trials.
Archive raw provider usage, monotonic timestamps, patch, test log and the
frozen manifest separately. Publish only reviewed, sanitized summaries.

```json
{"run_id":"42-L1-1-codex-layered","stop":"submitted","integrity":true,"built":true,"acceptance":true,"regression":true,"wall_s":42.5,"cost_usd":0.18,"input_tokens":8000,"cached_input_tokens":2000,"output_tokens":900,"reasoning_tokens":null,"cache_write_input_tokens":null,"model_requests":null,"model_requests_source":null,"files_read":6,"files_changed":2,"lines_changed":22,"tool_calls":9,"failed_builds":1,"test_runs":2,"boundary_violations":0}
```

| Field | Rule |
|---|---|
| run_id | Copy from the frozen schedule. Use one dataset per manifest. |
| stop | submitted, timeout, budget or agent_error. Enforce caps in the runner. The scorer also rejects success above either limit. |
| integrity | Boolean from the external evaluator. Fail on interference with tests or evaluation. |
| built, acceptance, regression | Booleans for each stage. Use null for checks that could not run. After a successful submitted build run both suites independently. |
| wall_s | Monotonic seconds from task dispatch to submission or stop. Include model, tools, builds and public tests. Exclude provisioning and external grading. |
| cost_usd | Sum of all model calls at frozen usage rates, including cache writes and reads at their applicable prices. Keep hardware spend separate. No inferred zero for subscriptions. |
| input_tokens, cached_input_tokens, cache_write_input_tokens | Total provider input across calls including cached input once. Cache reads and cache writes are subsets. Null when a Codex turn omits its writes. |
| output_tokens, reasoning_tokens | Total provider output including reported reasoning once. Reasoning is a subset. Compare volume primarily within a fixed model and tokenizer. |
| model_requests | Model responses billed to the main session. Exclude attempts that billed nothing. Null when neither the stream nor a receipt states the count. Never estimate it from turns, items or tool calls. |
| model_requests_source | `stream` or `receipt`. Null exactly when the count is null. |
| files_read | Distinct repository paths whose content was returned to the model, including search excerpts. Exclude path listings and build diagnostics. |
| files_changed, lines_changed | Final patch against baseline including new files. Count additions plus deletions, excluding generated files and binary line counts. |
| tool_calls, failed_builds, test_runs | Count agent tool invocations, failed compile commands and public test commands. Exclude external grading. |
| boundary_violations | Distinct new violations identified by a frozen design-specific dependency rule set. Report separately from functional success. |

Use nonnegative integers or null for counts. Null means unavailable. Duration is mandatory.
Omit --usd for time-only studies and use null for unavailable cost. The scorer
suppresses monetary aggregates when charges are incomplete. Token counts alone
cannot prove correct billing or equivalent information content.
The scorer checks subset bounds. Adapters must reconcile totals to provider logs.
It rejects a row that omits a field, so state null for an unavailable count.
Replay fills absent counts from the stream or with null.

The scored output and the report list each session with its input tokens, model
requests and mean input tokens per request. The mean is absent without a count.
Input includes instructions, source and history, so the mean alone does not
give the fixed part of a request.

## Offline commands

Run from the root with Python 3.10 or later. No API credentials required.

```sh
python benchmark/plan.py --seed 42
python -m benchmark.manifest --calibration
python -m benchmark.manifest --seed 42
python -m benchmark.manifest --prompt L1
python -m benchmark.usage codex < benchmark/private/events.jsonl
python -m benchmark.score --results benchmark/private/trials.jsonl --seed 42 --seconds 900
python -m unittest discover -s benchmark
python -m benchmark.score --demo
python -m benchmark.score --demo | python -m benchmark.report
python -m benchmark.score --results benchmark/private/trials.jsonl --seed 42 --seconds 60 --usd 1
```

The final command illustrates the interface for a complete externally collected
dataset. Demo mode creates synthetic data in memory and labels it in the report.
The report command prints standalone UTF-8 HTML. Redirect it to an HTML file
in the lab reports directory. The expandable sections break down each family
and task. Bar scales are local to one agent and section.
The scorer consumes evaluator decisions. It does not execute or inspect C# code.

For an applicable frozen USD rate card, see [optional charge calculation](BILLING.md).
For the capture interface and its trust boundary, see [runner instructions](RUNNER.md).
Inspect [workspace changes](CHANGES.md) and [dependency boundaries](BOUNDARIES.md) after stopping the agent.

## Reconcile a captured series

Keep the exact output from the manifest command as manifest.json in a private
series directory. The inventory hashes LF-normalized source files. Retain the
environment configuration and usage receipts separately. Store each
trial under its run ID with result.json (one object from the contract above)
and events.jsonl (one Codex JSON event or Claude Code streaming JSON event
per line). Extract an agent's prompt using the prompt option. Never send the
manifest, other designs or evaluator files to the agent.

Run `python -m benchmark.replay benchmark/private/E001 --seconds 900` on
the clean recorded commit. Replay checks source, prompt and schedule identity.
Disable delegation and session resumption in both clients. Use one model per
trial. Reject multiple Codex threads, recognized delegation events and Claude
model summaries that disagree with the terminal usage. The parser cannot
prove isolation from an incomplete export. Keep the original stream including
cache writes. Only report reasoning when all turns expose that subset.
See [S-0002](../sources/S-0002.md), [S-0003](../sources/S-0003.md),
[S-0004](../sources/S-0004.md), [S-0005](../sources/S-0005.md) and
[S-0006](../sources/S-0006.md) for the scope of the accounting assumptions.

Replay derives `model_requests` for a completed Claude Code stream from distinct
assistant message IDs, since several events can share one ID. It reports the
count only when the input, cache-read and cache-write tokens of those messages
each add up to the terminal usage. A missing ID or usage, a lost event, a billed
retry or a request without a message makes the count null. The result's
`num_turns` is not used. Failed attempts that billed nothing are invisible to
this check. Codex JSON events state turns and items but no requests. When the
stream has no count, replay takes one from the receipt described below and sets
`model_requests_source` to `receipt`. It rejects a stated or receipt count that
contradicts the stream.

To see how an agent read the service, run `benchmark.reading` on the event stream and
the staged sources. For Codex add its session file. It reports the requests before the first edit,
the share of each source file sent to the model until then, and how many times over the
service was printed. Only successful edits inside the workspace count. In all 36 recorded sessions
of the [overhead measurement](OVERHEAD.md) it found the scripted three requests and every
file. Those sessions were simple, so check each real one by hand at first. It can miss an edit made
by a script. With `--final` it reports a doubt if sources changed without a recognized edit.

```sh
python -m benchmark.reading codex STAGED --session SESSION.jsonl --final WORKSPACE < events.jsonl
```

Completed submissions use per-turn Codex usage or a single Claude terminal
usage summary. Verify the assumed event semantics during calibration before
relying on live data. Interrupted sessions default to unknown token counts.

Store a usage receipt as ledger.json beside result.json. It holds the matching
run_id, input_tokens and output_tokens, plus cached_input_tokens,
cache_write_input_tokens, reasoning_tokens and model_requests when known. Its
source names one of three kinds.

| source | Origin | Independent of the client |
|---|---|---|
| `provider-bill` | Billing record of an API key. | Yes. |
| `wire-receipt` | Recorded by a proxy outside the client. It detects requests that the client hid or lost. It repeats the provider's own numbers and cannot detect a wrong one. | Yes. |
| `client-log` | Written by the client, such as a Codex session file or OpenTelemetry export. It repeats the numbers of the event stream. | No. |

An independent receipt also restores the totals of an interrupted session if it
covers the request in flight and says so with `"covers_open_request": true`.
Without that statement replay leaves the totals unknown. A client log cannot
restore them, since it ends at the same point as the stream. `benchmark.usage`
with `stopped` reports the least that such a session used, which is no total. In
data passed to `benchmark.score --results`, record null for these sessions too.
The scorer cannot tell a prefix from a total. Retain the original receipt privately for review. The
label alone verifies nothing. Never submit the completed prefix of a failed
stream as the full session.
E000 replay reports outcomes and coverage without pooling them with E001.
Check [calibration evidence](CALIBRATION.md) before considering the pilot.

## Subsequent benchmarks

Keep separate leaderboards for fault repair (reproduce and fix a seeded bug),
code comprehension (locate a rule and its callers against a reviewed key),
refactoring (pass equivalence and dependency checks), and evolution (apply a
fixed sequence of accepted patches and measure later task cost and regressions).
Use fresh tasks for tools, DDD and replication studies. Adding agents, models
or tasks requires a new schedule and scorer version.
