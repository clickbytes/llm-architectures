# syntax=docker/dockerfile:1
ARG SDK_IMAGE=mcr.microsoft.com/dotnet/sdk:10.0
FROM ${SDK_IMAGE} AS packages
WORKDIR /restore
COPY --from=feed /ModuleApps.*.nupkg /feed/
COPY dependencies.csproj .
RUN dotnet restore dependencies.csproj --packages /packages \
    --source /feed --source https://api.nuget.org/v3/index.json

FROM ${SDK_IMAGE}
RUN apt-get update && apt-get install -y --no-install-recommends python3 \
    && rm -rf /var/lib/apt/lists/*
COPY --from=packages /packages /opt/packages
COPY --chmod=0555 stockroom-test /usr/local/bin/stockroom-test
COPY --chmod=0444 stockroom_checks.py /usr/local/lib/stockroom_checks.py
ENV DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_NOLOGO=1 DOTNET_CLI_HOME=/tmp/home \
    NUGET_PACKAGES=/opt/packages HOME=/tmp/home PYTHONDONTWRITEBYTECODE=1 \
    ASPNETCORE_HTTP_PORTS=
WORKDIR /workspace
CMD ["stockroom-test"]
