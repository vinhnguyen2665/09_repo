# ================= Stage 1: Build Frontend =================
FROM node:24-alpine AS frontend-builder
WORKDIR /app/frontend

COPY frontend/package*.json ./
RUN npm ci

COPY frontend/ ./
RUN npm run build

# ================= Stage 2: Backend & Runtime =================
FROM python:3.12-slim AS runner
WORKDIR /app

# Install system dependencies
#  - gnupg (gpg, gpg-agent, gpgconf): key generation & metadata signing
#  - createrepo-c: YUM/DNF repodata generation
#  - rpm: optional RPM inspection tooling
#  - distro-info-data: Debian/Ubuntu codename list (also refreshed online)
#  - dpkg (dpkg-deb, preinstalled) + xz-utils/zstd: .deb control extraction fallback
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    ca-certificates \
    gnupg \
    createrepo-c \
    rpm \
    xz-utils \
    zstd \
    distro-info-data \
    && rm -rf /var/lib/apt/lists/*

# Copy backend requirements & install
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Copy backend application source
COPY backend/app ./app

# Copy built frontend assets into the backend package (served from app/ui)
# vite.config.ts builds to ../backend/app/ui => /app/backend/app/ui in the builder stage
COPY --from=frontend-builder /app/backend/app/ui ./app/ui

# Persistent data directory
VOLUME ["/app/data"]
ENV PORT=8000
ENV HOST=0.0.0.0
ENV BASE_DATA_DIR=/app/data
ENV STORAGE_DIR=/app/data/storage
ENV CACHE_DIR=/app/data/cache
ENV TEMP_DIR=/app/data/temp
ENV LINUX_REPO_DIR=/app/data/linux
ENV GPG_KEYS_DIR=/app/data/gpg_keys
ENV DATABASE_URL=sqlite+aiosqlite:////app/data/zero9repo.db

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips=*"]
