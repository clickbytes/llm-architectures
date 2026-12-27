# C# implementation catalogue

One directory per implementation in this repository. Candidates share the same SQLite schema, seed stock and HTTP contract.
ModuleApps wraps responses in a typed `Reply<T>` because its messaging layer serialises them. The others use one untyped `Reply`.
Each is a standalone .NET 10 web project. Start in an empty writable working directory
with a disposable database. Use the same public probe for each instance.

```sh
python benchmark/baseline.py --port 5094
```

The probe mutates the database. Discard it before each trial. To have the probe
start and restart a published app against its own disposable database, run
`python benchmark/baseline.py --port 5094 --app /path/to/Stockroom.dll` with a
free loopback port. Publish all four to `ROOT/<design>/app` and
compare them on one shared request sequence with
`python -B -m benchmark.equivalence --apps ROOT --port 5300`. Name other
directories with `--designs`. It exits with 1 on a
difference inside the HTTP contract and with 3 when a run gives no verdict.
The [CI matrix](../../.github/workflows/stockroom.yml)
publishes each candidate and uses this mode to test the HTTP contract and
restart persistence. For ModuleApps, pack the
[framework revision](https://github.com/ppotepa/ModuleApps/commit/a1f8b2d422f830d6a14cd0f97d76b912e9f41f88)
into a local feed using its tools/Pack.ps1 before restore. Use the in-process host.
The modular variants use namespace boundaries within a single assembly.
Use the [dependency screen](../../benchmark/BOUNDARIES.md) for a limited external check. Do not treat either as compiler enforced.

| Pilot directory | Design |
|---|---|
| layered | Group endpoints, services and repositories by technical responsibility. |
| vertical-slice | Place endpoint, validation and handler together per use case. |
| modular-monolith | Keep slices and add Warehouse, Reservations and History modules with explicit C# contracts. |
| moduleapps | Keep those boundaries and use ModuleApps registration and in-process messaging. |

One further candidate is outside the pilot. `reflective` keeps each feature in one
static class whose routes and business rules carry attributes. `Kit.cs` finds them by
reflection and runs the rules in source order, so no file registers a feature. The
[stockroom command](../cli/README.md) reads the same attributes to show and extend the
service. It was written by someone who knew the task cards. Use fresh tasks to judge it.

Expansion candidates include Minimal API with inline logic, Transaction Script,
Clean, Onion, Hexagonal, tactical DDD, CQRS, CQRS with Event Sourcing,
event-driven messaging, microservices, Functional Core with Imperative Shell
and a design derived from the results.

These approaches overlap. For example, compare tactical DDD against the same
modular baseline by moving stock invariants into aggregates and value objects
while holding the transport and persistence choices fixed. Evaluate a design
derived from the pilot on fresh tasks.
