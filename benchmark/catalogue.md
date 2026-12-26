# Stockroom feature catalogue

The six pilot contracts remain in [the pilot task cards](tasks.md). The catalogue
IDs map to those contracts and identify proposals for a later series. The
fourteen reserve drafts need independent acceptance cases, reference solutions
and validation before scheduling. The examples below are public illustrations.

Each draft starts from a fresh copy of the Stockroom baseline identified in
its starting point. For an isolated draft prompt, use the
[common instructions](tasks.md#common-instructions) and the assigned card's
starting point and requirements. Keep this catalogue, other cards and evaluator
materials outside the agent workspace. Every example begins with a fresh
database containing A12 with 100 units and B34 with 2 units unless it supplies
other setup.

## Existing pilot contracts

| Catalogue ID | Pilot card | Starting point |
|---|---|---|
| F01 | [L1 — History filter](tasks.md#l1--history-filter) | Baseline history endpoint and movement order. |
| F02 | [L2 — Reservation limit](tasks.md#l2--reservation-limit) | Baseline reservation validation and availability checks. |
| F06 | [K1 — Reserved stock](tasks.md#k1--reserved-stock) | Baseline stock endpoint, reservation states and quantity accounting. |
| F07 | [K2 — Cancellation reason](tasks.md#k2--cancellation-reason) | Baseline cancellation, history and persistence. |
| F12 | [S1 — Safe retries](tasks.md#s1--safe-retries) | Baseline reservation endpoint and write transaction. |
| F13 | [S2 — Atomic batch](tasks.md#s2--atomic-batch) | Baseline single reservation and write transaction. |

## Reserve drafts

### F03 — History sorting

**Starting point.** Baseline history endpoint and persisted movement order.

**Requirements.** Add optional `order=asc` or `order=desc` to `GET /history`.
Sort by the order in which the movements were recorded. Omission retains
ascending order. Empty, unrecognized or repeated `order` is a 400.
Preserve the response array and the fields on each movement.

**Example acceptance.** Reserve A12, then B34, then cancel the A12 reservation.
Descending order returns the cancellation, the B34 reservation and the A12
reservation. Ascending and omitted order return the original sequence.

### F04 — History pagination

**Starting point.** Baseline history endpoint and persisted movement order.

**Requirements.** Add optional `offset` and `limit` to `GET /history`. The
offset is a zero-based nonnegative integer and defaults to zero. A supplied
limit is an integer from 1 through 100. Reject empty, repeated and invalid
values with 400. Apply the window to the original order and return the same
JSON array shape. An offset beyond the final row returns an empty array.
Omitting both parameters returns the original response.

**Example acceptance.** After three movements, `?offset=1&limit=1` returns the
second movement. With the same history, `?offset=3` returns an empty array and
`?limit=0` returns 400.

### F05 — SKU search

**Starting point.** Baseline SKU lookup and reservation-adjusted availability.

**Requirements.** Add `GET /stock?prefix=A`. Require one nonempty prefix.
Match SKU prefixes literally and case-sensitively. Return a JSON array of
stock responses in ordinal SKU order, with an empty array for no matches.
Keep exact SKU lookup at `GET /stock/{sku}`.

**Example acceptance.** After reserving 3 units of A12, `?prefix=A` returns
`[{"sku":"A12","available":97}]`. Prefixes `a` and `%25` (an encoded `%`) match nothing.
An empty or missing prefix returns 400.

### F08 — Reservation expiry deadline

**Starting point.** Baseline reservation creation, cancellation and dispatch.

**Requirements.** Accept an optional `expiresAt` UTC timestamp ending in
`Z` on reservation creation. A supplied timestamp must be strictly in the
future at creation. Reject a malformed, null or elapsed timestamp with 400.
Persist the deadline and use a controllable clock for tests. At or after the
deadline, dispatch returns 409. The reservation keeps holding its units until
explicitly cancelled. Cancellation and requests without a deadline retain
their baseline behavior.

**Example acceptance.** Create a reservation for 2 units of B34 with a
deadline one minute ahead. Restart the app and advance the clock to the
deadline. Dispatch returns 409 and availability remains zero. Cancellation
returns 204 and restores availability to two.

### F09 — Partial dispatch

**Starting point.** Baseline reservation quantities and dispatch/cancellation
transactions.

**Requirements.** Allow an optional positive integer `quantity` on dispatch.
An omitted body or field dispatches all remaining units. A supplied invalid
quantity returns 400. A quantity above the remaining units of an active
reservation returns 409. Ship that portion and log one `dispatch` movement
with the shipped `quantity`. The reservation stays active until its
remaining quantity reaches zero. Cancellation releases only the unshipped
units. Persist partial progress and apply all bookkeeping atomically.

**Example acceptance.** Reserve 6 units of A12 and dispatch 2. Availability
remains 94. After restart, dispatching 5 more returns 409 and records no
movement. Cancellation restores availability to 98.

### F10 — Inventory correction

**Starting point.** Baseline on-hand stock, active reservations and movement
history.

**Requirements.** Add `POST /stock/{sku}/corrections` with integer `onHand`
and nonempty string `reason`. The count is nonnegative. Reject invalid input
with 400, an unknown SKU with 404, and a count below the aggregate quantity
held by active reservations with 409. Set physical on-hand stock to the
supplied count and append a correction movement containing the previous
count, new count and reason. The history entry uses action `correction`
and an integer correction ID in the existing `id` field. Return 204.
Commit the stock update and movement together.

**Example acceptance.** Reserve 4 units of A12 and correct on-hand stock to
6. Availability becomes 2. A later correction to 3 returns 409, leaving
availability and history unchanged.

### F11 — Transfer to overflow

**Starting point.** Baseline stock and reservation transactions. Add one
fixed overflow location as part of this card, initially empty.

**Requirements.** Add `POST /stock/transfers` with a known `sku` and positive
integer `quantity`, from the baseline warehouse to overflow. Reject malformed
requests with 400, unknown SKUs with 404 and insufficient source availability
with 409. Atomically reduce source stock, increase overflow stock and record
one `transfer` movement with an integer transfer ID and the quantity. Return
204. Add `GET /overflow/stock/{sku}` returning the usual stock response for a
known SKU, including zero before its first transfer, and 404 for an unknown SKU.

**Example acceptance.** Reserve 1 unit of B34, then attempt to transfer 2.
The transfer returns 409 and overflow stays at zero. Transferring 1 returns
204, leaving zero available at the source and one in overflow after restart.

### F14 — Stock balance history

**Starting point.** Baseline stock accounting and the movement write paths
for reservation, cancellation and dispatch.

**Requirements.** Add `GET /stock/{sku}/history` for a known SKU, returning
its new balance entries in movement order. Each entry contains the
reservation `id`, movement `action` and integer `availableAfter`. Record the
snapshot in the same transaction as the movement. Entries start when this
feature is enabled. Return an empty array for a known SKU without entries
and 404 for an unknown SKU. Preserve `GET /history`.

**Example acceptance.** Reserve 5 units of A12, dispatch the reservation,
reserve 2 more units and cancel the second reservation. The snapshots are
95, 95, 93 and 95, in that order, including after restart.

### F15 — Automatic expiry release

**Starting point.** Baseline reservation transitions. This card supplies its
own deadline input and release rules.

**Requirements.** Accept optional future UTC `expiresAt` ending in `Z` on
creation and persist it. Reject invalid supplied timestamps with 400. Run a
release pass at startup and periodically while running. At or after the
deadline the pass changes each still-active expired reservation to an
expired state, releases its units and records one `expire` movement
atomically. Dispatch and cancellation return 409 for an elapsed deadline,
including while the release pass is pending. A reservation without a
deadline keeps its original behavior. Provide a controllable clock and
release trigger for deterministic tests.

**Example acceptance.** Reserve the last 2 units of B34, stop the app and
advance the clock past the deadline. Restart and let the startup pass
complete. Availability is two, dispatch returns 409, and additional release
passes leave exactly one expiry movement.

### F16 — Multiple warehouses

**Starting point.** Baseline stock, reservations and history. Treat existing
records as belonging to warehouse `main`.

**Requirements.** Support fixed warehouse codes `main` and `east`. Seed
`east` with A12 at 5 and B34 at 0. Add `GET /warehouses/{warehouse}/stock/{sku}`
and an optional string `warehouse` on reservation creation, defaulting to
`main`. Reject malformed warehouse input with 400 and unknown warehouses or
SKUs with 404. Charge reservations and dispatch to their own warehouse, and
return cancellations there. Existing reservation IDs stay global. Keep
`GET /stock/{sku}` as the `main` view and preserve the original history
response shape.

**Example acceptance.** Reserve 3 units of A12 in `east`. Availability in
`east` becomes 2 and `main` stays at 100. After restart, cancellation
restores `east` to 5.

### F17 — Reservation priorities

**Starting point.** Baseline reservation creation and active reservation state.

**Requirements.** Accept optional integer `priority` on creation with
values 0, 1 or 2 and default 0. Reject invalid supplied priorities with 400.
Add `GET /reservations/queue?sku=A12` returning the `id` and `priority` of
active reservations for the case-sensitive SKU, with higher priorities
first and original creation order within equal priorities. Unknown SKUs
return an empty array and missing or empty SKU returns 400. Persist
priorities. Priority affects queue order only.

**Example acceptance.** Create three active A12 reservations with priorities
0, 2 and 2. The queue lists the second, third and first. Dispatch the second
and restart. The queue lists the third and first.

### F18 — Partial order allocation

**Starting point.** Baseline single reservations. This card adds a separate
order endpoint with its own allocation rules.

**Requirements.** Add `POST /orders` accepting a nonempty array of unique
SKUs as `items`, each with a positive integer `quantity`. Return 400 for
malformed lines or duplicate SKUs before checking stock. An unknown SKU
returns 404 and rejects the whole request. For each known SKU reserve the
lesser of the requested and available quantities. Return 201 with a
`lines` array in request order containing `sku`, `requested`, `accepted`
and `id`, with null ID for zero allocation. If all lines allocate zero,
return 409. Commit the positive allocations and their reservation movements
together. Concurrent orders share the same stock constraint.

**Example acceptance.** Request 3 units of B34 and 1 of A12 in that order.
The accepted quantities are 2 and 1, each with a new reservation ID. Repeat
the order to get zero units and a null ID for B34, and another new one-unit
reservation for A12. An order requesting only more B34 returns 409 and
creates no movement.

### F19 — Dispatch compensation

**Starting point.** Baseline dispatch transaction and completed reservation
state.

**Requirements.** Add `POST /reservations/{id}/compensate` to reverse a
completed dispatch once. Return 404 for an unknown reservation and 409 for
an active, cancelled or already compensated reservation. Restore the
dispatched units to on-hand stock, mark the reservation as compensated and
append one `compensate` movement in the same transaction. Return 204 and
keep the original dispatch movement in history.

**Example acceptance.** Reserve and dispatch 2 units of B34, restart, and
send two concurrent compensation requests. Exactly one returns 204 and the
other returns 409. Availability returns to two with one compensation
movement.

### F20 — Concurrent stock update

**Starting point.** Baseline stock rows, reservation transactions and stock
responses.

**Requirements.** Expose a nonnegative integer `revision` on stock responses,
starting at zero for seeded and existing stock. Add
`POST /stock/{sku}/adjustments` with a signed nonzero integer `delta` and
nonnegative integer
`expectedRevision`. Return 400 for malformed input, 404 for an unknown SKU,
and 409 for a stale revision or an adjustment that would take on-hand stock
below the active reserved quantity. An accepted adjustment changes on-hand
stock, advances the revision and appends one adjustment movement atomically.
Return 200 with the new stock response. Successful reservation, cancellation
and dispatch also advance the affected SKU's revision once. Persist revisions
and accept at most one update against the same revision.

**Example acceptance.** Two simultaneous adjustments of +1 and +2 use B34's
revision zero. One returns 200 with revision one and the other returns 409.
After restart, stock reflects the winning adjustment, history has one
adjustment movement and retrying revision zero returns 409.
