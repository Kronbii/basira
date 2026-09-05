# Basira frontend (Next.js 14, app router). Build context: repo root.
#
# NEXT_PUBLIC_API_URL is compiled into the browser bundle at BUILD time, so it
# is a build ARG here, not a runtime env var. It must be a URL the BROWSER can
# reach (http://localhost:8000 for single-host docker, a public URL in prod) —
# never http://backend:8000, which only resolves inside the docker network.
FROM node:20-alpine AS build

WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1

COPY frontend/package.json frontend/package-lock.json* ./
RUN if [ -f package-lock.json ]; then npm ci; else npm install; fi

COPY frontend/ ./

ARG NEXT_PUBLIC_API_URL=http://localhost:8000
ENV NEXT_PUBLIC_API_URL=${NEXT_PUBLIC_API_URL}

RUN npm run build

FROM node:20-alpine

WORKDIR /app
ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1

COPY --from=build /app ./

EXPOSE 3000

CMD ["npm", "start"]
