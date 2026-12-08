# syntax=docker/dockerfile:1
#
# Voice Now dashboard image — Next.js standalone output.
#
# Build:  docker build -t voicenow-web ./web
# Run:    docker run -p 3001:3001 voicenow-web
#
# NEXT_PUBLIC_* values are inlined by `next build`, so they must be supplied as
# build args. API_INTERNAL_URL decides where the /api and /control rewrites
# point; inside Docker Compose that is the `api` service.

FROM node:22-alpine AS deps
WORKDIR /app
RUN npm config set engine-strict false
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund

FROM node:22-alpine AS builder
WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1

ARG NEXT_PUBLIC_SUPABASE_URL=""
ARG NEXT_PUBLIC_SUPABASE_ANON_KEY=""
ARG NEXT_PUBLIC_API_BASE_URL=""
ARG NEXT_PUBLIC_GOOGLE_OAUTH_ENABLED=""
ARG API_INTERNAL_URL="http://api:3000"
ENV NEXT_PUBLIC_SUPABASE_URL=$NEXT_PUBLIC_SUPABASE_URL \
    NEXT_PUBLIC_SUPABASE_ANON_KEY=$NEXT_PUBLIC_SUPABASE_ANON_KEY \
    NEXT_PUBLIC_API_BASE_URL=$NEXT_PUBLIC_API_BASE_URL \
    NEXT_PUBLIC_GOOGLE_OAUTH_ENABLED=$NEXT_PUBLIC_GOOGLE_OAUTH_ENABLED \
    API_INTERNAL_URL=$API_INTERNAL_URL

COPY --from=deps /app/node_modules ./node_modules
COPY . .
RUN npm run build

FROM node:22-alpine AS runner
WORKDIR /app
ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    PORT=3001 \
    HOSTNAME=0.0.0.0

RUN addgroup --system --gid 1001 nodejs \
    && adduser --system --uid 1001 --ingroup nodejs nextjs

# Standalone output already contains the trimmed node_modules tree.
COPY --from=builder --chown=nextjs:nodejs /app/.next/standalone ./
COPY --from=builder --chown=nextjs:nodejs /app/.next/static ./.next/static
COPY --from=builder --chown=nextjs:nodejs /app/public ./public

USER nextjs

EXPOSE 3001

# Honour a platform-assigned `PORT` (Render, Railway, Coolify) while keeping
# the Compose default of 3001. `node server.js` binds `$PORT` itself.
HEALTHCHECK --interval=10s --timeout=5s --start-period=20s --retries=5 \
  CMD wget -q --spider "http://127.0.0.1:${PORT:-3001}/login" || exit 1

CMD ["node", "server.js"]
