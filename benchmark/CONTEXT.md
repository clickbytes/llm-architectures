# How much C# code changes for one feature?

This exploratory measurement uses one matched reference implementation per
task and architecture on commit `0f33a4e`, dated 2026-12-27. The [CSV](reference-context.csv)
contains 24 changes measured twice, once in each encoding. These are source
sizes. Agent usage, completion quality, retries, cost and latency remain unknown.

Each task starts from the original service. Port the vertical-slice reference
logic to the corresponding layers, module APIs or in-process messages. Retain
the SQL and business rules while adapting registration, validation and routing.
Changes to Python tests are excluded. Roslyn resolved all 24 variants and the
[direct dependency screen](BOUNDARIES.md) found no violations. All 24 compiled
and passed the private acceptance check and the public probe on Windows. The
first table, on `2aa12f1`, preceded the repairs of two services and clearer
task cards. The layered service was then rewritten at `379109a` by an author who
had seen no card. A review then moved history into its own service at `0f33a4e`,
with the cards known. Its tokens rose from 1,438 to 1,648 and those touched over all
six cards to 3,523, against 2,533 in slices. These patches share an author and logic.
They do not estimate the minimum edit or the distribution of agent strategies.

## Reading the data

* `files` counts added or modified C# files per task. The same path can recur
  on different tasks. `edited_lines` counts additions plus deletions.
* `baseline_tokens` covers the starting C# project once, counted file by file.
  It counts `.cs` files only and
  repeats across tasks. `touched_before` and `touched_after` count only
  whole files changed by that patch. A new file has zero prior tokens.
* `prompt_tokens` measures common instructions plus the assigned task.
  No system instructions, tool calls, wrappers, logs or cache effects enter
  the counts. Never add before and after to estimate an agent bill.

Both vocabulary hashes matched [S-0009](../sources/S-0009.md) after canonical
serialization of local length-prefixed copies. The ASCII-only counter merges
the lowest-ranked adjacent bytes first, breaking ties from the left. File
boundaries reset the counter. All inputs used UTF-8 with LF line endings.
A separate JavaScript implementation, merging even when a whole piece is in
the vocabulary, matched the four token columns of all 48 rows.

## Reproduction

From a clean checkout, save a fresh manifest outside the checkout and supply
the matching vocabulary from [the inventory](../data/inputs.tsv).

```sh
python -B -m benchmark.manifest --seed 42 > "$PRIVATE/manifest.json"
python -B -m benchmark.context_cost --manifest "$PRIVATE/manifest.json" --encoding o200k_base --ranks "$VOCAB/o200k_base.tiktoken"
python -B -m unittest benchmark.test_context_cost
```

This reproduces baseline counts and checks the published table. Use
`cl100k_base` in both arguments for the other encoding. The reference
solutions are withheld until the tasks retire. Recreating edited-file counts
requires those private inputs and the original frozen E001 inventory at
`.researchgraph/E001.json`. With that inventory and the frozen source files,
run `python -B -m benchmark.private.context_table "$VOCAB"` and compare
`.researchgraph/static.csv` with the published CSV. Run
`python -B -m benchmark.private.export_check | node benchmark/private/confirm.cjs "$VOCAB"`
to check the counts independently. That script reads the length-prefixed copy of
each vocabulary, not the official file.
