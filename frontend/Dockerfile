FROM node:22-bookworm-slim AS build
WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1
RUN corepack enable
COPY frontend/package.json frontend/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY frontend/ ./
ARG POLICYLENS_API_ORIGIN=http://api:8000
ARG NEXT_PUBLIC_COPILOT_STREAMING=true
ENV POLICYLENS_API_ORIGIN=${POLICYLENS_API_ORIGIN}
RUN pnpm build

# Keep Node and its shared libraries on the same Debian release, without npm or Corepack.
FROM debian:bookworm-slim AS runtime
RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && apt-get install -y --no-install-recommends ca-certificates libstdc++6 \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 1000 node \
    && useradd --uid 1000 --gid node --create-home node
COPY --from=build /usr/local/bin/node /usr/local/bin/node
WORKDIR /app
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 HOSTNAME=0.0.0.0 PORT=3000
COPY --from=build --chown=node:node /app/.next/standalone ./
COPY --from=build --chown=node:node /app/.next/static ./.next/static
RUN dpkg --purge mount && find /usr -type f -perm /6000 -exec chmod a-s {} +
USER node
EXPOSE 3000
CMD ["node", "server.js"]
