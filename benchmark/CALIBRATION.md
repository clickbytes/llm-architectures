# E000 evidence review

Run the calibration task on all four designs and both agents. Keep this
private series outside the source checkout. Freeze the environment and
capture protocol described in [the study](../STUDY.md#collection-gates)
and [runner](RUNNER.md). A model can fail the task and still produce a
repeatable measurement. A missing trace or contradictory grade blocks the
comparison.

Store the following alongside the frozen E000 manifest.

* `evaluator.json` inventories the private grader, its dependencies, the
  acceptance and regression suites, the clean image and their hashes.
* `config.json` records the [frozen inputs](README.md#freeze-before-running)
  for both clients and includes `evaluator_sha256`, the SHA-256 digest of
  the exact evaluator inventory bytes. Use the SHA-256 digest of the exact
  configuration bytes as `config_sha256` for all eight captures.

In each run directory retain the controller files, a graded result, and a
provider ledger even on successful submission. Each ledger contains the
matching `run_id`, `source` set to `provider-ledger`, and integer
`input_tokens` and `output_tokens`. Preserve the original independent
receipts for inspection. Never derive them from the controller event stream.

Launch two independent clean grading jobs per patch, outside the agent
workspace. Save their nonempty logs as `grade-1.log` and `grade-2.log`.
Each job writes a corresponding JSON file named `grade-1.json` or
`grade-2.json`. Include a distinct nonempty `job_id`, the SHA-256 of
the log bytes in `log_sha256`, the frozen `evaluator_sha256`, and the
following fields measured independently for the same submission.

```text
run_id  workspace_sha256  integrity  built  acceptance  regression
```

Check the complete archive from the clean recorded commit.

```sh
python -B -m benchmark.calibration /private/E000 --seconds 900
```

Nonzero exit blocks progression. Zero means the evidence is ready for human
review. Check job independence, images, actual evaluator hashes, permitted
tools, billing source, effective isolation and stop behavior against retained
evidence. The program checks consistency and cannot establish those facts
from operator-supplied labels. Synthetic captures are always ineligible.
No command authorizes spending or starts E001.

The summary separates ledger-only interruptions. The ledger restores those
totals but cannot independently corroborate itself. Each client needs a
complete measured stream reconciled against the separate ledger. A failed
feature with a complete submission can meet this requirement. Inspect
interrupted traces and their billing evidence separately.

`requests` gives the model request count and mean input tokens per request of
each session that has them. `requests_unavailable` names the others. A missing
count does not block the review, because one client does not state it. The
operator decides whether the evidence answers the
[question about service size](../questions/Q-0003.md).
