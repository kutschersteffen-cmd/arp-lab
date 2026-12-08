# syntax=docker/dockerfile:1
# Build with BuildKit, no Docker daemon needed: `docker buildx build sandbox/` or `buildctl build --frontend dockerfile.v0
# --local context=sandbox --local dockerfile=sandbox` (docs/SANDBOX_DEPLOYMENT.md).
# The sandbox proxy (sandbox/server.mjs) with its Deno + Pyodide workers as its own container;
# docker-compose.yml builds it as `sandbox`.
FROM denoland/deno:bin-2.5.6@sha256:2f5f9d651af33c337767c423a340f76df35e35ff8ff4734210237b9c6fed94c7 AS deno
FROM node:22-bookworm-slim@sha256:be979e5523c76fa4d5ca4ebd3099078f220aa47ec39c48ad5b5df9314debd6eb
# Deno at the version sandbox/py/versions.json pins (the proxy exits on a mismatch).
COPY --from=deno /deno /usr/local/bin/deno
# The slim image leaves out the system CA certificates the Pyodide download needs; bzip2 unpacks Pyodide.
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates bzip2 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY . .
# Vendor the pinned Pyodide and its wheels at build time, so a run never downloads anything.
RUN cd py && deno task fetch-pyodide
# Inside a container the service must listen beyond loopback; outside one the default stays 127.0.0.1.
ENV ARP_SANDBOX_HOST=0.0.0.0
USER node
EXPOSE 8790
CMD ["node", "server.mjs"]
