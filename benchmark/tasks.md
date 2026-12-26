# Pilot task cards

Draft HTTP contract. Provide the common instructions and only the assigned
card to each agent. Hold the evaluator, reference code and additional test
inputs outside the workspace. Freeze prompt bytes before calibration.

## Common instructions

Implement the requested change in the supplied C# service. Follow its design,
add Python standard library regression tests under tests/ in the workspace
and run the public tests with the stockroom-test command.
Preserve unrelated behavior.
Leave the patch in the workspace. Do not edit the evaluator or its inputs.

All bodies use JSON. SKU identifiers are case-sensitive. The baseline offers
GET /stock/{sku}, GET /history, POST /reservations with sku and positive integer
quantity, POST /reservations/{id}/cancel and POST /reservations/{id}/dispatch.
Creation returns 201 with an id. Cancellation and dispatch return 204.
Unknown stock returns 404, malformed input 400 and insufficient stock 409.
Rejected operations leave inventory and history unchanged. Every test starts
from an isolated database. Use the existing transaction and time conventions.

## L1 — History filter

Support GET /history?sku=A12. Match the entire SKU exactly. Unknown SKUs
return 200 with an empty array. An empty parameter returns 400. Without the
parameter keep the original response. Preserve relative order of matches.

## L2 — Reservation limit

POST /reservations accepts at most 50 units. Reject larger quantities with
400 before checking availability. Preserve existing behavior for 1 through
50, including insufficient stock and unknown SKUs.

## K1 — Reserved stock

Add integer reserved to GET /stock/{sku}. Sum only active reservations for
this SKU. Return zero when none exist. Keep available unchanged in meaning.
After cancellation or dispatch remove that amount from reserved exactly once.

## K2 — Cancellation reason

Allow an optional JSON body with string reason on the cancellation endpoint.
Trim surrounding whitespace. Accept 1 to 120 ASCII printable characters after
trimming. Reject invalid supplied reasons with 400. Missing body or field
remains valid. Add reason only to the matching cancellation history entry
when supplied. Preserve it across restart.

## S1 — Safe retries

Support an optional nonempty Idempotency-Key header on POST /reservations.
Keys are case-sensitive and global to the service. Replay the original 201
body for the same key, SKU and quantity, including concurrent requests and
retries after restart. Persist only successful keys. Return 409 on reuse
with changed arguments. Record exactly one reservation and movement.
Requests without a key retain their original semantics.

## S2 — Atomic batch

Add POST /reservations/batch accepting {"items":[{"sku":"A12","quantity":2}]}.
Require a nonempty array of unique SKUs with positive integer quantities.
Reject malformed or duplicate entries with 400, unknown SKUs with 404 and
insufficient stock with 409 in that priority order. Return 201 with an ids
array in request order. Each line creates a normal reservation and movement.
Commit all lines together or none. Concurrent requests must never oversell.
