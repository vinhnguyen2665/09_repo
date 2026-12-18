Bạn là Senior Full-stack & Linux Infrastructure Engineer. Hãy phân tích mã nguồn hiện tại của project `https://github.com/vinhnguyen2665/09_repo` và triển khai thêm module **Tạo & Quản lý Linux Package Repository** hỗ trợ đa hệ điều hành (tập trung trước vào **APT** cho Debian/Ubuntu và **YUM/DNF** cho RHEL/CentOS/Rocky/AlmaLinux; thiết kế kiến trúc mở rộng để sau này dễ thêm Alpine `apk` hoặc Arch `pacman`).

## 1. Phân tích trước khi code
- Đọc cấu trúc thư mục, tech stack, database schema, cơ chế lưu trữ file, auth/RBAC, background job/queue và convention code hiện tại của repo `09_repo`.
- Đề xuất phương án tích hợp bám sát kiến trúc hiện có (không tự ý đổi framework hay làm hỏng các tính năng cũ).
- Trình bày ngắn gọn kế hoạch thay đổi (DB migration, API, service/worker, UI, Docker/Nginx config) trước khi sửa code.

## 2. Yêu cầu chức năng cốt lõi

### A. Quản lý Repository (CRUD)
- Tạo/sửa/xóa/bật-tắt repository với các thuộc tính:
  - `name`, `slug` (dùng làm path URL, ví dụ: `/repo/apt/<slug>` hoặc `/repo/yum/<slug>`), `description`.
  - `type`: `apt` | `yum` (dễ mở rộng thêm loại khác).
  - `visibility`: `public` | `private` (nếu `private`, hỗ trợ xác thực qua token/Basic Auth tương thích trực tiếp với `sources.list` và `.repo`).
  - Tham số riêng theo loại:
    - **APT:** `distribution` / `codename` (vd: `noble`, `jammy`, `bookworm`), `components` (vd: `main`, `contrib`, `non-free`), `architectures` (vd: `amd64`, `arm64`, `all`).
    - **YUM/DNF:** `el_version` (vd: `8`, `9`), `basearch` (vd: `x86_64`, `aarch64`, `noarch`).
- Hỗ trợ tùy chọn tự động dọn dẹp phiên bản cũ (retention policy: giữ tối đa N version gần nhất của mỗi package).

### B. Quản lý GPG Key & Ký số (Signing)
- Cho phép tạo mới cặp khóa GPG (RSA/ED25519) hoặc import khóa có sẵn (private key lưu trữ mã hóa ở backend, không trả ra API).
- Gắn GPG key cho từng repository.
- Cung cấp endpoint tải public key (ví dụ: `/repo/<type>/<slug>/gpg.key`) để client import dễ dàng.
- Tự động ký metadata:
  - **APT:** Ký `Release` -> tạo `InRelease` và `Release.gpg`.
  - **YUM/DNF:** Ký `repodata/repomd.xml` -> tạo `repomd.xml.asc` (và cung cấp public key).

### C. Quản lý Package (Upload / Xóa / Metadata)
- Upload file package qua UI hoặc API (multipart upload):
  - `.deb` cho APT repository.
  - `.rpm` cho YUM/DNF repository.
- Tự động kiểm tra và bóc tách metadata của gói (tên gói, version, arch, size, sha256, maintainer, description) bằng công cụ phù hợp (`dpkg-deb` / `rpm` hoặc thư viện tương đương).
- Ngăn chặn trùng lặp phiên bản (hoặc cho phép overwrite có kiểm soát).
- Hỗ trợ xóa package khỏi repository và tự động trigger rebuild metadata.
- Xử lý việc tạo/rebuild metadata bất đồng bộ (background job/worker) hoặc dùng cơ chế lock theo từng repository để tránh race condition khi nhiều request upload cùng lúc.

### D. Sinh & Phục vụ Metadata chuẩn Linux
- **Với APT (Debian/Ubuntu):**
  - Sinh cấu trúc chuẩn: `dists/<codename>/<component>/binary-<arch>/Packages`, `Packages.gz`, `Packages.xz`, `Release`, `Release.gpg`, `InRelease` và thư mục `pool/`.
  - Hỗ trợ sử dụng `reprepro`, `apt-ftparchive` hoặc `dpkg-scanpackages` (chọn công cụ ổn định, dễ đóng gói trong Docker image của project).
- **Với YUM/DNF (RHEL/Rocky/Alma):**
  - Sinh cấu trúc chuẩn: `repodata/repomd.xml` cùng các file `primary`, `filelists`, `other` bằng `createrepo_c`.
- Đảm bảo hỗ trợ cấu hình phục vụ file tĩnh tốc độ cao qua backend hoặc Nginx reverse proxy (nếu project có Nginx/storage S3 thì tích hợp cho phù hợp).

### E. Hướng dẫn cấu hình Client (Auto-generated Snippets)
- Trên giao diện chi tiết của mỗi repository, tự động sinh các câu lệnh copy-paste để máy client kết nối ngay:
  - **Ubuntu/Debian:** Cả định dạng mới **DEB822** (`.sources` với `Signed-By: /etc/apt/keyrings/...`) và định dạng cũ (`.list`), kèm lệnh `curl` tải GPG key và `sudo apt update`.
  - **RHEL/Rocky/AlmaLinux:** Nội dung file `/etc/yum.repos.d/<slug>.repo` kèm lệnh `sudo dnf makecache`.
  - Nếu là repo `private`, sinh mẫu có kèm auth token/username-password tương ứng.

## 3. Yêu cầu phi chức năng & Bảo mật
- **Chống Path Traversal & Command Injection:** Validate chặt chẽ `slug`, `codename`, `component`, `arch`, tên file upload; tuyệt đối không nối chuỗi input trực tiếp vào shell command (dùng argument array an toàn).
- **Integrity & Locking:** Dùng file lock hoặc distributed lock theo `repo_id` khi chạy `createrepo_c` / `reprepro` / `gpg`.
- **Audit Log & Status:** Ghi lại trạng thái lần sync/rebuild metadata gần nhất (`idle` | `indexing` | `ready` | `error` + log lỗi nếu có) để hiển thị trên UI.
- **Docker:** Cập nhật `Dockerfile` để cài sẵn các package cần thiết (`gnupg`, `dpkg-dev`, `apt-utils` hoặc `reprepro`, `createrepo-c`, `rpm`) và đảm bảo volume lưu trữ persistent cho `gpg_keys` và `repo_data`.

## 4. Đầu ra mong muốn
1. Phân tích nhanh codebase `09_repo` hiện tại và thiết kế chi tiết module Linux Repository (DB schema, API routes, folder layout trên disk).
2. Triển khai code hoàn chỉnh cho backend, worker/indexer, frontend UI, và cập nhật `Dockerfile` / config liên quan.
3. Viết unit/integration test tối thiểu cho: tạo repo, validate/parse file upload (`.deb`/`.rpm`), chống path traversal, và lệnh generate metadata.
4. Cập nhật `README.md` hướng dẫn cấu hình và sử dụng thực tế (kèm ví dụ thêm repo vào Ubuntu và Rocky Linux).

Hãy bắt đầu bằng việc kiểm tra cấu trúc hiện tại của project `09_repo`.
