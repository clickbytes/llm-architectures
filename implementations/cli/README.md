# The stockroom command

Shows a service and extends one built like [reflective](../dotnet/README.md). It compiles
the service, loads the assembly and inspects it by reflection, so its answers cannot
lag behind the code. It is a candidate for the tooling series in
[STUDY.md](../../STUDY.md#series-after-the-pilot) and plays no part in the pilot.

```console
$ stockroom create rule Reserve Limit 400 "At most 50 units" "input.Quantity <= 50" --after Valid
Reserve  Features/Reserve.cs
  400 Valid: The SKU is present and the quantity is positive
  400 Limit: At most 50 units
  404 Known: The SKU exists
  409 Enough: Enough units are available
  POST /reservations -> Post(ReservationInput input { string? Sku, int Quantity }, Work work): Reserve units of one SKU
$ stockroom call 'POST /reservations {"sku":"A12","quantity":51}' 'GET /history'
400
200 []
```

| Command | Effect |
|---|---|
| `map [FEATURE]` | Features with their file, rules in the order they run, and routes. |
| `show FEATURE` | Source of one feature. |
| `trace ['VERB PATH']` | Files and lines that a route runs through, or those of every route. |
| `read 'VERB PATH'` | Source of the methods, records and constants on that path, with the line numbers it shows of each file. A route may omit types, as in `{id}`. `startup` stands for the path from the entry point to schema and registration. |
| `check` | Compile and start the service, which rejects unusable rules and routes. Print errors only. |
| `create request NAME VERB PATH "TEXT" [FIELD:TYPE ...]` | New feature with typed fields from the body, or from the query for GET and DELETE. It answers 501 until written. |
| `create rule FEATURE NAME STATUS "TEXT" "CONDITION"` | New check before the routes of a feature. `--first` or `--after RULE` sets its place, `--for ROUTE` limits it. |
| `call 'VERB PATH [HEADER:VALUE ...] [JSON]' ...` | Send requests to a service with a fresh database. `restart` keeps the data. |

`trace` and `read` need no attributes and work on all designs here without changes to
them. They find routes in the `Map` calls of the compiled service, follow its method
calls and message handlers, and take places from its debug symbols. A call through an
interface leads to every class that implements it. They show what runs, not what
a new feature needs to add. These are left out without a warning:

* Constants that are not text, because the compiler copies their value into the user.
* Endpoint filters, and calls chosen by name or by a delegate from elsewhere.
* Routes from `Map` and `MapMethods` without a `[Route]` attribute, and all but the last path of a loop.
  A route in a `MapGroup` appears without the prefix of its group, an interpolated path without its values.

A handler has to read its rows before it returns. A reply body that still reads through
`Work` fails with status 500.

`create` runs `check` and takes the change back if that fails. Commands with the same build
directory take turns. Run the command in the directory of `Stockroom.csproj`. `STOCKROOM_BUILD` moves its build output out of the
system's temporary directory. `STOCKROOM_RESTORE` replaces the package sources.
In the [large services](../../benchmark/LARGE.md) `startup` prints the whole schema, 0.7 to 1.7 MB, so it is of no use there.
For an unknown route the command names the 12 nearest.
Git Bash on Windows rewrites arguments that start with `/`. Set `MSYS_NO_PATHCONV=1` there.

Publish the tool and run its tests against a copy of the service, with `TEMP` on NTFS. On an exFAT drive, which keeps
file times to two seconds, tests of `create` failed.

```sh
dotnet publish implementations/cli/stockroom.csproj -c Release -o TOOL
python -B implementations/cli/check.py TOOL/stockroom.dll
```
