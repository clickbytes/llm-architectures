# LLM-Friendly Architectures

clickbytes

<!-- version -->

## Abstract

Vertical slices are said to suit coding agents because one feature lies in one place. We measured whether they save tokens compared with layers, and whether that saving
grows with the code base. One agent, Claude Code with Claude Sonnet 5.6, solved the same tasks on a C# service in both designs in 232 graded sessions, 160 of which decide the main comparison.
Forecasts and the decision rule were committed first. Slices used 4% fewer tokens (95% interval 8% fewer to 0%) on a service of about 180 lines and 8% more (1% fewer to 17% more) on one of about 111,000. By the
rule this speaks against an advantage that grows with size in a way that matters. The two deciding tasks pointed in opposite directions on the large service, so the average says little about other
tasks. The agent did read less source in slices there, but it received longer file lists and more search results. Paths are longer in slices. With
shorter paths and unchanged contents slices used 10% fewer tokens (1% to 18%) in a further series, and the comparison with layers stayed undecided. A session on the large service used 2.5 to 2.8 times as many tokens as on the small one. In a second series of 96 sessions on the large services, a command that prints the code on the path
of one route cut the tokens by 41% (33% to 48%) in both designs alike, and a general code index saved none. So navigation mattered more than the design. These tasks name their route, which is the best case for such a
command. Eighteen further local tasks told in business words showed no difference, but the interval allows 16% more to 15% fewer tokens in slices. The code is generated, and one agent and short tasks decide nothing about architectures in general.
