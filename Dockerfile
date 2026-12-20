# Stage 1: Build authentic Primer3 2.6.1 C binaries
FROM debian:bookworm-slim AS primer3-builder
RUN apt-get update && apt-get install -y --no-install-recommends build-essential && rm -rf /var/lib/apt/lists/*
WORKDIR /src
COPY third_party/primer3 ./third_party/primer3
RUN make -C third_party/primer3 clean all -j"$(nproc)"

# Stage 2: Build Scientific UI Frontend
FROM node:22-bookworm-slim AS frontend-builder
RUN npm install -g pnpm@12.14.0
WORKDIR /app/frontend
COPY frontend/package.json frontend/pnpm-lock.yaml frontend/pnpm-workspace.yaml ./
RUN pnpm install --frozen-lockfile
COPY frontend ./
RUN pnpm build

# Stage 3: Build CGO_ENABLED=0 Standalone Go Server with embedded Primer3 C binaries
FROM golang:1.27.4-bookworm AS go-builder
ENV GOTOOLCHAIN=auto
WORKDIR /app
COPY go.mod go.sum ./
RUN go mod download
COPY cmd ./cmd
COPY internal ./internal
COPY web/embed.go ./web/embed.go
COPY --from=frontend-builder /app/web/dist ./web/dist
COPY --from=primer3-builder /src/third_party/primer3/primer3_core /app/internal/primer3/embedded/bundle/primer3_core
COPY --from=primer3-builder /src/third_party/primer3/ntthal /app/internal/primer3/embedded/bundle/ntthal
COPY --from=primer3-builder /src/third_party/primer3/oligotm /app/internal/primer3/embedded/bundle/oligotm
COPY --from=primer3-builder /src/third_party/primer3/ntdpal /app/internal/primer3/embedded/bundle/ntdpal
COPY --from=primer3-builder /src/third_party/primer3/amplicon3_core /app/internal/primer3/embedded/bundle/amplicon3_core
COPY --from=primer3-builder /src/third_party/primer3/primer3_config /app/internal/primer3/embedded/bundle/primer3_config
RUN CGO_ENABLED=0 GOOS=linux go build -tags embed_primer3 -trimpath -ldflags="-s -w" -o /out/primer-server ./cmd/primer-server

# Stage 4: Minimal Secure Runtime (single self-contained executable)
FROM debian:bookworm-slim
RUN useradd --create-home --uid 10001 primer
WORKDIR /app
COPY --from=go-builder /out/primer-server /app/bin/primer-server
RUN mkdir -p /app/primer-data && chown -R primer:primer /app
USER primer
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
  CMD ["/bin/sh", "-c", "exec 3<>/dev/tcp/127.0.0.1/8000 && printf 'GET /api/v1/health HTTP/1.0\\r\\n\\r\\n' >&3 && grep -q '\"status\":\"ok\"' <&3"]
ENTRYPOINT ["/app/bin/primer-server", "--host", "0.0.0.0", "--port", "8000", "--allow-remote", "--data-dir", "/app/primer-data"]
