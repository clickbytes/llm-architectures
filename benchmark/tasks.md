# Pilot task cards

Draft HTTP contract. Provide the common instructions and only the assigned
card to each agent. Hold the evaluator, reference code and additional test
inputs outside the workspace. Freeze prompt bytes before calibration.

## Common instructions

Implement the requested change in the supplied C# service. Follow its design,
add Python standard library regression tests under tests/ in the workspace
and run the public tests with the stockroom-test command.
That command also runs unittest files named tests/test*.py. It sets STOCKROOM_URL to a
running service whose fresh database all tests share, and STOCKROOM_APP to an
executable that starts another one when given --urls=http://127.0.0.1:PORT in an
empty working directory.
Preserve unrelated behavior.
Leave the patch in the workspace. Do not edit the evaluator or its inputs.

All bodies use JSON. SKU identifiers are case-sensitive. The baseline offers
GET /stock/{sku}, GET /history, POST /reservations with sku and positive integer
quantity, POST /reservations/{id}/cancel and POST /reservations/{id}/dispatch.
Creation returns 201 with an id. Cancellation and dispatch return 204.
Unknown stock returns 404, malformed input 400 and insufficient stock 409.
Rejected operations leave inventory and history unchanged. Every test starts
from an isolated database. Use the existing transaction conventions. State
survives a restart. Completing an unknown reservation returns 404 and an already
completed one 409. You need not support databases created by earlier versions.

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
trimming, from space through tilde. Reject any other supplied value, including
null, with 400. A missing body or field remains valid. Include reason only in the
cancellation history entry that received one and omit the field from all others.
Preserve it across restart.

## S1 — Safe retries

Support an optional Idempotency-Key header on POST /reservations. Reject an
empty value with 400.
Keys are case-sensitive and global to the service. Replay the original 201
body for the same key, SKU and quantity, including concurrent requests and
retries after restart. Persist only successful keys. Return 409 on reuse
with changed arguments, including concurrent requests. Record exactly one
reservation and movement.
Requests without a key retain their original semantics.

## S2 — Atomic batch

Add POST /reservations/batch accepting {"items":[{"sku":"A12","quantity":2}]}.
Require a nonempty array of unique SKUs with positive integer quantities.
Reject malformed or duplicate entries with 400, unknown SKUs with 404 and
insufficient stock with 409 in that priority order. Return 201 with an ids
array in request order. Each line creates a normal reservation and movement.
Commit all lines together or none. Concurrent batch and single reservations
must never oversell.
