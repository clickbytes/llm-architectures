# How is the large Stockroom built?

The small services hold 160 to 260 lines, so an agent can read them whole. The large ones add
the rest of a company around the same inventory: about 100,000 lines in each design. These
rules were fixed on 2026-12-27 before any large code existed. A change after the first
session needs a new decision.

## What both designs share

1. One specification lists business areas, their entities and the operations of each entity. A
   generator turns it into both designs. Both expose the same routes with the same SQL,
   status codes and bodies.
2. The inventory area keeps its five routes, its behavior and the text of the small service. It
   grows by the same rule as every other area, so stock, reservations and history gain as
   many operations as other entities have.
3. No added operation does what a task card asks: no filter of the movement history by SKU, no upper bound of a
   quantity in inventory, no reserved sum, no reason, no idempotency key and no batch.
4. Names overlap as they do in companies. Other areas also have reservations, histories, stock-like
   counts and limits. Routes differ.
5. `Contracts.cs`, `Storage.cs` and the project file stay as they are in the small service. Each further area
   has one file with its contracts and one with its tables. These files are identical in both designs.
6. An entity has 10 to 18 operations: read one, list, list by state, search, create, edit of
   single fields, state changes, counts, sums and its own history. The operations of an entity vary with its
   fields and states, so that files are not copies of each other with other names.
7. No comments, padding, dead code or generated-code markers.

## Layers

8. As in the small service: one endpoint file per area, one service file, one repository file
   and one model file per entity. Every operation of an entity goes to those files. Methods that
   operations can share in a repository (find, set state, add history) exist once.
9. `Program.cs` maps one line per area.

## Slices

10. As in the small service: one folder and one handler file per feature with request,
    handler, SQL and route. Cancel and dispatch stay one feature, and so do comparable pairs elsewhere.
    Folders of features lie in a folder of their area, inventory included.
11. One file per area lists the features to map. `Program.cs` maps one line per area.

## Checks before use

* Both large services compile without warnings that the small ones do not have.
* The five inventory routes pass the public probe and the equivalence contract.
* A sample of added routes from every area answers alike in both designs, writes included.
* The reference solutions of L1, L2 and the calibration card fit both designs and pass, and the unchanged services
  fail those cards.
* A reviewer who did not write the generator compares both designs with these rules and looks for
  anything that favors one of them.

## Known limits

One specification and one generator produce the code, so it is more regular than code
written by many people over years. The number of operations per entity decides how long layered
files become. It is a choice, not a measurement, and the main reason for caution. The author of
these rules knows the hypothesis.

## As built

Measured on the output of `growth.py` as committed in f7debe4, before the first main session.

| | Layers | Slices |
|---|---|---|
| Lines, the ten of the project file included | 101,406 | 120,594 |
| Characters | 4,628,725 | 5,497,419 |
| Files | 1,172 | 4,441 |
| Median and longest service, lines | 134 and 189 | |
| Median and longest repository, lines | 132 and 189 | |
| Median and longest handler, lines | | 26 and 54 |
| Hash of the sources given to sessions | c4a4f49ab929 | baa5707bf640 |

64 areas, 325 entities and 4,540 routes. Slices are 19% longer because each handler repeats its opening and reading
of rows. The middle size of the series holds the grown inventory area alone: 912 lines in 16 files in layers and 1,062 in 47 in slices.

| Check | Result |
|---|---|
| Compiler | No warnings in either design |
| Same requests to both services, `growth.py --compare` | 37,946 requests, 0 differences. Every route succeeded at least once. |
| `benchmark.equivalence` on the inventory routes | 282 steps, 0 differences |
| Public probe with restart | Passed by both |
| Reference solutions of all seven cards, two gradings each | 14 of 14 accepted |
| Unchanged services on CAL, L1 and L2 | 6 of 6 refused, with regression passed |
| Independent review | Nothing found that favors a design on L1 or L2 |

Where the rules were not met to the letter. The SQL text differs in places, because slices send some pairs of statements as one command. The three grown
inventory repositories gained one `using` line and a private read helper. The comment in the small `DbSession.cs` stayed.

Choices that may favor a design. A shared read helper shortens layered repositories, while slices repeat the loop. State changes are written out in
layered services, which lengthens them. Operations stand in random order within a file. Slice names hold the entity, method names in layers do not.
A broad search returns more text in slices: "history" gives 365k characters against 158k, `"/history` 2.0k against 1.6k.
