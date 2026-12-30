# syntax=docker/dockerfile:1.7
FROM node:22-alpine AS build

RUN corepack enable && corepack prepare pnpm@11.11.0 --activate

WORKDIR /app
COPY frontend/package.json frontend/pnpm-lock.yaml frontend/pnpm-workspace.yaml ./
RUN pnpm install --frozen-lockfile

COPY frontend/ ./
RUN pnpm run build

FROM caddy:2.9-alpine AS runtime

COPY caddy/Caddyfile /etc/caddy/Caddyfile
COPY --from=build /app/dist /srv/frontend

EXPOSE 8080
CMD ["caddy", "run", "--config", "/etc/caddy/Caddyfile", "--adapter", "caddyfile"]
