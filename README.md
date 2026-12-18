# ⚡ Zero9Repo (Universal Enterprise Package Repository Manager)

[![License: Apache 2.0](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](https://opensource.org/licenses/Apache-2.0)
[![Python: 3.12+](https://img.shields.io/badge/Python-3.12%2B-blue.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688.svg)](https://fastapi.tiangolo.com)
[![React: 18](https://img.shields.io/badge/React-18-61dafb.svg)](https://reactjs.org/)
[![TailwindCSS](https://img.shields.io/badge/Tailwind-3.4-38bdf8.svg)](https://tailwindcss.com/)
[![Docker](https://img.shields.io/badge/Docker-Ready-2496ed.svg)](https://www.docker.com/)

[**Tiếng Việt (Vietnamese Documentation)**](./README.vi.md)

**Zero9Repo** is a lightweight, high-performance, async Universal Package Repository Manager. It is built with **Python 3.12+ FastAPI**, **SQLAlchemy 2.0 Async ORM**, **Aiofiles**, and a sleek **React + TypeScript + Tailwind CSS + Ant Design** Web Dashboard.

---

## 🌟 Key Architectural Features

### 1. Multi-Format Package Engines
- **☕ Maven / Gradle Engine** (`/repository/maven-private/`, `/repository/maven-proxy/`, `/repository/maven-group/`):
  - Supports HTTP `GET`, `PUT`, and `HEAD` methods.
  - Handles artifacts (`.jar`, `.war`, `.aar`, `.pom`), companion checksums (`.sha1`, `.md5`, `.sha256`).
  - **Dynamic `maven-metadata.xml` Merge Service**: Merges versions across local and proxy upstream repositories dynamically on Group repos to ensure accurate `LATEST` and `RELEASE` resolution.
  - Native support for `mvn deploy` and Gradle `publish` tasks with HTTP Basic Auth and API tokens.
- **📦 NPM Registry Engine** (`/repository/npm-private/`, `/repository/npm-proxy/`, `/repository/npm-group/`):
  - CouchDB-compatible user authentication (`/-/user/org.couchdb.user:*`).
  - Native `npm publish` support (base64 tarball extraction, indexing, and metadata generation).
  - Proxy fallback with automatic local caching from `https://registry.npmjs.org/`.
- **🐳 Docker / OCI Container Registry Engine** (`/v2/`):
  - Compliant with Docker Registry HTTP API V2 & OCI Image Specification v1.0.
  - Supports image manifests (`/v2/<name>/manifests/<tag_or_digest>`) and layer blobs (`/v2/<name>/blobs/<digest>`).
  - Chunked and monolithic blob uploads (`/v2/<name>/blobs/uploads/`).
  - Full compatibility with `docker login`, `docker tag`, `docker push`, and `docker pull`.
- **🐍 Python PyPI Engine** (`/repository/pypi-private/`, `/repository/pypi-proxy/`, `/repository/pypi-group/`):
  - PEP 503 Simple Repository API for `pip install`.
  - Multipart upload handler for `twine upload`.
  - Lazy proxy caching for wheel (`.whl`) and source tarballs from PyPI.org.
- **🐧 Linux APT / YUM-DNF Engine** (`/repo/apt/<slug>/`, `/repo/yum/<slug>/`):
  - Hosted Debian/Ubuntu and RHEL/Rocky/AlmaLinux repositories with GPG-signed metadata (`InRelease`, `Release.gpg`, `repomd.xml.asc`).
  - `.deb` / `.rpm` upload with metadata extraction, retention policy and background indexing. See [Linux Package Repositories](#-linux-package-repositories-apt--yum-dnf).

### 2. Repository Types & Smart Proxy Caching
For every package ecosystem, Zero9Repo supports 3 distinct repository types:
1. **Hosted (Private)**: Direct deployment and persistent internal storage on local disk.
2. **Proxy**: Lazy-fetches packages from remote upstream registries (Maven Central, npmjs.org, PyPI.org) on cache-miss, caching them permanently to local disk with configurable TTL.
3. **Group**: Unified endpoint combining multiple Hosted & Proxy repositories in prioritized order. If a requested package is missing from internal repos, it is automatically fetched from upstream proxies, stored in local cache, and served immediately to the developer.

### 3. High Performance Storage & Streaming Layer
- **Async I/O (`aiofiles`)**: Zero-memory overhead streaming file responses with HTTP `Range: bytes=start-end` support for large artifacts (>1GB).
- **Directory Tree Navigation & Inspector**: File tree exploration, SHA1/MD5/SHA256 checksum verification, built-in XML/JSON/Code preview modal, and recursive deletion cleanup.

### 4. Security & Role-Based Access Control (RBAC)
- **Authentication**: JWT Bearer Tokens, HTTP Basic Auth (for Maven, Gradle, NPM, Pip, Twine, Docker CLI), and Personal API Tokens (`z9r_...`).
- **RBAC Roles**:
  - `Admin`: Full management over repositories, user accounts, and storage cleanup.
  - `Developer`: Can deploy and publish artifacts (`mvn deploy`, `npm publish`, `docker push`, `twine upload`) and download packages.
  - `Reader`: Read-only pull and download access.
- **Password Security**: Bcrypt hashing with salted rounds.
- **Default Admin Account**: Auto-seeded on initial boot (`admin` / `admin123`).

---

## 🚀 Deployment Guide

### Method 1: Docker Compose (Recommended for Production)

1. Clone the repository:
   ```bash
   git clone https://github.com/vinhnguyen2665/09_repo.git
   cd 09_repo
   ```

2. Start services with Docker Compose:
   ```bash
   docker-compose up -d --build
   ```

3. Check container logs:
   ```bash
   docker-compose logs -f zero9repo
   ```

4. Access the Web Dashboard:
   - **URL**: `http://localhost:8000`
   - **Default Username**: `admin`
   - **Default Password**: `admin123`

All persistent data (SQLite database by default — see the **Database Configuration** section below for PostgreSQL, cached packages, and uploaded artifacts) is stored safely inside the `zero9repo_data` volume (or `./data`).

---

### Method 2: Standalone Docker Run

```bash
# Build Docker image
docker build -t zero9repo:latest .

# Run container with volume mount
docker run -d \
  --name zero9repo-app \
  -p 8000:8000 \
  -v $(pwd)/data:/app/data \
  -e SECRET_KEY="your-production-secret-key" \
  -e ADMIN_USERNAME="admin" \
  -e ADMIN_PASSWORD="admin123" \
  zero9repo:latest
```

---

### Method 3: Run Directly from Source (without Docker)

Runs the production build on the host: the backend serves both the API and the built web dashboard on a single port.

**Prerequisites**: Python 3.12+, Node.js 20+ and npm. Optionally a PostgreSQL server (see the **Database Configuration** section below).

1. Build the frontend (output goes to `backend/app/ui`, which the backend serves automatically):
   ```bash
   cd frontend
   npm ci
   npm run build
   cd ..
   ```

2. Install backend dependencies:
   ```bash
   cd backend
   python -m venv venv
   # Linux/macOS:
   source venv/bin/activate
   # Windows (PowerShell):
   .\venv\Scripts\Activate.ps1

   pip install -r requirements.txt
   ```

3. Create the configuration file and adjust it (database, `SECRET_KEY`, admin account):
   ```bash
   cp .env.sample .env        # Windows: copy .env.sample .env
   ```

4. Start the server (run from the `backend/` folder — `.env` and the `./data` directory are resolved relative to it):
   ```bash
   uvicorn app.main:app --host 0.0.0.0 --port 8000
   ```

5. Open `http://localhost:8000` and sign in with `admin` / `admin123`.

Uploaded artifacts and proxy cache are stored in `backend/data/` (plus the SQLite file `backend/data/zero9repo.db` when using SQLite).

> To keep it running in the background on Linux, wrap the command in a systemd service, e.g. `ExecStart=/path/to/09_repo/backend/venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000` with `WorkingDirectory=/path/to/09_repo/backend`.

---

## 🗄️ Database Configuration (SQLite / PostgreSQL)

SQLite is the default and needs no setup. To use PostgreSQL, set the following in `backend/.env` (or as environment variables):

```dotenv
DB_TYPE=postgresql
DB_HOST=localhost
DB_PORT=5432
DB_USER=postgres
DB_PASSWORD=postgres
DB_NAME=zero9repo
```

- The database `zero9repo` is created automatically on first start if the user has the `CREATEDB` privilege (the default `postgres` superuser does). Otherwise create it first: `createdb -U postgres zero9repo`.
- Tables and the default admin/repositories are created on startup, exactly as with SQLite.
- Alternatively set a full URL, which overrides all `DB_*` values: `DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/zero9repo`.
- Switching databases does not migrate existing data; the new database starts empty. Artifact files in `data/storage` are not touched.

**With Docker Compose and a bundled PostgreSQL container:**
```bash
docker-compose -f docker-compose.yml -f docker-compose.postgres.yml up -d --build
```

**With Docker and PostgreSQL running on the host (`localhost:5432`):** inside a container `localhost` is the container itself, so point to the host instead:
```bash
docker run -d --name zero9repo-app -p 8000:8000 \
  --add-host=host.docker.internal:host-gateway \
  -v $(pwd)/data:/app/data \
  -e DATABASE_URL="postgresql+asyncpg://postgres:postgres@host.docker.internal:5432/zero9repo" \
  zero9repo:latest
```

---

## 💻 Local Development Setup

### Prerequisites
- **Python 3.12+**
- **Node.js 20+** and **npm**

### Step 1: Backend Setup
```bash
cd backend

# Create and activate virtual environment
python -m venv venv

# On Windows (PowerShell):
.\venv\Scripts\Activate.ps1
# On Linux/macOS:
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Optional: copy the config and set DB_TYPE=postgresql to use PostgreSQL
cp .env.sample .env

# Run backend server
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```
API Documentation will be available at: `http://localhost:8000/docs`.

### Step 2: Frontend Setup
```bash
cd frontend

# Install packages
npm install

# Start Vite dev server
npm run dev
```
Frontend development server will be available at: `http://localhost:3000` (proxied to backend at `:8000`).

### Step 3: Run Automated Test Suite
```bash
cd backend
.\venv\Scripts\python.exe -m pytest -v -s tests/test_all_engines.py
```

---

## 📋 Client Connect & Configuration Guide

### 1. Maven Configuration

#### A. Configure credentials in `~/.m2/settings.xml`:
```xml
<settings>
  <servers>
    <server>
      <id>zero9repo</id>
      <username>admin</username>
      <password>admin123</password> <!-- or your z9r_ API Token -->
    </server>
  </servers>
  <mirrors>
    <mirror>
      <id>zero9repo-mirror</id>
      <mirrorOf>*</mirrorOf>
      <url>http://localhost:8000/repository/maven-group/</url>
    </mirror>
  </mirrors>
</settings>
```

#### B. Configure deployment in your project's `pom.xml`:
```xml
<project>
  ...
  <distributionManagement>
    <repository>
      <id>zero9repo</id>
      <name>Zero9Repo Hosted Releases</name>
      <url>http://localhost:8000/repository/maven-private/</url>
    </repository>
  </distributionManagement>
</project>
```
Deploy artifact:
```bash
mvn clean deploy
```

---

### 2. Gradle Configuration

In your `build.gradle` (Groovy DSL):
```groovy
repositories {
    maven {
        url "http://localhost:8000/repository/maven-group/"
        credentials {
            username = "admin"
            password = "admin123"
        }
    }
}

publishing {
    repositories {
        maven {
            url = "http://localhost:8000/repository/maven-private/"
            credentials {
                username = "admin"
                password = "admin123"
            }
        }
    }
}
```
Publish artifact:
```bash
gradle publish
```

---

### 3. NPM Configuration

#### A. Configure project `.npmrc`:
```ini
registry=http://localhost:8000/repository/npm-group/
//localhost:8000/repository/npm-private/:_authToken=z9r_YOUR_API_TOKEN
always-auth=true
```

#### B. Publish a package:
```bash
# Set publish registry to hosted private repo
npm config set registry http://localhost:8000/repository/npm-private/

# Publish
npm publish
```

---

### 4. Docker / OCI Registry Configuration

```bash
# 1. Login to Zero9Repo Registry
docker login localhost:8000
# Username: admin
# Password: admin123 (or your API Token)

# 2. Tag your container image
docker tag my-image:latest localhost:8000/my-image:1.0.0

# 3. Push to Zero9Repo
docker push localhost:8000/my-image:1.0.0

# 4. Pull image
docker pull localhost:8000/my-image:1.0.0
```

---

### 5. Python / Pip & Twine Configuration

#### A. Configure Pip (`~/.pip/pip.conf` on Linux/macOS or `%APPDATA%\pip\pip.ini` on Windows):
```ini
[global]
index-url = http://localhost:8000/repository/pypi-group/simple/
trusted-host = localhost
```
Install packages:
```bash
pip install requests
```

#### B. Upload packages with Twine (`~/.pypirc`):
```ini
[distutils]
index-servers =
    zero9repo

[zero9repo]
repository = http://localhost:8000/repository/pypi-private/
username = __token__
password = z9r_YOUR_API_TOKEN
```
Upload distribution:
```bash
twine upload --repository zero9repo dist/*
```

---

## 🐧 Linux Package Repositories (APT / YUM-DNF)

Zero9Repo can host **signed Linux package repositories** that `apt` (Debian / Ubuntu) and `dnf`/`yum` (RHEL / Rocky / AlmaLinux) consume directly. Manage them in the Web UI under **Linux Repos**, or through the REST API.

### How it works

| | APT (Debian / Ubuntu) | YUM / DNF (RHEL / Rocky / Alma) |
|---|---|---|
| Client URL | `/repo/apt/<slug>` | `/repo/yum/<slug>` |
| Upload | `.deb` | `.rpm` |
| Settings | `distribution` (codename, e.g. `noble`, `bookworm`), `components` (`main`, `contrib`…), `architectures` (`amd64`, `arm64`, `all`…) | `el_version` (`8`, `9`, `10`), `architectures` (`x86_64`, `aarch64`, `noarch`…) |
| Metadata | `dists/<codename>/<component>/binary-<arch>/Packages{,.gz,.xz}` + `Release`, generated natively | `repodata/repomd.xml` + `primary` / `filelists` / `other`, generated by `createrepo_c` |
| Signing | `Release` → `InRelease` (clearsigned) + `Release.gpg` | `repodata/repomd.xml` → `repomd.xml.asc` |
| Public key | `/repo/apt/<slug>/gpg.key` | `/repo/yum/<slug>/gpg.key` |

- **GPG keys**: generate Ed25519 / RSA keys or import an existing armored private key (with optional passphrase). Private keys are stored **encrypted** in the database (Fernet, key derived from `GPG_ENCRYPTION_KEY` or `SECRET_KEY`) and are never returned by the API. Signing happens in a throw-away keyring that is wiped after each run.
- **Uploads** are parsed (name, version, arch, maintainer, description, sha256…) and validated: the architecture must be enabled on the repository, and duplicates are refused with HTTP 409 unless `overwrite=true`.
- **Codename list**: the APT form suggests Debian / Ubuntu codenames (e.g. `resolute` = Ubuntu 26.04 LTS) from `distro-info-data`. The list refreshes itself every `DISTRO_INFO_REFRESH_HOURS` (24h) from `DISTRO_INFO_REMOTE_URL`, falls back to the system package (updated by `apt upgrade`) and to a built-in list, so new releases appear without a Zero9Repo update. Force a refresh with `GET /api/linux/distributions?refresh=true`; set `DISTRO_INFO_REMOTE_URL=` (empty) on offline servers. Any codename can still be typed by hand.
- **EL versions**: the YUM/DNF form lists Enterprise Linux major versions (RHEL, Rocky, Alma, Oracle, CentOS Stream) with their end-of-life dates, refreshed every 24h from [endoflife.date](https://endoflife.date) (`EL_INFO_REMOTE_URL`, empty = offline) with a built-in fallback. End-of-life releases (APT codenames and EL versions) stay selectable and are tagged **EOL**.
- **Retention**: set `retention_max_versions` to keep only the N newest versions of each package (Debian / RPM version ordering).
- **Background indexing**: every upload / delete queues a metadata rebuild. Bursts are coalesced, each repository is protected by a lock (asyncio + `flock`), and the status (`idle`, `indexing`, `ready`, `error`) and last log are shown in the UI. Add `?wait=true` to upload calls to block until the metadata is ready (useful in CI).
- **Private repositories** require HTTP Basic Auth with a Zero9Repo username and password or API token, which `apt` (`/etc/apt/auth.conf.d`) and `dnf` (`username=` / `password=`) send natively. The `gpg.key` endpoint stays public.
- **Security**: slugs, codenames, components, architectures and filenames are checked against strict allow-lists, every file path is resolved inside the repository root, and external tools (`gpg`, `createrepo_c`, `dpkg-deb`) are always called with argument lists, never through a shell.

### Quick start (API)

```bash
Z=http://localhost:8000
TOKEN=$(curl -s $Z/api/auth/login -H 'Content-Type: application/json' \
  -d '{"username":"admin","password":"admin123"}' | jq -r .access_token)
AUTH="Authorization: Bearer $TOKEN"

# 1. Create a signing key
curl -s $Z/api/linux/gpg-keys -H "$AUTH" -H 'Content-Type: application/json' \
  -d '{"name":"release","algorithm":"ed25519","owner_name":"ACME Packages","owner_email":"packages@acme.io"}'

# 2. Create an APT and a YUM repository (gpg_key_id from step 1)
curl -s $Z/api/linux/repos -H "$AUTH" -H 'Content-Type: application/json' -d '{
  "name":"ACME Ubuntu","slug":"acme-ubuntu","repo_type":"apt","distribution":"noble",
  "components":["main"],"architectures":["amd64","arm64","all"],"gpg_key_id":1,"retention_max_versions":5}'
curl -s $Z/api/linux/repos -H "$AUTH" -H 'Content-Type: application/json' -d '{
  "name":"ACME Rocky 9","slug":"acme-el9","repo_type":"yum","el_version":"9",
  "architectures":["x86_64","aarch64","noarch"],"gpg_key_id":1,"visibility":"private"}'

# 3. Publish packages (Basic Auth with an API token works too: -u ci-user:z9r_xxx)
curl -s -H "$AUTH" -F file=@./acme-agent_1.4.0-1_amd64.deb -F component=main \
  "$Z/api/linux/repos/acme-ubuntu/packages?wait=true"
curl -s -H "$AUTH" -F file=@./acme-agent-1.4.0-1.el9.x86_64.rpm \
  "$Z/api/linux/repos/acme-el9/packages?wait=true"
```

| Endpoint | Description |
|---|---|
| `GET/POST /api/linux/gpg-keys`, `POST /api/linux/gpg-keys/import`, `DELETE /api/linux/gpg-keys/{id}` | Manage signing keys (admin) |
| `GET/POST /api/linux/repos`, `GET/PUT/DELETE /api/linux/repos/{id-or-slug}` | Manage repositories (admin for writes) |
| `GET/POST /api/linux/repos/{slug}/packages`, `DELETE /api/linux/repos/{slug}/packages/{id}` | List / upload / delete packages (developer) |
| `POST /api/linux/repos/{slug}/rebuild` | Force a metadata rebuild |
| `GET /api/linux/repos/{slug}/snippets` | Ready-to-paste client configuration |

### Add the repository on Ubuntu / Debian

The **Client setup** tab of each repository in the UI generates these commands with your server URL filled in.

```bash
# Signing key
sudo install -d -m 0755 /etc/apt/keyrings
curl -fsSL https://repo.example.com/repo/apt/acme-ubuntu/gpg.key | sudo gpg --dearmor --yes -o /etc/apt/keyrings/acme-ubuntu.gpg

# DEB822 source (Ubuntu 24.04+, Debian 12+)
sudo tee /etc/apt/sources.list.d/acme-ubuntu.sources > /dev/null <<'EOF'
Types: deb
URIs: https://repo.example.com/repo/apt/acme-ubuntu
Suites: noble
Components: main
Architectures: amd64 arm64
Signed-By: /etc/apt/keyrings/acme-ubuntu.gpg
EOF

# ...or the legacy one-line format
# echo "deb [arch=amd64,arm64 signed-by=/etc/apt/keyrings/acme-ubuntu.gpg] https://repo.example.com/repo/apt/acme-ubuntu noble main" \
#   | sudo tee /etc/apt/sources.list.d/acme-ubuntu.list

sudo apt update && sudo apt install acme-agent
```

For a **private** APT repository, add the credentials (use an API token as password). Over plain HTTP the `machine` line must start with `http://`, otherwise apt refuses to send the password:

```bash
sudo tee /etc/apt/auth.conf.d/acme-ubuntu.conf > /dev/null <<'EOF'
machine repo.example.com/repo/apt/acme-ubuntu
login ci-user
password z9r_xxxxxxxxxxxxxxxx
EOF
sudo chmod 600 /etc/apt/auth.conf.d/acme-ubuntu.conf
```

### Add the repository on Rocky Linux / RHEL / AlmaLinux

```bash
sudo tee /etc/yum.repos.d/acme-el9.repo > /dev/null <<'EOF'
[acme-el9]
name=ACME Rocky 9
baseurl=https://repo.example.com/repo/yum/acme-el9
enabled=1
gpgcheck=0
repo_gpgcheck=1
gpgkey=https://repo.example.com/repo/yum/acme-el9/gpg.key
# private repository only:
username=ci-user
password=z9r_xxxxxxxxxxxxxxxx
EOF
sudo chmod 600 /etc/yum.repos.d/acme-el9.repo
sudo dnf makecache --repo acme-el9 && sudo dnf install acme-agent
```

`repo_gpgcheck=1` verifies the signed `repomd.xml`. Set `gpgcheck=1` as well if your RPMs are signed by your build pipeline.

### Storage, backups and Nginx

- Repository trees live in `LINUX_REPO_DIR` (`/app/data/linux` in Docker) and exported public keys in `GPG_KEYS_DIR` (`/app/data/gpg_keys`), both inside the `/app/data` volume. Back up the volume **and** `GPG_ENCRYPTION_KEY` / `SECRET_KEY`: without it the stored private keys cannot be decrypted.
- Files are streamed by FastAPI with HTTP range support. For very large mirrors you can let Nginx serve them: set `LINUX_REPO_ACCEL_REDIRECT_PREFIX=/_linux_repo_internal` (Zero9Repo still checks authentication, then answers with `X-Accel-Redirect`) and add:

```nginx
location /_linux_repo_internal/ {
    internal;
    alias /var/lib/docker/volumes/zero9repo_data/_data/linux/;   # host path of /app/data/linux
}
```

- Running from source needs `gpg`, `createrepo_c` (`apt install gnupg createrepo-c` or `dnf install gnupg2 createrepo_c`) and `dpkg-deb` for zstd-compressed `.deb` files. The Docker image already contains them.

---

## 📁 Project Directory Structure

```text
├── backend/
│   ├── app/
│   │   ├── api/                  # REST Routers (auth, users, repos, explorer, stats, dispatcher)
│   │   ├── core/                 # Config, Database engine, Security (Bcrypt, JWT), RBAC
│   │   ├── models/               # SQLAlchemy Models (User, ApiToken, Repository, Artifact)
│   │   ├── schemas/              # Pydantic Request/Response Models
│   │   ├── services/             # Storage Engine, Proxy Client, Maven/NPM/Docker/PyPI Engines
│   │   │   └── linux/            # APT/YUM: package parsers, GPG signing, indexers, locking, snippets
│   │   ├── ui/                   # Built Web UI (output of `npm run build`, git-ignored)
│   │   └── main.py               # FastAPI App & Startup Seeding
│   ├── tests/                    # End-to-End Test Suite
│   └── requirements.txt          # Python Dependencies
├── frontend/
│   ├── src/
│   │   ├── api/                  # Axios Client & React Query Hooks
│   │   ├── components/           # Dashboard, Storage Explorer, Repo Manager, Snippets, Users
│   │   ├── context/              # Auth Context
│   │   ├── types/                # TypeScript Interfaces
│   │   ├── App.tsx               # App Root & Navigation
│   │   └── main.tsx              # React DOM Bootstrap
│   ├── package.json              # Frontend Dependencies
│   └── vite.config.ts            # Vite Configuration & Backend Proxy
├── data/                         # Persistent Storage (SQLite DB, Uploaded & Cached Packages)
├── Dockerfile                    # Multi-stage Container Build
├── docker-compose.yml            # Production Compose Stack
├── docker-compose.postgres.yml   # Optional PostgreSQL override
├── README.md                     # English Documentation
└── README.vi.md                  # Vietnamese Documentation
```

---

## 🛡️ License

This project is open-source and licensed under the [Apache License 2.0](LICENSE).
