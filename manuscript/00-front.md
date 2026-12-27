# LLM-Friendly Architectures

clickbytes

<!-- version -->

## Abstract

Vertical slices are said to suit coding agents because one feature lies in one place. We measured whether they save tokens compared with layers, and whether that saving
grows with the code base. One agent, Claude Code with Claude Sonnet 5.6, solved the same tasks on a C# service in both designs, at about 180 and about 111,000 lines, in 232 graded
sessions. Forecasts and the decision rule were committed first. Slices saved 4% (95% interval 0% to 8%) at the small size and -8% (-17% to 1%) at the large one, which speaks against an
advantage that grows with size. The two deciding tasks pointed in opposite directions there. On the large service the agent read less than half as much source in slices but received more file lists and
search results. Longer paths in slices may account for this, so the result may be about names and not about design. A session cost 2.5 to 2.8 times as much on the large service as on the small one. The code is
generated, and one agent and two short tasks decide nothing about architectures in general.
