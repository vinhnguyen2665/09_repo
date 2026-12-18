# ⚡ Zero9Repo - Hệ Thống Quản Lý Kho Gói Package Đa Nền Tảng

[![License: Apache 2.0](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](https://opensource.org/licenses/Apache-2.0)
[![Python: 3.12+](https://img.shields.io/badge/Python-3.12%2B-blue.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688.svg)](https://fastapi.tiangolo.com)
[![React: 18](https://img.shields.io/badge/React-18-61dafb.svg)](https://reactjs.org/)
[![TailwindCSS](https://img.shields.io/badge/Tailwind-3.4-38bdf8.svg)](https://tailwindcss.com/)
[![Docker](https://img.shields.io/badge/Docker-Ready-2496ed.svg)](https://www.docker.com/)

[**English Documentation**](./README.md)

**Zero9Repo** là hệ thống Repository Manager. Dự án được phát triển bằng **Python 3.12+ FastAPI**, **SQLAlchemy 2.0 Async ORM**, **Aiofiles**, cùng giao diện Web Dashboard quản trị hiện đại bằng **React + TypeScript + Tailwind CSS + Ant Design**.

---

## 🌟 Tính Năng Nổi Bật & Kiến Trúc

### 1. Hỗ Trợ 4 Hệ Sinh Thái Package Phổ Biến Nhất
- **☕ Maven / Gradle Engine** (`/repository/maven-private/`, `/repository/maven-proxy/`, `/repository/maven-group/`):
  - Hỗ trợ đầy đủ các HTTP method `GET`, `PUT`, `HEAD`.
  - Quản lý các file Artifacts (`.jar`, `.war`, `.aar`, `.pom`) và tự động tính toán mã checksum (`.sha1`, `.md5`, `.sha256`).
  - **Dịch vụ gộp `maven-metadata.xml` động (Dynamic Merge Service)**: Khi người dùng kéo package từ Group Repo, hệ thống tự động gộp metadata giữa repo nội bộ và proxy upstream để client luôn nhìn thấy đúng phiên bản `LATEST` và `RELEASE`.
  - Tương thích trực tiếp với lệnh `mvn deploy` và Gradle task `publish`.
- **📦 NPM Registry Engine** (`/repository/npm-private/`, `/repository/npm-proxy/`, `/repository/npm-group/`):
  - Hỗ trợ xác thực người dùng chuẩn CouchDB (`/-/user/org.couchdb.user:*`).
  - Hỗ trợ lệnh `npm publish` (tự động giải nén tarball base64, lập chỉ mục và tạo metadata phiên bản).
  - Tự động proxy fallback và lưu cache từ `https://registry.npmjs.org/`.
- **🐳 Docker / OCI Container Registry Engine** (`/v2/`):
  - Tuân thủ đặc tả OCI Image Specification v1.0 & Docker Registry HTTP API V2.
  - Hỗ trợ quản lý Image Manifest (`/v2/<name>/manifests/<tag>`) và Layer Blobs (`/v2/<name>/blobs/<digest>`).
  - Hỗ trợ upload blob theo chunk hoặc monolithic (`/v2/<name>/blobs/uploads/`).
  - Tương thích hoàn toàn với các lệnh `docker login`, `docker tag`, `docker push` và `docker pull`.
- **🐍 Python PyPI Engine** (`/repository/pypi-private/`, `/repository/pypi-proxy/`, `/repository/pypi-group/`):
  - Hỗ trợ chuẩn PEP 503 Simple Repository API cho lệnh `pip install`.
  - Hỗ trợ multipart upload chuẩn PEP 508 cho lệnh `twine upload`.
  - Tự động kéo và lưu cache các file wheel (`.whl`) và source (`.tar.gz`) từ PyPI.org.

### 2. Ba Loại Repository & Cơ Chế Cache Thông Minh
Với mỗi định dạng package (Maven, NPM, Docker, PyPI), Zero9Repo hỗ trợ 3 loại repository:
1. **Hosted (Nội bộ / Private)**: Dùng để lưu trữ trực tiếp các package nội bộ do đội ngũ phát triển tải lên ổ cứng local.
2. **Proxy**: Tự động lazy-fetch (tải khi có yêu cầu) các package từ các registry trung tâm (Maven Central, npmjs.org, PyPI.org) khi máy khách yêu cầu, sau đó lưu trữ vĩnh viễn trên ổ cứng với thời gian TTL có thể tùy chỉnh.
3. **Group (Nhóm hợp nhất)**: Điểm truy cập duy nhất kết hợp nhiều repo Hosted và Proxy theo thứ tự ưu tiên. **Đặc biệt: Nếu package chưa có trong repo nội bộ, hệ thống sẽ tự động kéo từ proxy upstream về và lưu trữ lại trên ổ cứng nội bộ**, giúp các lần tải tiếp theo nhanh chóng và không phụ thuộc mạng ngoài.

### 3. Tầng Lưu Trữ Bất Đồng Bộ & Tối Ưu Băng Thông
- **Async I/O (`aiofiles`)**: Sử dụng FastAPI `StreamingResponse` với hỗ trợ header `Range: bytes=start-end`, giúp truyền tải các file dung lượng lớn (>1GB) với mức chiếm dụng RAM xấp xỉ bằng 0.
- **Storage Explorer**: Giao diện cây thư mục trực quan, kiểm tra mã băm SHA1/MD5/SHA256, trình xem trước code/XML/JSON tích hợp sẵn, và xóa artifact đệ quy an toàn.

### 4. Bảo Mật & Phân Quyền Vai Trò (RBAC)
- **Phương thức xác thực**: JWT Bearer Token, HTTP Basic Auth (dành cho Maven, Gradle, NPM, Pip, Twine, Docker CLI) và Personal API Token (`z9r_...`).
- **3 Cấp độ phân quyền**:
  - `Admin`: Toàn quyền quản trị hệ thống, thêm/xóa repo, quản lý người dùng.
  - `Developer`: Quyền deploy/publish package (`mvn deploy`, `npm publish`, `docker push`, `twine upload`) và tải package.
  - `Reader`: Quyền chỉ đọc (download/pull package).
- **Mã hóa mật khẩu**: Sử dụng thuật toán Bcrypt với salt an toàn.
- **Tài khoản mặc định ban đầu**: Tự động khởi tạo khi chạy lần đầu (`admin` / `admin123`).

---

## 🚀 Hướng Dẫn Cài Đặt & Triển Khai (Deploy)

### Cách 1: Triển Khai Bằng Docker Compose (Khuyên dùng cho Production)

1. Clone mã nguồn về máy:
   ```bash
   git clone https://github.com/vinhnguyen2665/09_repo.git
   cd 09_repo
   ```

2. Khởi chạy toàn bộ hệ thống bằng Docker Compose:
   ```bash
   docker-compose up -d --build
   ```

3. Xem log hoạt động:
   ```bash
   docker-compose logs -f zero9repo
   ```

4. Truy cập giao diện quản trị Web Dashboard:
   - **Địa chỉ**: `http://localhost:8000`
   - **Tài khoản mặc định**: `admin`
   - **Mật khẩu mặc định**: `admin123`

Toàn bộ dữ liệu (cơ sở dữ liệu SQLite mặc định — xem mục **Cấu Hình Cơ Sở Dữ Liệu** bên dưới để dùng PostgreSQL, các artifact tải lên và cache proxy) được lưu trữ an toàn trong volume `zero9repo_data` (hoặc thư mục `./data`).

---

### Cách 2: Chạy Bằng Docker Độc Lập

```bash
# Build image Docker
docker build -t zero9repo:latest .

# Chạy container và gắn volume dữ liệu
docker run -d \
  --name zero9repo-app \
  -p 8000:8000 \
  -v $(pwd)/data:/app/data \
  -e SECRET_KEY="chuoi-khoa-bao-mat-production-2026" \
  -e ADMIN_USERNAME="admin" \
  -e ADMIN_PASSWORD="admin123" \
  zero9repo:latest
```

---

### Cách 3: Chạy Trực Tiếp Từ Mã Nguồn (Không Dùng Docker)

Chạy bản production ngay trên máy: backend phục vụ cả API lẫn giao diện Web Dashboard đã build trên cùng một cổng.

**Yêu cầu**: Python 3.12+, Node.js 20+ và npm. Tuỳ chọn: một PostgreSQL server (xem mục **Cấu Hình Cơ Sở Dữ Liệu** bên dưới).

1. Build frontend (kết quả nằm ở `backend/app/ui`, backend sẽ tự động phục vụ thư mục này):
   ```bash
   cd frontend
   npm ci
   npm run build
   cd ..
   ```

2. Cài đặt thư viện cho backend:
   ```bash
   cd backend
   python -m venv venv
   # Linux/macOS:
   source venv/bin/activate
   # Windows (PowerShell):
   .\venv\Scripts\Activate.ps1

   pip install -r requirements.txt
   ```

3. Tạo file cấu hình và chỉnh sửa (database, `SECRET_KEY`, tài khoản admin):
   ```bash
   cp .env.sample .env        # Windows: copy .env.sample .env
   ```

4. Khởi chạy server (chạy trong thư mục `backend/` — file `.env` và thư mục `./data` được tính theo thư mục này):
   ```bash
   uvicorn app.main:app --host 0.0.0.0 --port 8000
   ```

5. Mở `http://localhost:8000` và đăng nhập bằng `admin` / `admin123`.

Artifact tải lên và cache proxy được lưu trong `backend/data/` (cùng file SQLite `backend/data/zero9repo.db` nếu dùng SQLite).

> Để chạy nền trên Linux, có thể tạo một systemd service, ví dụ `ExecStart=/duong/dan/09_repo/backend/venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000` với `WorkingDirectory=/duong/dan/09_repo/backend`.

---

## 🗄️ Cấu Hình Cơ Sở Dữ Liệu (SQLite / PostgreSQL)

Mặc định dùng SQLite, không cần cài đặt gì thêm. Để dùng PostgreSQL, khai báo trong `backend/.env` (hoặc biến môi trường):

```dotenv
DB_TYPE=postgresql
DB_HOST=localhost
DB_PORT=5432
DB_USER=postgres
DB_PASSWORD=postgres
DB_NAME=zero9repo
```

- Database `zero9repo` được tự động tạo ở lần khởi động đầu tiên nếu user có quyền `CREATEDB` (superuser `postgres` mặc định có quyền này). Nếu không, hãy tạo trước: `createdb -U postgres zero9repo`.
- Các bảng, tài khoản admin và repository mặc định được tạo khi khởi động, giống hệt khi dùng SQLite.
- Hoặc khai báo URL đầy đủ (sẽ ghi đè mọi giá trị `DB_*`): `DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/zero9repo`.
- Đổi database không tự chuyển dữ liệu cũ; database mới sẽ bắt đầu trống. File artifact trong `data/storage` không bị ảnh hưởng.

**Docker Compose kèm container PostgreSQL:**
```bash
docker-compose -f docker-compose.yml -f docker-compose.postgres.yml up -d --build
```

**Docker kết nối PostgreSQL đang chạy trên máy host (`localhost:5432`):** bên trong container, `localhost` là chính container, nên cần trỏ về máy host:
```bash
docker run -d --name zero9repo-app -p 8000:8000 \
  --add-host=host.docker.internal:host-gateway \
  -v $(pwd)/data:/app/data \
  -e DATABASE_URL="postgresql+asyncpg://postgres:postgres@host.docker.internal:5432/zero9repo" \
  zero9repo:latest
```

---

## 💻 Hướng Dẫn Cài Đặt Môi Trường Phát Triển (Local Dev)

### Yêu Cầu Hệ Thống
- **Python 3.12+**
- **Node.js 20+** và **npm**

### Bước 1: Khởi Chạy Backend (FastAPI)
```bash
cd backend

# Tạo và kích hoạt môi trường ảo
python -m venv venv

# Trên Windows (PowerShell):
.\venv\Scripts\Activate.ps1
# Trên Linux/macOS:
source venv/bin/activate

# Cài đặt các thư viện phụ thuộc
pip install -r requirements.txt

# Tuỳ chọn: copy file cấu hình, đặt DB_TYPE=postgresql để dùng PostgreSQL
cp .env.sample .env

# Khởi chạy server FastAPI
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```
Swagger UI tài liệu API sẽ có tại: `http://localhost:8000/docs`.

### Bước 2: Khởi Chạy Frontend (React + Vite)
```bash
cd frontend

# Cài đặt dependencies
npm install

# Chạy dev server
npm run dev
```
Giao diện phát triển sẽ có tại: `http://localhost:3000` (được proxy tự động sang backend `:8000`).

### Bước 3: Chạy Bộ Test Tự Động
```bash
cd backend
.\venv\Scripts\python.exe -m pytest -v -s tests/test_all_engines.py
```

---

## 📋 Hướng Dẫn Kết Nối Các Client Lập Trình

### 1. Kết Nối Maven

#### A. Cấu hình chứng thực trong file `~/.m2/settings.xml`:
```xml
<settings>
  <servers>
    <server>
      <id>zero9repo</id>
      <username>admin</username>
      <password>admin123</password> <!-- Hoặc mã API Token z9r_... -->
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

#### B. Cấu hình triển khai (Deploy) trong `pom.xml` của dự án:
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
Lệnh deploy:
```bash
mvn clean deploy
```

---

### 2. Kết Nối Gradle

Trong file `build.gradle` (Groovy DSL):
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
Lệnh publish:
```bash
gradle publish
```

---

### 3. Kết Nối NPM

#### A. Cấu hình file `.npmrc` trong dự án:
```ini
registry=http://localhost:8000/repository/npm-group/
//localhost:8000/repository/npm-private/:_authToken=z9r_API_TOKEN_CUA_BAN
always-auth=true
```

#### B. Publish package lên Zero9Repo:
```bash
# Đặt registry publish về repo hosted
npm config set registry http://localhost:8000/repository/npm-private/

# Đăng gói
npm publish
```

---

### 4. Kết Nối Docker CLI

```bash
# 1. Đăng nhập vào Registry Zero9Repo
docker login localhost:8000
# Tên đăng nhập: admin
# Mật khẩu: admin123 (hoặc API Token)

# 2. Gắn tag cho image
docker tag my-image:latest localhost:8000/my-image:1.0.0

# 3. Đẩy image lên Zero9Repo
docker push localhost:8000/my-image:1.0.0

# 4. Kéo image về máy
docker pull localhost:8000/my-image:1.0.0
```

---

### 5. Kết Nối Python / Pip & Twine

#### A. Cấu hình Pip (`~/.pip/pip.conf` trên Linux/macOS hoặc `%APPDATA%\pip\pip.ini` trên Windows):
```ini
[global]
index-url = http://localhost:8000/repository/pypi-group/simple/
trusted-host = localhost
```
Cài đặt package:
```bash
pip install requests
```

#### B. Upload package bằng Twine (`~/.pypirc`):
```ini
[distutils]
index-servers =
    zero9repo

[zero9repo]
repository = http://localhost:8000/repository/pypi-private/
username = __token__
password = z9r_API_TOKEN_CUA_BAN
```
Lệnh upload file bản dựng:
```bash
twine upload --repository zero9repo dist/*
```

---

## 🐧 Linux Package Repository (APT / YUM-DNF)

Zero9Repo có thể host **Linux package repository có ký số GPG** để `apt` (Debian / Ubuntu) và `dnf`/`yum` (RHEL / Rocky / AlmaLinux) dùng trực tiếp. Quản lý trong Web UI ở mục **Linux Repos** hoặc qua REST API.

### Cơ chế hoạt động

| | APT (Debian / Ubuntu) | YUM / DNF (RHEL / Rocky / Alma) |
|---|---|---|
| URL cho client | `/repo/apt/<slug>` | `/repo/yum/<slug>` |
| Upload | `.deb` | `.rpm` |
| Cấu hình | `distribution` (codename: `noble`, `bookworm`…), `components` (`main`, `contrib`…), `architectures` (`amd64`, `arm64`, `all`…) | `el_version` (`8`, `9`, `10`), `architectures` (`x86_64`, `aarch64`, `noarch`…) |
| Metadata | `dists/<codename>/<component>/binary-<arch>/Packages{,.gz,.xz}` + `Release`, sinh trực tiếp bằng Python | `repodata/repomd.xml` + `primary` / `filelists` / `other`, sinh bằng `createrepo_c` |
| Ký số | `Release` → `InRelease` (clearsign) + `Release.gpg` | `repodata/repomd.xml` → `repomd.xml.asc` |
| Public key | `/repo/apt/<slug>/gpg.key` | `/repo/yum/<slug>/gpg.key` |

- **GPG key**: tạo mới (Ed25519 / RSA) hoặc import private key armored có sẵn (kèm passphrase nếu có). Private key được **mã hóa** khi lưu DB (Fernet, khóa lấy từ `GPG_ENCRYPTION_KEY` hoặc `SECRET_KEY`) và không bao giờ trả ra API. Việc ký chạy trong keyring tạm, xóa ngay sau mỗi lần.
- **Upload** được bóc tách metadata (tên, version, arch, maintainer, mô tả, sha256…) và kiểm tra: arch phải được bật cho repo; trùng version trả về HTTP 409 trừ khi gửi `overwrite=true`.
- **Danh sách codename**: form APT gợi ý codename Debian / Ubuntu (vd. `resolute` = Ubuntu 26.04 LTS) lấy từ `distro-info-data`. Danh sách tự cập nhật mỗi `DISTRO_INFO_REFRESH_HOURS` (24 giờ) từ `DISTRO_INFO_REMOTE_URL`, nếu không có mạng thì dùng gói hệ thống (được `apt upgrade` cập nhật) rồi đến danh sách có sẵn, nên có bản mới là thấy ngay mà không cần nâng cấp Zero9Repo. Ép cập nhật bằng `GET /api/linux/distributions?refresh=true`; server offline thì đặt `DISTRO_INFO_REMOTE_URL=` (rỗng). Vẫn có thể gõ tay codename bất kỳ.
- **EL version**: form YUM/DNF liệt kê các bản Enterprise Linux (RHEL, Rocky, Alma, Oracle, CentOS Stream) kèm ngày hết hạn hỗ trợ, tự cập nhật mỗi 24 giờ từ [endoflife.date](https://endoflife.date) (`EL_INFO_REMOTE_URL`, để rỗng nếu offline) và có danh sách dự phòng sẵn. Bản đã hết hạn (cả codename APT lẫn EL version) vẫn chọn được và có nhãn **EOL**.
- **Retention**: đặt `retention_max_versions` để chỉ giữ N version mới nhất của mỗi package (so sánh version theo chuẩn Debian / RPM).
- **Index nền**: mỗi lần upload / xóa sẽ xếp hàng rebuild metadata, gộp các request dồn dập, khóa theo từng repo (asyncio + `flock`); trạng thái (`idle`, `indexing`, `ready`, `error`) và log gần nhất hiển thị trên UI. Thêm `?wait=true` khi upload để chờ metadata sẵn sàng (tiện cho CI).
- **Repo private** yêu cầu HTTP Basic Auth bằng username + mật khẩu hoặc API token của Zero9Repo; `apt` (`/etc/apt/auth.conf.d`) và `dnf` (`username=` / `password=`) đều hỗ trợ sẵn. Endpoint `gpg.key` luôn public.
- **Bảo mật**: slug, codename, component, arch, tên file đều được validate theo whitelist; mọi đường dẫn được resolve và chặn thoát khỏi thư mục repo; công cụ ngoài (`gpg`, `createrepo_c`, `dpkg-deb`) luôn gọi bằng argument list, không qua shell.

### Bắt đầu nhanh (API)

```bash
Z=http://localhost:8000
TOKEN=$(curl -s $Z/api/auth/login -H 'Content-Type: application/json' \
  -d '{"username":"admin","password":"admin123"}' | jq -r .access_token)
AUTH="Authorization: Bearer $TOKEN"

# 1. Tạo khóa ký
curl -s $Z/api/linux/gpg-keys -H "$AUTH" -H 'Content-Type: application/json' \
  -d '{"name":"release","algorithm":"ed25519","owner_name":"ACME Packages","owner_email":"packages@acme.io"}'

# 2. Tạo repo APT và YUM (gpg_key_id lấy từ bước 1)
curl -s $Z/api/linux/repos -H "$AUTH" -H 'Content-Type: application/json' -d '{
  "name":"ACME Ubuntu","slug":"acme-ubuntu","repo_type":"apt","distribution":"noble",
  "components":["main"],"architectures":["amd64","arm64","all"],"gpg_key_id":1,"retention_max_versions":5}'
curl -s $Z/api/linux/repos -H "$AUTH" -H 'Content-Type: application/json' -d '{
  "name":"ACME Rocky 9","slug":"acme-el9","repo_type":"yum","el_version":"9",
  "architectures":["x86_64","aarch64","noarch"],"gpg_key_id":1,"visibility":"private"}'

# 3. Đẩy package (có thể dùng Basic Auth với API token: -u ci-user:z9r_xxx)
curl -s -H "$AUTH" -F file=@./acme-agent_1.4.0-1_amd64.deb -F component=main \
  "$Z/api/linux/repos/acme-ubuntu/packages?wait=true"
curl -s -H "$AUTH" -F file=@./acme-agent-1.4.0-1.el9.x86_64.rpm \
  "$Z/api/linux/repos/acme-el9/packages?wait=true"
```

### Thêm repo trên Ubuntu / Debian

Tab **Client setup** trong trang chi tiết repo sinh sẵn các lệnh này với URL server của bạn.

```bash
sudo install -d -m 0755 /etc/apt/keyrings
curl -fsSL https://repo.example.com/repo/apt/acme-ubuntu/gpg.key | sudo gpg --dearmor --yes -o /etc/apt/keyrings/acme-ubuntu.gpg

# Định dạng DEB822 (Ubuntu 24.04+, Debian 12+)
sudo tee /etc/apt/sources.list.d/acme-ubuntu.sources > /dev/null <<'EOF'
Types: deb
URIs: https://repo.example.com/repo/apt/acme-ubuntu
Suites: noble
Components: main
Architectures: amd64 arm64
Signed-By: /etc/apt/keyrings/acme-ubuntu.gpg
EOF

# ...hoặc định dạng cũ một dòng
# echo "deb [arch=amd64,arm64 signed-by=/etc/apt/keyrings/acme-ubuntu.gpg] https://repo.example.com/repo/apt/acme-ubuntu noble main" \
#   | sudo tee /etc/apt/sources.list.d/acme-ubuntu.list

sudo apt update && sudo apt install acme-agent
```

Với repo APT **private**, thêm thông tin đăng nhập (dùng API token làm password). Nếu server chạy HTTP thường, dòng `machine` phải bắt đầu bằng `http://`, nếu không apt sẽ không gửi mật khẩu:

```bash
sudo tee /etc/apt/auth.conf.d/acme-ubuntu.conf > /dev/null <<'EOF'
machine repo.example.com/repo/apt/acme-ubuntu
login ci-user
password z9r_xxxxxxxxxxxxxxxx
EOF
sudo chmod 600 /etc/apt/auth.conf.d/acme-ubuntu.conf
```

### Thêm repo trên Rocky Linux / RHEL / AlmaLinux

```bash
sudo tee /etc/yum.repos.d/acme-el9.repo > /dev/null <<'EOF'
[acme-el9]
name=ACME Rocky 9
baseurl=https://repo.example.com/repo/yum/acme-el9
enabled=1
gpgcheck=0
repo_gpgcheck=1
gpgkey=https://repo.example.com/repo/yum/acme-el9/gpg.key
# chỉ cần cho repo private:
username=ci-user
password=z9r_xxxxxxxxxxxxxxxx
EOF
sudo chmod 600 /etc/yum.repos.d/acme-el9.repo
sudo dnf makecache --repo acme-el9 && sudo dnf install acme-agent
```

`repo_gpgcheck=1` kiểm tra chữ ký của `repomd.xml`. Bật thêm `gpgcheck=1` nếu các file RPM đã được ký trong pipeline build.

### Lưu trữ, backup và Nginx

- Cây thư mục repo nằm ở `LINUX_REPO_DIR` (`/app/data/linux` trong Docker), public key export ở `GPG_KEYS_DIR` (`/app/data/gpg_keys`), đều trong volume `/app/data`. Hãy backup volume **cùng với** `GPG_ENCRYPTION_KEY` / `SECRET_KEY`, thiếu nó thì không giải mã được private key.
- File được FastAPI stream (hỗ trợ HTTP Range). Với mirror lớn có thể để Nginx phục vụ file: đặt `LINUX_REPO_ACCEL_REDIRECT_PREFIX=/_linux_repo_internal` (Zero9Repo vẫn kiểm tra quyền rồi trả `X-Accel-Redirect`) và thêm:

```nginx
location /_linux_repo_internal/ {
    internal;
    alias /var/lib/docker/volumes/zero9repo_data/_data/linux/;   # đường dẫn host của /app/data/linux
}
```

- Chạy từ source cần `gpg`, `createrepo_c` (`apt install gnupg createrepo-c` hoặc `dnf install gnupg2 createrepo_c`) và `dpkg-deb` cho file `.deb` nén zstd. Docker image đã cài sẵn.

---

## 📁 Cấu Trúc Thư Mục Dự Án

```text
├── backend/
│   ├── app/
│   │   ├── api/                  # Các router REST (auth, users, repos, explorer, stats, dispatcher)
│   │   ├── core/                 # Cấu hình, Database Engine, Bảo mật (Bcrypt, JWT), Phân quyền RBAC
│   │   ├── models/               # Model SQLAlchemy (User, ApiToken, Repository, Artifact)
│   │   ├── schemas/              # Schema Pydantic cho Request & Response
│   │   ├── services/             # Engine lưu trữ, Proxy Client, Xử lý Maven/NPM/Docker/PyPI
│   │   ├── ui/                   # Giao diện Web đã build (kết quả `npm run build`, không commit)
│   │   └── main.py               # Ứng dụng chính FastAPI & Cơ chế tự động seed dữ liệu
│   ├── tests/                    # Bộ kiểm thử End-to-End toàn diện
│   └── requirements.txt          # Danh sách thư viện Python
├── frontend/
│   ├── src/
│   │   ├── api/                  # Axios Client & React Query Hooks
│   │   ├── components/           # Dashboard, Storage Explorer, Repo Manager, Snippets, Users
│   │   ├── context/              # Context quản lý phiên đăng nhập (Auth Context)
│   │   ├── types/                # Interface định kiểu dữ liệu TypeScript
│   │   ├── App.tsx               # Component gốc & Điều hướng Tab
│   │   └── main.tsx              # Điểm khởi động ứng dụng React
│   ├── package.json              # Danh sách thư viện NPM Frontend
│   └── vite.config.ts            # Cấu hình Vite & Proxy kết nối Backend
├── data/                         # Thư mục dữ liệu bền vững (SQLite DB, Uploads & Proxy Cache)
├── Dockerfile                    # File build Docker đa tầng (Multi-stage)
├── docker-compose.yml            # File cấu hình triển khai Docker Compose
├── docker-compose.postgres.yml   # Tuỳ chọn: chạy kèm PostgreSQL
├── README.md                     # Tài liệu tiếng Anh
└── README.vi.md                  # Tài liệu tiếng Việt
```

---

## 🛡️ Giấy Phép Bản Quyền

Dự án được phát hành mã nguồn mở theo giấy phép [Apache License 2.0](LICENSE).
