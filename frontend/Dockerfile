FROM node:22-alpine AS base
WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1

FROM base AS deps
COPY package.json package-lock.json ./
RUN npm ci

# ---- development: source is bind-mounted by docker-compose.override.yml
FROM base AS dev
COPY --from=deps /app/node_modules ./node_modules
COPY . .
EXPOSE 3000
CMD ["npm", "run", "dev"]

FROM base AS builder
ARG BACKEND_INTERNAL_URL=http://backend:8000
ARG IMPORT_MAX_FILE_MB=20
ENV BACKEND_INTERNAL_URL=${BACKEND_INTERNAL_URL} IMPORT_MAX_FILE_MB=${IMPORT_MAX_FILE_MB}
COPY --from=deps /app/node_modules ./node_modules
COPY . .
RUN npm run build

# ---- production: Next.js standalone server, non-root
FROM base AS prod
ENV NODE_ENV=production HOSTNAME=0.0.0.0 PORT=3000
RUN addgroup -S app && adduser -S app -G app
COPY --from=builder --chown=app:app /app/public ./public
COPY --from=builder --chown=app:app /app/.next/standalone ./
COPY --from=builder --chown=app:app /app/.next/static ./.next/static
USER app
EXPOSE 3000
CMD ["node", "server.js"]
