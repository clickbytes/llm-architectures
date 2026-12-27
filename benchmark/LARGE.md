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
