# Prepare one Stockroom trial

Run the preparer from the repository root with Python 3.10 or later and Git.
Use the clean checkout at the inventory's recorded commit. Keep the saved
inventory in the private series directory. See the [benchmark protocol](README.md#freeze-before-running)
for the inputs to freeze before calibration or measurement.

Select a row in the E000 calibration or E001 pilot inventory by run ID.

```powershell
python -B -m benchmark.run --manifest benchmark/private/E001/manifest.json --run-id 42-L1-1-codex-layered --dry-run
```

The four coordinates also identify one row. The E000 calibration task is
`CAL` and its repetition is `1`.

```powershell
python -B -m benchmark.run --manifest benchmark/private/E000/manifest.json --architecture layered --agent codex --task CAL --repetition 1 --dry-run
```

To prepare files, set `$trialDestination` to an absolute path for a new trial
directory on the designated build drive. Create its parent directory under
the project build root first. Keep the destination outside the checkout and
use ordinary directories throughout its path.

```powershell
python -B -m benchmark.run --manifest benchmark/private/E001/manifest.json --run-id 42-L1-1-codex-layered --destination $trialDestination
```

The runner regenerates the inventory and checks its schema, commit, seed,
schedule, source, prompt and public probe hashes against the saved manifest. It
rejects symbolic links and Windows reparse points in the baseline trees and
on paths it uses. A dry run performs the same input verification and prints
the metadata JSON. Pass `--destination` with `--dry-run` to check that path
without creating it.

A successful preparation produces four entries under the trial directory.

| Entry | Contents |
| --- | --- |
| `workspace/` | The selected design's tracked Stockroom project and source files from the inventory. CRLF line endings are converted to LF, and the runner checks the hash of each copied file. |
| `prompt.txt` | The selected task prompt in UTF-8 with LF line endings. Its hash matches the trial row. |
| `public/baseline.py` | The public test probe with LF line endings. Its hash matches the frozen inventory. |
| `trial.json` | Controller metadata with the series, commit, seed, selected trial row, selected source hashes, manifest and public probe hashes, and the relative workspace, prompt and public probe paths. The command also prints this JSON on success. |

For an isolated session, wait for successful preparation, send the contents
of `prompt.txt`, and mount `workspace/` as the agent's project. Mount
`public/baseline.py` read-only as `/opt/probe/baseline.py` for `stockroom-test`.
Keep `trial.json`, the inventory and the private evaluator on the host. Review
the committed baseline inputs before freezing the inventory. The controller
controls filesystem and network isolation, dependency staging and database
reset. The preparer ends after local verification and file preparation.

## Capture and replay

`benchmark.controller.dispatch` takes the manifest path, prepared trial
directory, seconds and a trusted provisioning function. Pass an explicit
boolean `synthetic` and the hexadecimal SHA-256 digest of one private frozen
series configuration covering both clients. The local controller supports
time limits only. Keep paid trials disabled until the external controller
can enforce the agreed spend limits and reconcile the provider's bill.

The provisioning function accepts the agent name, workspace directory and
public probe directory. It must return a context manager yielding a
`Transport` with an absolute executable and argument tuple, and a cancellation
function. Use an operator-supplied foreground bridge to an isolated agent.
Never take commands from a manifest or execute the agent on the controller
host. Keep provider credentials outside the sandbox. Configure the bridge to
accept exact prompt bytes on stdin, emit one vendor JSON event per stdout
line, send diagnostics to stderr, and exit zero only for a valid submission.
On exit, the context manager must stop the sandbox and seal the workspace,
including after timeout or failure. Provisioning and teardown are untimed.
A single monotonic deadline covers process creation, prompt dispatch and
the local process lifetime. The receipt contains started_ns and stopped_ns
on that host clock. A slow launch consumes the budget. The OS may delay
process creation or termination, so retain measured overrun and invoke
cancellation even when the process has just exited.

Dispatch checks the staged inputs before and after provisioning. It reserves
`attempt.json` exclusively and retains `events.jsonl`, `stderr.log` and
`timing.json`. A reservation without timing requires infrastructure review.
Preserve incomplete attempts. Never retry by overwriting a directory.

Use a separate read-only snapshot for external grading. Include the
independently computed `workspace_sha256` from `controller.seal(snapshot)`
in the private result alongside the fields in the [data contract](README.md).
The digest covers relative regular file paths and their exact bytes. If the
capture could not safely seal the submission, skip execution and record null
for the digest and false for integrity. Keep the original workspace unchanged.
Use [the change counter](CHANGES.md) for diagnostic counts when available.
The replay command checks the receipt, time limit, trace, workspace and grade
binding, and requires one configuration and mode throughout. Hashes detect
accidental changes on a trusted controller. They cannot authenticate a
replacement of the whole archive. External data without receipts has
unverified provenance.

## Synthetic end-to-end run

`benchmark.bridge` connects dispatch to Docker on a Linux host. It stages the
eight E000 trials, runs a [synthetic client](synthetic_client.py) that applies a
given patch and calls `stockroom-test`, grades each sealed submission and prints
the calibration assessment. It calls no model and gives the containers no
network. Run it from a clean checkout as a non-root user of the `docker` group.
The series directory must be new and outside the checkout.

```sh
python3 -B -m benchmark.bridge /private/E000 --image "$STOCKROOM_IMAGE" \
  --acceptance benchmark/private/acceptance.py --patches /private/patches --seconds 300
```

`--patches` holds one private `DESIGN.json` per design. Its keys are workspace
paths. A string is the whole new file. A list holds pairs of old and new text,
and each old text must occur exactly once. The exit status is nonzero while an
objection remains. A synthetic series always keeps two kinds. It lacks live
controller evidence, and each trial lacks a usage receipt.

The agent container has the limits of [docker/compose.yaml](../docker/compose.yaml),
the workspace, and read-only mounts of the public probe and the client. It can also write to
`/state`, the settings directory of the client, which stays in the trial as `state`. Codex
keeps the session file there that `benchmark.reading` and `benchmark.usage` need. The agent
can change that directory, so treat it as a client log. The bridge
verifies the created container with [benchmark.isolation](isolation.py) before
the client and the clock start. The client is the first process of the container,
so its exit or the deadline ends every other process. The container is then
removed and `container.json` keeps its configuration and final state.

An infrastructure failure stops the series without a `result.json`, so replay
cannot score the trial. Causes are a container that never starts, a transport that
contradicts its exit status, a grader that dies, and a client that could not work.
The last one needs all of the following. The client exited with status 0. It
attempted at least one tool command or edit. Every attempt is known to have
failed. The workspace still equals the staged sources. The bridge then writes
`infrastructure.json`. An agent that changed a file, or completed any command, and
then gave up on a failing build keeps its own result.

Each of two grading jobs is a fresh container without network. It sees a read-only
copy of the submission and the evaluator, which no agent container mounts.
[The grader](grader.py) builds only `.cs` files, `Stockroom.csproj` and
`application.json`, and reports its decisions through its exit status. The
submission runs as the same user as the evaluator inside that container. It could
read the evaluator and write to the grading log, so review the log before trusting
a grade. The bridge sets `integrity` from the seal alone.

Check the misbehaving modes of the client on the same host. They hang, fail, leave
a process behind, write outside the workspace, make it unsealable and fail every
command. With the acceptance suite the same command also checks that the graders
reject an unchanged service, one that does not compile and one that breaks the
baseline.

```sh
STOCKROOM_BRIDGE_IMAGE="$STOCKROOM_IMAGE" \
  STOCKROOM_BRIDGE_ACCEPTANCE="$PWD/benchmark/private/acceptance.py" \
  python3 -B -m unittest -v benchmark.test_bridge_host
```

A real client needs a network path to its provider, which this profile denies.
The bridge does not supply one.

## Optional real-clock checks

The normal test suite skips two long-running checks. In a disposable test
environment, run these separately with Python and private temporary storage.

```sh
STOCKROOM_DEADLINE_TEST=1 python -B -m unittest benchmark.test_session
STOCKROOM_SOAK=1 python -B -m unittest benchmark.test_soak
```

The first checks a 900-second interruption while a process emits progress.
The second runs the full pilot schedule with synthetic transports and a
60-second limit, taking about 84 minutes plus process overhead. Repetitions simulate completion,
timeout and process error. Replay checks that incomplete token coverage
blocks efficiency estimates, then tests recovery using synthetic receipt
entries. The fixtures replace inventory and project inputs. Neither check
exercises a real model, grading service or provider.

## Client argument review

Inspect the proposed argument vectors without launching a model. The sample
model identifiers are placeholders. Use the actual pinned snapshots and
supported effort values selected for the series.

```sh
python -B -m benchmark.clients codex --model example-codex --effort high
python -B -m benchmark.clients claude-code --model example-claude --effort high
```

The preview contains arguments only. Resolve the trusted executable inside
the isolated client environment, use the staged project as its working
directory, pass arguments as separate values and send the task on stdin.
Never execute the printed JSON as shell input. A site-specific bridge must
own isolation, authorization and teardown. The bundled bridge runs only the
synthetic client.

Local help was inspected for Codex CLI 0.180.0 and Claude Code 2.1.358. See
[S-0007](../sources/S-0007.md) and [S-0008](../sources/S-0008.md).
Check help again in the pinned client images. The presets request fresh
sessions and JSON events. Neither guarantees comparable permissions.
Claude Code requests file tools and approval for the public test command.
Codex runs without a sandbox of its own (`danger-full-access`) and permits any
shell command. It cannot create its sandbox inside the locked container: every
command and edit fails, and Codex still exits with status 0. The trial container
is then the only barrier, so never use this preset outside it.
The Codex preset keeps its session file, since that file is the client's only
record of a request count. The disposable container supplies a fresh home.
Validate that both can read, search, edit and run the same public probe.
Enforce the protocol in the outer environment. Check for additional tools,
hooks, built-in integrations, network access, memory and delegated jobs.
Record the effective tool lists, any asymmetries and reasoning settings.
An effort label has no shared quantitative meaning across models. A difference
between these configurations includes client and model effects.
