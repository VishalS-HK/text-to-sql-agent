# The web image. Next.js's "standalone" output (next.config.ts) traces which files the
# server really needs, so the final stage carries no full node_modules.
#   docker build -t text2sql-frontend --build-arg NEXT_PUBLIC_API_URL=http://localhost:8000 frontend

FROM node:22-alpine AS deps
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci

FROM node:22-alpine AS build
WORKDIR /app
COPY --from=deps /app/node_modules ./node_modules
COPY . .
# NEXT_PUBLIC_ values are written into the browser bundle by `next build`, so the API
# URL is fixed here, at build time: setting it when the container starts does nothing.
# It is the address the *browser* uses, not one only reachable inside Docker.
ARG NEXT_PUBLIC_API_URL=http://localhost:8000
ENV NEXT_PUBLIC_API_URL=$NEXT_PUBLIC_API_URL NEXT_TELEMETRY_DISABLED=1
RUN npm run build

FROM node:22-alpine
WORKDIR /app
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 PORT=3000 HOSTNAME=0.0.0.0
COPY --from=build --chown=node:node /app/.next/standalone ./
# Standalone leaves out the static assets: the server serves them from here.
COPY --from=build --chown=node:node /app/.next/static ./.next/static
USER node
EXPOSE 3000
CMD ["node", "server.js"]
