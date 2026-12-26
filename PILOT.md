# Does the effect of architecture depend on the coding agent?

Protocol draft under D-0002. No observations yet. The primary metric is total
tokens per delivered feature on a frozen baseline. See [the study roadmap](STUDY.md)
and [confirmatory prediction](HYPOTHESIS.md).

Compare Codex and Claude Code on the same C# maintenance requests. Each agent
works on every implementation. A configuration includes the client, model,
reasoning settings, system instructions and tools. If models differ, the
comparison estimates the effect of the complete configuration. To isolate
the client, repeat with the same model and settings wherever both support it.

## What stays fixed

Extend the [Stockroom example](https://github.com/ppotepa/ModuleApps/tree/main/samples/Stockroom)
into a single-process inventory service. The example uses a fixed balance.
Our proposed baseline adds reservations, cancellations, dispatch and movement
history. Use the same HTTP contract, .NET 10 SDK, SQLite schema, seed data,
clock, transaction semantics, public tests and documentation coverage.
Available stock equals physical stock less active reservations. Dispatch
reduces physical stock and closes a reservation. Cancellation releases it.
Available stock must never go negative.

Before trials, compare response sequences and observable state across all
implementations. Review each for idiomatic design. Record size and file count
without padding smaller solutions. For each task verify that the baseline fails
its new acceptance tests for the intended reason and a reference patch passes.
Keep reference patches and held-out tests outside agent workspaces.

## Six independent changes

Use the [task cards](benchmark/tasks.md) and [scoring protocol](benchmark/README.md).

| ID | Request | Example acceptance check |
|---|---|---|
| L1 | Filter history by SKU | Omitting the filter preserves order and content. |
| L2 | Limit one reservation to 50 units | With 100 available, accept 50 and reject 51 without writes. |
| K1 | Include reserved quantity in the stock response | Verify after cancellation and dispatch. |
| K2 | Record cancellation reasons in history | Match the right reservation when two share an SKU. |
| S1 | Make reservation retries idempotent | Concurrent duplicates create one entry. Different payloads conflict. |
| S2 | Reserve multiple SKUs atomically | A shortage on the last line leaves stock and history unchanged. |

Freeze exact prompts and HTTP error semantics before measurement. Start each
trial from the same clean baseline for that implementation. A later study
can measure cumulative changes separately.

## Design and forecasts

Each task and repetition forms a block with all eight combinations in random
order. Four architectures × two agents × six tasks × three repetitions give
144 trials. Save the seed and exact schedule. Use Python 3.10 or later.
Use a separate calibration task to set equal time caps and, when billed, equal spend caps. Freeze model
IDs, client versions, tool permissions, prompts, pricing, cache policy, CPU,
memory, image digest and baseline commits before running. Start a new session
and a fresh workspace for every trial. No human hints or shared agent memory.

We expect vertical slices to reduce source reads on local tasks relative to
layers. Explicit contracts may reduce regressions on cross-module tasks while
raising edit cost. Test both predictions separately for each agent.
An optional second arm enables ModuleApps CLI with usage instructions on
the same ModuleApps baseline for both agents, adding 36 trials. Compare it
only with the corresponding unaided runs.

## Evaluation

A success finishes within budget, compiles, passes all acceptance and regression
tests and preserves evaluator integrity. Evaluate once outside the agent workspace.
Count budget exhaustion as failure. Retain both logs when rerunning documented
infrastructure faults. Score adherence to architectural boundaries separately.

Record run ID, configuration, commit, task, order, repetition, outcome, failure
category, test logs, duration, cost, input, cached and output tokens, files read,
files edited and patch. Redact secrets and personal paths before sharing.

Report successes out of three by task, architecture and agent. For each task,
subtract the layered success rate from the vertical-slice rate within each
agent, then compare these differences across agents. Repeat for modular versus
vertical slices and ModuleApps versus modular. Report reversals and average
differences across tasks. Repetitions do not increase the number of distinct
tasks. Where charges are known, report total cost divided by successes including failed attempts in
the numerator. With no successes report the spend and zero successes.

Six tasks in one domain support a pilot only. Replicate on new tasks,
independently authored baselines and another domain before generalizing.
