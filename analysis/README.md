# Analysis guide

How a reader reproduces each number. Every calculation the records or the manuscript quote has a row here: the claim, the script, its inputs, the command and what a run verifies. For a new or revised calculation, update its row in the same change.

## Rules for a calculation

- **Every random computation takes an explicit seed**, written in the script and in the iteration's method.
- **A table is written by its script and never typed.** A test regenerates it and compares it with the saved file; where a second implementation can check the result, it checks the newly generated table, not the saved one.
- **A figure that displays data is generated from the data**, not drawn.
- **An input records where it came from**: its source, its version or access date, and a checksum. Inputs that are not committed are listed in [`data/inputs.tsv`](../data/inputs.tsv).
- **A number is quoted with its denominator, its unit and its date.** A number with a time in it names what the time was.
- **Examples and self-tests are labelled as such**, and a missing input is named, not worked around.

## Guide

One table row per calculation, with these columns: the claim, the script, its inputs, the command, and what a run verifies.


| Record | Script | Inputs | Command and check |
|---|---|---|---|
| I-0001, exploratory context sizes | benchmark/context_cost.py and private reference transforms | Baseline 0f33a4e and checksummed inputs in data/inputs.tsv | [Reproduction steps](../benchmark/CONTEXT.md) check the published measurements and their scope. |
| Q-0003, limits on a 20% saving | benchmark/scale.py | benchmark/reference-context.csv, assumed overhead, turns and variation, seed 42 | `python -B -m benchmark.scale` prints every number in [SCALE.md](../benchmark/SCALE.md). `benchmark.test_scale` checks the algebra by hand-computed cases. |
| Q-0003, client overhead | benchmark/standin.py | Request logs of Codex CLI 0.180.0 and Claude Code 2.1.358 against a local stand-in, kept outside the repository, and the prompt of L1 | `python -B -m benchmark.standin measure LOG --prompt PROMPT --ranks RANKS` prints the counts in [OVERHEAD.md](../benchmark/OVERHEAD.md). `benchmark.test_standin` checks replay and counting. |
| Q-0003, reading steps | benchmark/navigation.py | Services at cc183b8, task cards, overhead from OVERHEAD.md, private names of edited files | `python -B -m benchmark.navigation` with the options in [NAVIGATION.md](../benchmark/NAVIGATION.md) prints its tables. `benchmark.test_navigation` checks steps and totals by hand-counted cases. |
| Q-0004, printed tokens of three tools | benchmark/tooling.py | Services at cc183b8, CodeGraph 1.6.7, RTK 1.4.0, the stockroom command, private places of edits, saved logs | `python -B -m benchmark.tooling` with the options in [TOOLING.md](../benchmark/TOOLING.md) prints its tables. `benchmark.test_tooling` checks readers, growth and accounting. |
| Q-0003, reading in a recorded session | benchmark/reading.py | Event stream, staged sources and, for Codex, the session file | `python -B -m benchmark.reading AGENT STAGED < events.jsonl`. Checked by `benchmark.test_reading` and on 36 recordings with a known script. |
| I-0002, mechanical reader and searches | benchmark/pilot_reader.py | Small services at a commit, large ones from benchmark/growth.py | `python -B -m benchmark.pilot_reader` prints [size-reader.csv](results/size-reader.csv). `python -B -m benchmark.pilot_figures --reader analysis/results/size-reader.csv analysis` draws size-reader.png. The reader is `tooling.guided`, checked by `benchmark.test_tooling`. |
| I-0002, size series | benchmark/pilot.py, pilot_steps.py, pilot_analysis.py, pilot_tables.py, pilot_figures.py | [size-sessions.csv](results/size-sessions.csv) with one row per session and [size-steps.csv](results/size-steps.csv) with one row per request, both derived from event streams that stay private because they name the account | `python -B -m benchmark.pilot_tables analysis/results` prints [pilot.md](results/pilot.md), seed 1, 10,000 draws. `python -B -m benchmark.pilot_figures analysis/results/size-sessions.csv analysis` draws size-tokens.png and size-savings.png. `benchmark.test_pilot_tables` compares the saved tables with new ones, `benchmark.test_pilot_analysis` checks the estimates on sessions with known effects. |
| I-0003, tool series | The same scripts | [tool-sessions.csv](results/tool-sessions.csv) and [tool-steps.csv](results/tool-steps.csv) | The same command prints the tables. `python -B -m benchmark.pilot_figures --tools analysis/results/tool-sessions.csv analysis` draws tool-tokens.png and tool-received.png. |
| I-0004, path series | The same scripts | [path-sessions.csv](results/path-sessions.csv) and [path-steps.csv](results/path-steps.csv) | The same command prints the tables. `python -B -m benchmark.pilot_figures --paths analysis/results/path-sessions.csv analysis` draws path-tokens.png and path-received.png. |
| I-0006, varied tasks | `python -B -m benchmark.varied` draws and verifies the tasks, the same scripts run and measure | [varied-sessions.csv](results/varied-sessions.csv) and [varied-steps.csv](results/varied-steps.csv) | The same command prints the tables. `python -B -m benchmark.pilot_figures --varied analysis/results/varied-sessions.csv analysis` draws varied-tokens.png. |
| C-0001, differential comparison | benchmark/equivalence.py | Four published services | `python -B -m benchmark.equivalence --apps ROOT --port 5300` exits with 0 when no difference falls inside the HTTP contract. `benchmark.test_equivalence` injects differences it must report. |

## Simulations

A simulation lives in `simulations/<model>/` with a README that states the question it answers, its parameters, the command and the check. Report what the model shows and how sensitive that is to its parameters separately from empirical support: a simulation changes the status of no observation.
