# LLM-Friendly Architectures

**Do vertical slices cost a coding agent fewer tokens than layers, and does the size of the code base change that?**

A small, preregistered experiment. A real coding agent gets the same tasks on the same C# service, built in two designs and
at several sizes. Forecasts and the decision rule are committed before the sessions, and failed forecasts stay in the record.

> **So far:** not shown. Neither two tasks repeated often nor many different tasks told in business words showed that slices use fewer tokens than layers.
> The intervals still allow a modest difference in either direction.
> What did help, in both designs alike, was a command that shows the agent the code of one route. Shorter paths may help slices a little.
> One agent, short tasks and generated code are a start and no verdict on architectures.

[Paper](build/paper.md) · [Forecasts and rule](iterations/I-0002.md) · [Tables](analysis/results/pilot.md) · [Method of the large services](benchmark/LARGE.md) · [Open questions](OPEN_QUESTIONS.md)

## The question

An agent pays for everything it reads, and pays again in every later request, because the whole conversation is sent each time.
Layers spread one feature over an endpoint, a service and a repository. Slices keep it in one place.

```mermaid
flowchart TB
  subgraph Layers
    direction LR
    E["Endpoints/Inventory.cs<br/>all routes of the area"] --> S["Services/HistoryService.cs<br/>all operations of the entity"] --> R["Data/HistoryRepository.cs<br/>all its queries"]
  end
  subgraph Slices
    direction LR
    H["Features/Inventory/ListHistory/ListHistoryHandler.cs<br/>route, logic and query of one feature"]
  end
```

A small service can be read whole in one step, and then the design can hardly matter. So the question is about growth.

The hypothesis of the project, which this first experiment tests only in part:

<!-- statement -->

## Why the answer is not obvious

![Files opened by following names, and text returned by one broad search, for layers and slices at three sizes](analysis/size-reader.png)

*No model is involved here. Left: what a reader opens who starts at the route of the task and follows names. That grows several times in layers and
little in slices. Right: what comes back from a search for one common word. That grows with the whole code base, and more in slices, which
repeat the name of a feature in folder, file and type. Which side wins depends on how an agent finds its way.*

## Results

**No clear difference at either size.** The estimate is slightly in favor of slices on the small service and slightly against them on the large one. The fixed
rule reads this as speaking against an advantage that grows with size and matters. The forecast had expected such an advantage, so it failed.

![Every session as a mark, with geometric means, for two tasks, three sizes and both designs](analysis/size-tokens.png)

*Each mark is one session. Lines and numbers are geometric means. The two tasks disagree on the large service, so the average of both hides more than it shows.*

**Slices saved source and brought more search output.** On the large service the agent did read less than half as much source in slices. But it also received longer
lists of files and more search results. On one task that used up the saving, on the other it did not.

![What reached the agent before its first edit, by kind, for both designs at three sizes](analysis/size-received.png)

*The middle size holds the grown business area without the company around it. There the advantage in source is plain to see.*

![Saving of slices with intervals at both sizes, for tokens, requests, output, price and duration](analysis/size-savings.png)

*Left of zero means that slices cost more. Durations come from a loaded computer and are no evidence.*

