# Can a 20% saving show up at this scale?

Not through one reading of the source, if each request carries more than about
4.6k tokens of fixed overhead. Fewer turns could do it. Overhead and turns are
unmeasured here, so this is a bound under assumptions, not a forecast.

## Source reads, equal turns

Largest fixed overhead H at which slices could save 20% (o200k_base), when each
design reads the whole service or only its touched files:

| Layers read / slices read | L1 | L2 | L mean | L bound, H = 5k / 10k |
|---|---|---|---|---|
| whole / whole | none | none | none | 1.1% / 0.6% |
| touched / touched | 313 | none | none | -1.2% / -0.6% |
| whole / touched | 5,037 | 4,247 | 4,642 | 18.9% / 10.6% |
| touched / whole | none | none | none | -23.4% / -11.9% |

More turns or history cannot exceed these bounds. In cl100k_base row three is
4,957, 4,172 and 4,564. That row assumes slices make agents read less, which is
untested. If both designs read everything k times, limits rise at most k-fold.
If layers read the service twice and slices read once, the L limit is 10,394.

Touched files favor layers: 323 tokens over L1 and L2 against 444 in slices (316
and 435 in cl100k_base). Slices win L1 and lose L2. This describes one reference
patch per card, not what agents open.

## Turns, equal source

Slices need about 2 fewer turns of 10, 3 to 4 of 20, or 5 to 8 of 40. Reference
patches touch two fewer files on L1 and none on L2. If each extra file costs two
turns, L saves 20% to 29% at T = 10 but 10% to 17% at T = 20.

## Service size

At T = 20 and H = 10k, layers must read 2.9k to 5.5k tokens (2.0 to 3.8 times
today's service) if slices read only today's touched files, or 7.0k to 13.9k if
slices read half as much as layers.

## Detection

With six accepted sessions per design and a true 20% saving, a 95% interval
excludes zero in 92%, 40%, 21% and 10% of simulations at 10%, 20%, 30% and 50%
session variation. It clears 20% in about 2%: confirming "at least 20%" needs a
larger true saving. Two tasks cannot support task resampling.

## Assumptions

Source is read once as whole files, after the first request, and never compacted.
Partial reads could lift the L limit toward 5,752. Line numbers and tool wrappers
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
| Measure H and turns in E000 first | Delay. Results lack a request count. Fix the rule first. |
| Keep the design | 144 trials, possibly a null or inconclusive L result. |
