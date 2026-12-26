# LLM-Friendly Architectures

## What does one more correct feature cost?

Freeze a working Stockroom service for each C# design. Give each isolated agent
the same change, one at a time. Charge all input and output tokens including
unsuccessful work. Divide by the number of correct deliveries. Exclude the
one-time cost of building the core and report it separately when available.
This measures maintenance from a known state. A later series measures growth.

The [hypothesis](HYPOTHESIS.md) and D-0002 define the first prediction. The
20% saving and five percentage point reliability margin are proposed practical
thresholds, subject to author review before confirmatory collection. The
primary contrast is vertical slices versus layers on local features, separately
for each fixed model and agent. Compare token volumes only within one tokenizer
and usage convention. Cache reads still consume context. Report monetary cost
separately where directly measurable.

## Questions and forecasts

| Questions | Forecast to test | Evidence against |
|---|---|---|
| RQ01–05 | Grouping by use case reduces local feature cost. Gains can vary by client and model. | Savings below the practical threshold or excessive loss of reliability. Compare matched task differences across agents. |
| RQ06–10 | Indirection increases navigation work. Explicit contracts reduce cross-feature regressions. | Fewer reads with indirection or more regressions after adding boundaries on the same tasks. |
| RQ11–14 | Isolation and focused tools reduce cost growth as unrelated code grows. | Similar or steeper growth with modules, indexes, documentation or separate repositories. |
| RQ15 | Explicit registration and strongly typed C# contracts reduce failed edits. | More failed builds or higher total cost at comparable reliability. |
| RQ16–18 | Boundaries slow degradation. A derived design may generalize to unseen problems. | Faster deterioration or failure to replicate on independent tasks and implementations. |

These are research directions. Register each later prediction, its outcome rules
and analysis before seeing that series. The author develops ModuleApps. Have
independent reviewers check all implementations for idiomatic use, equivalent
behavior and comparable documentation. Record disagreements and reviewer roles.

## Collection gates

1. **Equivalence.** Publish the four services separately. Run the public HTTP
   probe against disposable databases. Compare responses after mapping generated
   IDs. Verify restart persistence, failed writes, transactional behavior and
   repeated concurrent runs. Audit design rules separately. C-0001 is an
   assumption until verified. A mismatch blocks the affected comparison.
2. **Task validation.** Have a reviewer map every check to a requirement. The
   original service must fail each new feature suite for the intended reason.
   Reference and alternative correct patches must pass it and all regressions.
   Separate changed behavior from preserved behavior as in S-0001. Retire
   invalid tasks across every arm and register replacements under a new schedule.
3. **E000 calibration.** Use the SKU count change in all eight configurations.
   Freeze exact model, reasoning level, agent build, prompt hashes, SDK image
   digest, dependency lock, host, price sheet if applicable and evaluator hashes.
   One job at a time with two CPUs and 4 GiB. Start with 900 seconds per job.
   Require isolated workspace access, matching provider usage, stop enforcement
   and two identical independent grades for each patch. Log gaps under Q-0002.
4. **E001 pilot.** Run the [144-trial schedule](PILOT.md) with fresh sessions,
   one randomized block per task and repetition. Keep E000 separate. Seal
   partial logs after a crash. Only documented infrastructure outages qualify
   for replacement. Keep the original trace and account for retry spend.
   Stop on model drift, leaked inputs, inconsistent grades or budget exhaustion.
5. **Replication.** Use new tasks and independently authored implementations.
   Estimate necessary task count by simulation from pilot variation, targeting
   80% power at 5% family-wise error. Freeze a sample size before collection.
   Resample tasks with all paired observations together for 95% intervals.
   Estimate savings as one minus the ratio of tokens per delivery. Report
   undefined ratios and inconclusive results explicitly. Require the lower
   confidence limits for savings and success difference to meet both thresholds.
   Adjust confirmatory comparisons across agents using Holm's procedure.
   Use a mixed logistic model for success as a secondary analysis with task
   intercepts and interactions of design with agent and task category.

## Series after the pilot

| Series | Change one dimension at a time |
|---|---|
| E002–03 | Add Clean, Onion, Hexagonal and tactical DDD first, then the remaining [designs](implementations/dotnet/README.md). Keep transport and schema fixed where feasible. Disclose bundles of changes. |
| E004 | Vary the model within a client, then clients with the same model where supported. |
| E005 | Increase functionality from inventory through ordering, payments and shipping. Replay anchored changes. Record actual LOC without padding. |
| E006 | Vary documentation, instructions, CodeGraph, MCP and CLI. Measure indexing separately. ModuleApps CLI adds 36 runs on identical code. |
| E007 | Start with 25 changes in fixed order. Audit at baseline, 10 and 25 on copies using fixed probes. Restore a reference patch after failure, count interventions and separately track time to first failure. Extend to 50, 100, 250 and 500 only after stability review. |
| E008 | Compare C# records, interfaces, DI, generators, typed IDs and project boundaries in matched pairs. |
| E009–11 | Vary repository layout, number of agents and context limits in distinct series. Include the cost of all workers. |
| E012–15 | Develop an experimental architecture, validate on untouched tasks, replicate in a second domain and publish data and limitations. |

Later benchmarks add code comprehension scored against reviewed locations,
seeded bug repair, and refactoring with explicit structural constraints.
Track new diagnostics, dependency cycles, changed code coverage, mutation
testing, CPU, peak memory and disk I/O separately. Avoid a combined score.

## Release and reproducibility

Keep manifests, provider traces, patches and hidden suites outside the agent
workspace. The published cards make E001 unsuitable as a secret holdout.
Archive raw records privately and publish only reviewed data without credentials
or personal paths. Release retired suites with exact dependencies after collection.
Report per-task costs, failure counts, missing metrics and uncertainty alongside
the architecture-by-agent table. Tag synthetic data clearly. A public release
requires the author's ResearchGraph review and merge.
