# How much does each client send besides the task?

Measured on 2026-12-27 without a model, a login or a provider. H is every token of
a request except the task prompt and the conversation so far. Claude Code sends
4.0k to 4.7k, depending on model and settings. Codex sends 12.3k by default and
8.8k with unneeded features switched off. The clients must not be averaged.

| Client, model | Settings | Instructions | Tools | Other | H | H, plain |
|---|---|---|---|---|---|---|
| Claude Code 2.1.358, Sonnet 5.6 | default | 1,494 | 2,810 | 364 | 4,668 | 4,509 |
| | pinned | 1,293 | 2,624 | 364 | 4,281 | 4,126 |
| Claude Code 2.1.358, Opus 5.6 | default | 1,256 | 2,810 | 364 | 4,430 | 4,271 |
| | pinned | 1,055 | 2,624 | 364 | 4,043 | 3,888 |
| Codex CLI 0.180.0, gpt-6.1-sol | default | 4,143 | 6,503 | 1,661 | 12,307 | 11,762 |
| | pinned | 4,143 | 3,581 | 1,070 | 8,794 | 8,459 |

Tokens are o200k_base. H counts tool definitions as the JSON that was sent. "Plain"
counts their descriptions as raw text. Each row is six runs, three on each of two
designs, and all six gave the same H. It depends on the model: single runs gave
up to 5.3k in Claude Code (Fable 5.2) and 7.1k to 13.2k in five other Codex models,
whose sandbox setting added about 140 tokens.

## Against the limits

[SCALE.md](SCALE.md) counts the 317 prompt tokens of L1 as overhead, so add them first.

* Claude Code reaches 4.4k to 5.0k. That is below the limit for layers that are read
  whole while slices are read in part, and far below the 12.1k of
  [D-0004](../decisions/D-0004.md).
* Codex by default reaches 12,624, or 12,079 plain, against the limit of 12,074. It exceeds the
  limit either way, plain by five tokens only, so the rule asks for larger services. Pinned it reaches 9.1k, or 8.8k plain, below that limit
  but above the one for a single reading.

The pins for [Claude Code](pins/claude-code.env) and [Codex](pins/codex.toml) were chosen
before anything was measured. The files leave out the address of the stand-in. For one client or both they switch off
updates, telemetry, feature flags, memory, automatic compaction, web search, plugins, hooks,
background tasks and subagents. Using them moves Codex from the limit to below it.

The forecast in [I-0001](../iterations/I-0001.md), committed at 984a921, was wrong for
Claude Code (8k to 20k) and right for Codex (5k to 15k). It expected both clients above
4.6k: Codex is, Claude Code only by default, and Opus 5.6 there only with the prompt added. As expected, at
least one client, Codex, exceeds the limit for unequal reading.

## Later requests

* Instructions and tools stayed the same in all six requests of a session. Both clients
  resent every earlier call and result whole. Nothing was shortened at this length.
* Reading all 1,367 source tokens of the slices adds wrapper text. Per 1,000 source tokens
  Claude Code adds 148 (line numbers), or 270 with its calls. Codex adds 28, or 168
  with its calls. As sent, with JSON escapes, it is 644 and 405. The Codex figures depend
  on the commands scripted here, which read six files at once. A model may choose others.
* Claude Code adds messages of its own. The sixth request always held a 31-token reminder
  to report progress. In 7 of 12 Opus runs it also said that a command was slow and
  asked for faster ones (164 tokens). Those were the runs in which `stockroom-test` took
  15.8 s or more. It was absent up to 14.9 s and in all Sonnet runs. Host load can
  therefore change what an agent is told.

## Accounting

In all 36 runs the reported usage equaled the sums served. Message IDs in the Claude Code
stream, and usage records in the Codex session file, equaled the requests received. Neither
client made helper requests. Three runs per signal were stopped during the third request:

| Stop | Claude Code | Codex |
|---|---|---|
| SIGINT | exit 0, final result marked as an error, with usage | exit 1, no final usage |
| SIGTERM | exit 143, no final result | exit 1, no final usage |

The Codex session file kept the finished requests in both cases.

## Method and limits

[standin.py](standin.py) answers like the provider, follows a fixed script and records
each request without headers. Each run had a dummy key, the limits of the trial container and
an internal network that held only the stand-in. A probe of ten other addresses reached none.
Codex ran with `danger-full-access`, because its own sandbox cannot start there.

```sh
python -B -m benchmark.standin serve script.json requests.jsonl
python -B -m benchmark.standin measure requests.jsonl --prompt prompt.txt --ranks o200k_base.tiktoken
python -B -m unittest benchmark.test_standin
```

* This was API-key mode. A subscription session may send other text. Feature flags were not fetched.
* The provider's own rendering of tools and any text it adds are invisible here.
* Claude's tokenizer is not public. Its counts are a common yardstick, not what is billed.
* A script replaced the model. Real turns, reasoning and long sessions were not observed.
* Container scripts, scripted answers and request logs are kept outside this repository.
