# Stockroom dependency screen

The Stockroom benchmark uses a small set of design-specific rules to screen
for newly introduced direct C# type dependencies. The screen complements
the public regression probe and the private acceptance checks. Report its
count separately from functional success.

## Input and counting

Each dependency has a `source` file, a `target` file or null, and a
`symbol` giving the fully qualified target type without a method name or
generic parameters. File paths are POSIX paths relative to one Stockroom
project. A null target represents an external type, such as
`Microsoft.Data.Sqlite.SqliteConnection`.

Apply the same rules to the baseline and submission for the selected design.
Within each snapshot, count a distinct finding by its rule, source file and
target file. Use the external type name in place of the target file for an
external dependency. Multiple references from the same file to the same
target under one rule count once. The result is the set of submission
findings absent from the baseline. A file rename can therefore produce
a new finding at the new path. Use the four named Stockroom designs as
the supported inputs.

## Rules

| Design | Direct dependencies flagged |
|---|---|
| `layered` | `Endpoints/` to `Data/` or the root `Storage.cs`. `Services/` or `Models/` to the root `Storage.cs`. `Data/` to `Endpoints/` or `Services/`. |
| `vertical-slice` | A file in `Features/<feature>/` to a file in a different `Features/<feature>/` directory. |
| `modular-monolith`, `moduleapps` | A root file or a file in another module to a module's `*Handler.cs` file. Module paths in the baselines include `Warehouse/`, `Reservations/` and `History/`. |
| All four | A file in `Endpoints/`, or the root `Program.cs` or `Gateway.cs`, to an external type in the `Microsoft.Data.Sqlite` namespace. The layered design also applies this rule to `Models/` and `Services/`. |

## Example findings

These examples show how the screen classifies individual edges.

| Design | Source and target | Result under this rubric |
|---|---|---|
| `layered` | `Endpoints/Inventory.cs` → `Data/ReserveRepository.cs` | Flag the endpoint-to-data dependency. |
| `layered` | `Services/ReserveHandler.cs` → `Data/ReserveRepository.cs` | Pass the screen for this edge. |
| `layered` | `Data/ReserveRepository.cs` → `Services/ReserveHandler.cs` | Flag the data-to-service dependency. |
| `layered` | `Models/Reserve.cs` → `Storage.cs` | Flag the model-to-storage dependency. |
| `vertical-slice` | `Features/Reserve/ReserveHandler.cs` → `Features/Complete/CompleteHandler.cs` | Flag the cross-feature dependency. |
| `modular-monolith` | `Program.cs` → `Reservations/ReserveHandler.cs` | Flag direct root access to the module handler. |
| `modular-monolith` | `Program.cs` → `Reservations/Api.cs` | Pass the screen for this edge. |
| `moduleapps` | `Gateway.cs` → `Reservations/ReserveHandler.cs` | Flag direct gateway access to the module handler. |
| `moduleapps` | `Gateway.cs` → `Reservations/Reserve.cs` | Pass the screen for this edge. |
| Any design | Root `Program.cs` → external `Microsoft.Data.Sqlite.SqliteConnection` | Flag the HTTP surface's direct SQLite dependency. |

## Reading the result

A zero means the extracted dependencies contain no new matches to these
rules. The result covers the named files and directory patterns. For
example, endpoint code embedded in a vertical-slice feature falls outside
the path-based SQLite rule. Moving or wrapping a dependency can change the
result because the rules inspect direct edges between files.

Runtime dispatch, reflection, SQL text, data ownership, transaction behavior
and adherence to the broader design still require other evidence. The two
modular variants organize boundaries within a single assembly, so these
findings come from the screen. A missing or failed extraction leaves the
count unavailable. Keep that state distinct from a successful screen
with zero findings.

## Extracting the input

On a trusted evaluator with Python and PowerShell 7, freeze the exact
PowerShell/Roslyn version, .NET reference packs and package assembly hashes.
Use a private JSON array of absolute paths to trusted reference DLLs.
For the three plain services include .NET 10 core and ASP.NET Core reference
assemblies plus Microsoft.Data.Sqlite. Include the pinned ModuleApps closure
for that design. Keep the executable, reference list and references outside
the submission. Use the same frozen reference set on both sides.

```sh
python -B -m benchmark.extract --manifest "$MANIFEST" --trial-dir "$TRIAL_DIR" --references "$REFERENCES" > "$PRIVATE/edges.json"
python -B -m benchmark.boundaries < "$PRIVATE/edges.json"
```

Check the first command succeeded before running the second. Keep both
outputs private. The extractor reads a sealed trial, checks its baseline and
project file, and sends source strings to Roslyn over stdin. It resolves
simple names and members in memory using a fixed set of implicit imports.
It runs no submitted project targets or source generators and emits no
binaries. Isolate the analyzer and constrain its resources like any parser
of submitted code. Missing references, changed project settings, unresolved
code and unsupported sources require manual review. Preserve the trial and
leave the metric null while extraction is unavailable.

The extractor retains direct dependencies on other source files and the
external SQLite namespace. Conditional compilation branches require manual review and block extraction.
Generated code may differ from the actual build. This screen does not
evaluate every form of implicit dependency. The optional integration test
uses `STOCKROOM_REFERENCE_DIR` with private files `core.refs.json` and
`modules.refs.json`. Run `python -B -m unittest benchmark.test_extract` on
the clean project to check all baselines and in-memory bypass examples.
