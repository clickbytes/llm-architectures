# C# implementation catalogue

One directory per implementation in this repository. These are planned designs.

| Pilot directory | Design |
|---|---|
| layered | Group endpoints, services and repositories by technical responsibility. |
| vertical-slice | Place endpoint, validation and handler together per use case. |
| modular-monolith | Keep slices and add Warehouse, Reservations and History modules with explicit C# contracts. |
| moduleapps | Keep those boundaries and use ModuleApps registration and in-process messaging. |

Expansion candidates include Minimal API with inline logic, Transaction Script,
Clean, Onion, Hexagonal, tactical DDD, CQRS, CQRS with Event Sourcing,
event-driven messaging, microservices, Functional Core with Imperative Shell
and a design derived from the results.

These approaches overlap. For example, compare tactical DDD against the same
modular baseline by moving stock invariants into aggregates and value objects
while holding the transport and persistence choices fixed. Evaluate a design
derived from the pilot on fresh tasks.
