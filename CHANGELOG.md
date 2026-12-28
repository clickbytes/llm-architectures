# Changelog

What changed in what a reader is given, by version. Every entry says which way it cut for the hypothesis: `[for]`, `[against]` or `[neutral]`. A reader is told to weigh the authors' judgement by that ratio, and `python research.py stat` counts it. An entry says what was overturned, not only what was added.

Version numbers: `0.Y.Z`, where `Y` is the iteration and `Z` an erratum to it. Whether the formulation in HYPOTHESIS.md changed is not in the number: a decision record says so, and [VERSIONS.md](VERSIONS.md) shows it. `1.0.0` is reserved for the first formulation with explicit assumptions, its core claims derived, and at least one falsifiable prediction that was not put in by hand. Tooling and rules take no number. A version is in progress until this file has a section for it.

## Unreleased

- [against] First sessions with a real agent, 232 of them. Slices saved 4% of the tokens at 180 lines and -8% at 111,000, so size does not bring their advantage out. This overturns the forecast of 5% to 25% and the idea that small services hide the effect.
- [against] In the large service an agent reads less than half as much source in slices, and file lists and search results use that saving up. Long paths may be the reason.
- [for] On the large services a command that prints the code of one route cut the tokens of a session by 41% (33% to 48%) in both designs. The forecast of 20% to 45% held. The tasks name the route, which is its best case.
- [against] Over 18 local tasks told in business words without a route slices and layers cost the same, 1% (-16% to 15%). Inconclusive by the rule, but the 20% of the hypothesis lie outside the interval. This removes the objection that all results rest on two tasks.
- [for] Changes that spread over several features cost slices no more than layers, 3% (-23% to 23%) over 6 tasks. This overturns the forecast of a loss of 5% to 35%.
- [neutral] Shorter paths with unchanged contents cut the tokens of slices by 10% (1% to 18%). That explains about what slices lost in the large service. Level with layers, 3% (-7% to 12%), is not a saving of 20%.
- [against] Fresh sessions repeat the size result in the large service: -8% (-20% to 1%), again with the loss on L2.
- [against] CodeGraph saved no tokens there (-9%, -23% to 2%). Its first answer never showed the method to change.
- [neutral] The two deciding tasks disagree at the large size, 7% and -25%. A comparison of designs needs more tasks before more repetitions.
- [neutral] The four services agree on 220 HTTP steps on Windows and Linux. Before the repairs ModuleApps returned other field names, and no service could start in the trial container.
- [for] The layered service now keeps its rules in services, so its patches for L1 and L2 touch 652 tokens of source against 444 in slices. Before that, layers led with 323. One moved class changed the gap from 546 to 208, so this follows a layout more than an architecture.
- [against] Client overhead is measured at 4.4k to 12.3k tokens per request without the prompt. A 20% saving through one reading of the source is out of reach for Codex and an extreme case for Claude Code. This overturns the forecast of 8k to 20k for Claude Code.
- [neutral] A model prices six ways of reading at the measured overhead. With 8 working requests slices save 1% to 3% on local changes if the whole service is opened at once, 10% to 16% if names are followed from file to file, and 27% if each request opens one file. Nobody has observed yet how agents read these services.
- [against] At the present size reading a whole service at once is cheaper than following names, and then the design hardly shows. The pilot may show no difference because its services are small.
- [neutral] CodeGraph, RTK and a reflective command print less than the source they replace, but none can save much at this size. Three forecasts about CodeGraph and RTK failed.
