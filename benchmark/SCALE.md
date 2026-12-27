# Can a 20% saving show up at this scale?

Not through one reading of the source, if each request carries more than about
5.5k tokens of fixed overhead. Fewer turns could do it. Overhead and turns are
unmeasured here, so this is a bound under assumptions, not a forecast.

## Source reads, equal turns

Largest fixed overhead H at which slices could save 20% (o200k_base), when each
design reads the whole service or only its touched files:

| Layers read / slices read | L1 | L2 | L mean | L bound, H = 5k / 10k |
|---|---|---|---|---|
| whole / whole | none | none | none | 4.2% / 2.4% |
| touched / touched | 637 | none | 194 | 2.0% / 1.0% |
| whole / touched | 5,877 | 5,087 | 5,482 | 21.5% / 12.2% |
| touched / whole | none | none | none | -19.5% / -10.1% |

More turns or history cannot exceed these bounds. In cl100k_base row three is
5,777, 4,992 and 5,384. That row assumes slices make agents read less, which is
untested. If both designs read everything k times, limits rise at most k-fold.
If layers read the whole service twice and slices read only their touched files
once, the L limit is 12,074. [D-0004](../decisions/D-0004.md) uses that case. If slices
read their whole service once, it is 6,349.

Touched files favor slices: 444 tokens over L1 and L2 against 652 in layers (435
and 642 in cl100k_base). This number follows the layout of one service more than
the architecture. The first layered service held rules in endpoints and led with 323.
Its rewrite at 379109a kept history with reservations and needed 990. A separate
history service, since 0f33a4e, needs 652. All describe one reference patch per card, not
what agents open.

## Turns, equal source

Slices need about 2 fewer turns of 10, 3 to 4 of 20, or 5 to 8 of 40. Reference
patches touch two fewer files on L1 and none on L2. If each extra file costs two
turns and H is at least 5k, L saves 20% to 26% at T = 10 but 10% to 15% at T = 20.

## Service size

At T = 20 and H = 10k, layers must read 2.9k to 5.5k tokens (1.8 to 3.3 times
today's service) if slices read only today's touched files, or 7.0k to 13.9k if
slices read half as much as layers.

## Detection

With six accepted sessions per design and a true 20% saving, a 95% interval
excludes zero in 92%, 40%, 21% and 10% of simulations at 10%, 20%, 30% and 50%
session variation. It clears 20% in about 2%: confirming "at least 20%" needs a
larger true saving. Two tasks cannot support task resampling.

## Assumptions

Source is read once as whole files, after the first request, and never compacted.
Partial reads could lift the L limit toward 6,592. Line numbers and tool wrappers
around source are not counted. H includes
the prompt. Ranges run from no other history to 300 output and 700 log tokens
per turn. Simulated totals are lognormal with equal effects per card.

```sh
python -B -m benchmark.scale
python -B -m unittest benchmark.test_scale
```

Options `--overhead`, `--turns`, `--output` and `--logs` replace assumptions.

## Options for the author

| Option | Cost |
|---|---|
| Larger baseline | Rebuild services, references and checks. Helps only if layered agents read the extra code. |
| Exclude fixed overhead | Needs H per run. No longer total usage. History still dilutes savings. |
| Measure H and turns in E000 first | Delay. Chosen in [D-0004](../decisions/D-0004.md). |
| Keep the design | 144 trials, possibly a null or inconclusive L result. |
