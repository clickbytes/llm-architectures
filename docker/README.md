# Trial workspace

Prepare the [ModuleApps packages](../implementations/dotnet/README.md) from
the pinned framework revision into a dedicated local feed. On a Linux Docker
host with build storage on the designated drive, set MODULEAPPS_FEED to that
directory and SDK_IMAGE to a pinned .NET 10 SDK Linux image with apt.
Only image preparation uses the network. The package stage uses the union
of dependencies and carries no application source into the shared image.

```sh
docker build --build-context "feed=$MODULEAPPS_FEED" --build-arg "SDK_IMAGE=$SDK_IMAGE" -t stockroom-lab:local docker
export STOCKROOM_IMAGE="$(docker image inspect stockroom-lab:local --format '{{.Id}}')"
```

Use the [trial preparer](../benchmark/RUNNER.md) on a clean checkout. Set
TRIAL_DIR to its absolute trial **root**. Keep the recorded image ID fixed
throughout a series. On Linux, stage and launch the trial as the same
non-root host user. Compose runs as that numeric UID and GID so the user can
edit staged files with capabilities dropped. Use a Docker daemon that maps
these IDs directly to the host filesystem. Mount only the staged paths.

```sh
export STOCKROOM_USER="$(id -u):$(id -g)"
docker compose -f docker/compose.yaml config --quiet
docker compose -f docker/compose.yaml run --rm workspace
```

The stockroom-test command verifies it can open an existing project file for
writing, create a file in the workspace and read the public probe from a
read-only mount. It builds from the baked package cache in disposable
scratch storage, probes the HTTP service, restarts it and checks persistence.
It then runs the workspace tests. A failed build ends the command. Otherwise
both parts run, and either failure gives a nonzero exit status.
The read-only public probe is mounted separately. The default profile tests
trusted baseline code. Inspect the resolved mounts and image before use.
Keep the Docker socket, provider credentials and hidden tests outside the
workspace. The public probe is feedback only. Grade submitted changes in
fresh isolation with an evaluator controlled by the host.

## Workspace tests

Python `unittest` discovers `tests/test*.py`. An absent or empty `tests/`
passes. The command fails if no test runs or if a file named like a test would
be skipped, such as `history_test.py` or a file in a subdirectory without
`__init__.py`. Two environment variables lead a test to the service.

| Variable | Value |
| --- | --- |
| `STOCKROOM_URL` | Base URL of a running service without a trailing slash. It starts with a fresh database that all tests of one command share. |
| `STOCKROOM_APP` | Path of an executable that starts another service. Pass `--urls=http://127.0.0.1:PORT` and an empty working directory, which receives the database. Start it again in the same directory to test a restart. |

The executable hides one design difference. ModuleApps also needs its manifest
in the working directory. Tests can import modules from `tests/`. They run in
a scratch directory, so relative files stay out of the submission.

Success prints one line for the probe and one for the tests. Failure prints
the build log, or the output of the failed part with service warnings, errors
and stack traces. Routine `info: Microsoft.*` entries are left out, since one
probe run writes about 30 kB of them in every design.

The probe and the tests each stop after 60 seconds. The shared service has 30
seconds to start. Processes that a test leaves in its process group are killed.
Give the command the same time limit in both clients, above the build time plus
150 seconds. Claude Code stops a foreground command after 120 seconds by default.
