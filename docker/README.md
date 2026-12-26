# Trial workspace

Set TRIAL_DIR to the absolute path of a disposable copy of one implementation
on the build drive. Exclude Git metadata, sibling implementations, credentials,
research notes, hidden tests and reference solutions. The mount is writable.
Never point it at the checkout.

```sh
docker compose -f docker/compose.yaml config --quiet
docker compose -f docker/compose.yaml run --rm workspace
```

The default command inspects the SDK. Before measurement, pin the SDK image
by digest and prepare offline dependencies. The container has no network.
A future host runner will handle model access and expose only workspace tools
to the agent. Evaluate the resulting patch separately in a fresh container.
Keep the Docker socket and provider credentials outside the trial.