**Part of it may be names.** Slices repeat the name of a feature in folder and file, so their paths are longer, and the agent pays for every path it is
shown. In [an experiment of its own](iterations/I-0004.md#result) the same slices with shorter paths and unchanged contents used fewer tokens. The support for that is weak, and the variant also has one folder less
per feature. Against layers the result stays undecided, and on the second task even the short paths cost more.

![Every session on the large services as a mark, for layers, slices and slices with short paths](analysis/path-tokens.png)

*Only names and folders differ between the two kinds of slices. The loss of slices on the second task came back with fresh sessions.*

All numbers are in the [tables](analysis/results/pilot.md), the outcome of every forecast is in [the record of the run](iterations/I-0002.md#result).

**Many tasks without a route showed no difference either.** In a later series every task came from another business area. Its card says what the business wants and names no file, class or existing route. On changes inside one feature the average is close to zero,
but single tasks differed a lot, so the interval is wide. For changes that spread over several features the tasks are too few to tell.

![Tokens of slices against layers for every task, by kind of task](analysis/varied-tokens.png)

*Each mark is one task, solved once in each design. Left of the line slices used fewer tokens. Black lines are group means with their intervals.*

**A tool that finds the right place helped more than either design.** In a second series the agent was told to call a tool before opening files. The project's own
`stockroom read` prints only the methods on the path of one route and saved a large part of the tokens in both designs. CodeGraph, a general code index, saved requests but no tokens. Its answers were long, and
the first one never showed the method to change.

![Every session on the large services as a mark, without a tool, with stockroom read and with CodeGraph](analysis/tool-tokens.png)

*The tasks name their route, which favors a command that starts from a route. Whether [the advice to look for the exact route](questions/Q-0007.md) would do without any tool is open.*

## Method

```mermaid
flowchart LR
  A["One specification"] --> B["Layers and slices<br/>with the same behavior"]
  B --> C["Fresh copy and<br/>fresh conversation"]
  C --> D["Agent works<br/>on one task"]
  D --> F["Hidden acceptance<br/>and regression tests"]
  D --> G["Tokens from the<br/>client's own log"]
  F --> H["Paired comparison<br/>by the fixed rule"]
  G --> H
```

| Part | Choice |
|---|---|
| Code | [Stockroom](implementations/dotnet/README.md), an inventory service in C#. The [large version](benchmark/LARGE.md) adds the rest of a company around it. Both designs answered the same scripted requests alike. |
| Tasks | Two [changes inside one feature](benchmark/tasks.md), repeated often. Four further tasks run less often and get no verdict. A [later series](iterations/I-0006.md) draws many different tasks from the generator, one session per design. |
| Agent | One configuration of Claude Code with Claude Sonnet, [pinned settings](benchmark/pins/claude-code.env), no plugins, no memory |
| Measure | All input and output tokens of a session, failed sessions included |
| Comparison | Pairs of sessions of the same task and repetition, geometric means, bootstrap intervals |
| Further series | The same large services with [navigation tools](iterations/I-0003.md#result), with [shorter paths](iterations/I-0004.md#result) and with [varied tasks](iterations/I-0006.md#result) |

## Limits

AI models wrote the code, the analysis and the text under the author's direction, and separate instances reviewed them. No person has checked the analysis independently. One agent and one model. The large services come from a generator, so they are more regular than code grown over years. The repeated tasks name the route they concern, the varied ones come from the generator of the service. The
author of the layout rules knew the hypothesis. Token counts come from the client's own log.

## State of the research

<!-- state -->

### What is happening now

<!-- now -->

### What stands

<!-- standing -->

### What has been overturned

<!-- overturned -->

### What is open, and who has to move it

<!-- open -->

### Recent versions

<!-- versions -->

## Reproduce it

The tables and figures have a row in the [analysis guide](analysis/README.md) with script, inputs and command. The analysis runs offline from the repository root:

```sh
python build.py --check                                                 # records and generated files agree
python -m unittest discover -s benchmark                                # tests of generator, runner and analysis
python -B -m benchmark.pilot_tables analysis/results                    # every table of the results, from the sessions
python -B -m benchmark.pilot_reader                                     # numbers behind the first figure
python -B -m benchmark.growth --help                                    # how to write the large services
```

New sessions need Windows, Claude Code and its login. The hidden acceptance tests and the recordings of the sessions are not published, so a new series needs graders of its own. `python -m benchmark.pilot --help` describes the runner.

## Find your way

| Read | For |
|---|---|
| [`build/paper.md`](build/paper.md) | The paper, assembled from the manuscript and the records |
| [`HYPOTHESIS.md`](HYPOTHESIS.md) | The formulation, its assumptions and what would refute it |
| [`claims/`](claims/README.md) · [`iterations/`](iterations) · [`decisions/`](decisions) | Each claim with evidence, each run with its forecast, each choice with its reason |
| [`benchmark/`](benchmark/README.md) | Task cards, measurement protocol, generator, runner and analysis |
| [Overhead](benchmark/OVERHEAD.md), [scale](benchmark/SCALE.md), [reading steps](benchmark/NAVIGATION.md), [tools](benchmark/TOOLING.md) | Preparation without a model |
| [`implementations/`](implementations/dotnet/README.md) | The services, also as modular monolith and with ModuleApps, and the [`stockroom` command](implementations/cli/README.md) |
| [Pilot plan](PILOT.md), [roadmap](STUDY.md), [brief](build/BRIEF.md), [changelog](CHANGELOG.md), [versions](VERSIONS.md), [to do](TODO.md) | Where it goes and how it got here |

<details>
<summary>Work on this repository with an assistant</summary>

This repository uses [ResearchGraph](https://github.com/clickbytes/research-boilerplate) to track evidence and decisions. Every record has a stable ID and Git keeps the
history. Read [`AGENTS.md`](AGENTS.md) before editing and start with `python research.py start`. The reasons for the rules are in [`docs/FRAMEWORK.md`](docs/FRAMEWORK.md).

### Ask your assistant

- “Continue from the last handoff. Tell me what changed and which decision needs me.”
- “Challenge the strongest conclusion. Show me the original passage and what remains uncertain.”
- “Prepare HTML and Word editions for review. Keep them local.”

Start with the [paper](build/paper.md) or [brief](build/BRIEF.md). Every research record has a stable ID. Git keeps the history. You can follow each conclusion back to its evidence and assumptions.

### Can my assistant improve ResearchGraph?

During setup, your assistant should ask the following question in your language.

> May I help improve the research format and tools in this project? I can leave them unchanged, suggest updates for your review, or apply and test updates locally.

You can change your answer at any time. Without an answer, the assistant continues the research and leaves the tools alone. You can [update your fork](docs/upgrade.md) while keeping your manuscript, records and data.

Sharing improvements is a separate choice. If a change could help other projects, the assistant should ask before sending anything to the shared template. You can receive updates without sharing your research.

</details>

<details>
<summary>Commands and guides for agents and maintainers</summary>

See the [framework backlog](docs/ROADMAP.md) for maintenance plans. See [agent commands](docs/AGENTS-CLI.md) for handoffs, budgets and safe delegation.

## Build the paper and preview the site

Install Pandoc for HTML and Word. The default export also prints PDF with Chrome, Chromium or Edge. Use the [publication guide](docs/PUBLICATION.md) to choose formats in [research.toml](research.toml), check citations, translate the paper and configure an optional GitHub Pages deployment.

```sh
python research.py export             # dist/exports/paper.html, paper.docx, PDF, Markdown and JSON
python research.py publish --dry-run  # prepare the site and offline archives locally
python research.py publish --verify
python research.py serve              # local preview at http://127.0.0.1:8000/
```

Open `dist/publication/site/index.html` to explore the evidence offline. Use `python research.py export all` for the additional exchange formats. Public Pages and Zenodo uploads are disabled by default.

## Work through a question

Read [how ResearchGraph works](docs/RESEARCHGRAPH.md) and [how to choose a reading strategy](docs/OPTIMIZATION.md).

| Goal | Start here | What to check |
| --- | --- | --- |
| Resume | `python research.py start` | Check the branch, reversals, active work and blockers. Use `work` for the whole queue. |
| Locate a passage | `python research.py find "words"` | Use `outline ID` to discover headings and `get ID#section` for the exact text. |
| Assess an answer | `python research.py trace ID` | Follow the links with `context ID`. Use `review ID --details` for proofs, objections and source limits. |
| Revisit a change | `python research.py changes` | Run `review ID --reverse` on a changed record. Check each dependency before changing its status. |
| Record a result | `python research.py new claim "TITLE"` | Separate assumptions from results. Append evidence and retain refuted statements. Rebuild with `python build.py`. |

Use IDs from your checkout. The [working guide](docs/WORKFLOW.md) follows a question from prediction to handoff. See [CLI and MCP](docs/CLI.md) for precise reads, [record rules](docs/RECORDS.md) for evidence and [iteration and release instructions](docs/ITERATIONS.md) for publication.

</details>

## Citing

[`CITATION.cff`](CITATION.cff). Cite the release tag or, for a draft, the commit you read.

## Licence

Public domain. Everything written for this project (text, data and code) is dedicated to the public domain under [CC0 1.0](LICENSE): no rights are claimed, and anyone may copy, change and use it for any purpose without asking. Third-party material keeps its own licence; it is listed in [`CREDITS.md`](CREDITS.md) and marked file by file in [`REUSE.toml`](REUSE.toml).

If you think I deserve a contribution, please put my name somewhere in credits list. That should warm my heart <3
