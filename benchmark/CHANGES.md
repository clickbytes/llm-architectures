# Count project and test changes in a sealed trial

Stop the agent and any workspace writers before running the counter. Use the
private prepared trial directory, the original frozen inventory, and the clean
checkout at the inventory's commit. Keep the trial metadata, inventory, and
reported paths on the host.

```powershell
python -B -m benchmark.changes --manifest benchmark/private/E000/manifest.json --trial-dir $trialDestination
```

The Python API is `benchmark.changes.summarize(manifest, trial_dir)` with
`pathlib.Path` arguments. It compares `trial.json` against a fresh dry run
and verifies the frozen source bytes before reading the submitted workspace.
It returns `files_changed`, `lines_changed`, `added`, `deleted`, and `paths`.
The CLI prints the same object as JSON. The counter reads files as data and
ends without running the submission or emitting a patch.

- The counted files are portable `.cs` paths, root `Stockroom.csproj`, root
  `application.json`, and portable `.py` regression tests under the root
  `tests/` directory, including nested subdirectories. Project and test edits
  contribute to the same totals. Additions and deletions count even for empty
  files. Paths use forward slashes and sort lexicographically. A rename counts
  as a deletion and an addition.
- Source text must be UTF-8. CRLF and LF are equivalent. A change to the
  presence of the final line terminator counts as a replacement. Python's
  `difflib.SequenceMatcher` matches physical lines with `autojunk=False`.
  A replacement counts its removed and inserted lines. `lines_changed` is
  their sum.
- Root `bin/` and `obj/` are excluded from counts. The scanner rejects
  symlinks, Windows reparse points, and special files throughout the workspace,
  and rejects hard-linked source files. A file outside the source allowlist
  and those two build directories causes an error.

The counter assumes a stable, sealed workspace on trusted host storage. It
loads project text into memory and checks source paths and bytes for accounting.
Use the external evaluator for correctness, regression, and integrity results.
