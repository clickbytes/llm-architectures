# The stockroom command

Shows and extends a service built like [reflective](../dotnet/README.md). It compiles
the service, loads the assembly and reads the attributes of its features by reflection,
so its answers cannot lag behind the code. It is a candidate for the tooling series in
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
| `check` | Compile and validate. Print errors only. |
| `create request NAME VERB PATH "TEXT" [FIELD:TYPE ...]` | New feature with a typed input. It answers 501 until written. |
| `create rule FEATURE NAME STATUS "TEXT" "CONDITION"` | New check before the routes of a feature. `--first` or `--after RULE` sets its place, `--for ROUTE` limits it. |
| `call 'VERB PATH [HEADER:VALUE ...] [JSON]' ...` | Send requests to a service with a fresh database. `restart` keeps the data. |

`create` compiles the result and takes the change back if that fails. Run the command in
the directory of `Stockroom.csproj`. `STOCKROOM_BUILD` moves its build output out of the
system's temporary directory. `STOCKROOM_RESTORE` replaces the package sources.

Publish the tool and run its tests against a copy of the service:

```sh
dotnet publish implementations/cli/stockroom.csproj -c Release -o TOOL
python -B implementations/cli/check.py TOOL/stockroom.dll
```
