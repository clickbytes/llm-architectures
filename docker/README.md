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
throughout a series. The workspace bind is writable. Never mount a checkout.

```sh
docker compose -f docker/compose.yaml config --quiet
docker compose -f docker/compose.yaml run --rm workspace
```

The stockroom-test command builds from the baked package cache in disposable
scratch storage, probes the HTTP service, restarts it and checks persistence.
The read-only public probe is mounted separately. The default profile tests
trusted baseline code. Inspect the resolved mounts and image before use.
Keep the Docker socket, provider credentials and hidden tests outside the
workspace. The public probe is feedback only. Grade submitted changes in
fresh isolation with an evaluator controlled by the host.
