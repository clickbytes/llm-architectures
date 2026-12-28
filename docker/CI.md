# Manual workspace smoke test

Once the workflow is on the default branch, use **Run workflow** in
[Stockroom workspace smoke](../.github/workflows/workspace.yml) on GitHub Actions.
The workflow takes no additional inputs and uses a fresh
GitHub-hosted Linux runner. It checks out the selected repository revision
and packs the same pinned ModuleApps revision as the
[Stockroom contract workflow](../.github/workflows/stockroom.yml). Network
access during image preparation supplies SDK and package dependencies.

The workflow freezes a temporary E000 inventory from the clean checkout. It
selects one CAL row per Stockroom design and delegates staging to
[`benchmark.run`](../benchmark/RUNNER.md). Each staged container uses the same
locally built image ID. Each runs with the staging user's numeric UID and
GID. Before starting it, the workflow inspects the image, user, command,
network mode, published ports and mount list. The [runtime check](../benchmark/isolation.py)
also verifies the two CPU quota, 4 GiB memory cap, 256 process limit,
dropped capabilities and the no-new-privileges setting. The only host
binds are the selected project's writable workspace and the read-only public
probe directory. The inventory, prompt and trial metadata stay on the
runner's host filesystem. Container scratch space uses `/tmp` on tmpfs.

Each container checks that an existing project file can be opened for
writing and creates and removes a workspace test file. It also checks that
the public probe can be read and that opening it for writing fails with a
read-only filesystem error. The container then builds the staged baseline
with the image's package cache, runs the public HTTP probe on loopback and
checks restart persistence.
A failure in staging, isolation checks or the probe fails the workflow.
This manual smoke test covers baseline startup and the workspace contract.
Agent calibration, private acceptance grading and measured trials are
separate activities.
