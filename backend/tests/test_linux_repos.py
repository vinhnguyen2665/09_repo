"""
Tests for the Linux package repository module (APT / YUM-DNF).

Run from backend/:  python -m pytest -q tests/test_linux_repos.py
YUM tests need `rpmbuild` + `createrepo_c`; signing tests need `gpg`.
They are skipped automatically when those tools are missing.
"""
import base64
import gzip
import io
import os
import shutil
import subprocess
import tarfile
import tempfile
import uuid
from pathlib import Path

import httpx
import pytest

from app.core.config import settings
from app.main import app, init_db_and_seed
from app.services.linux import validators as v
from app.services.linux.indexers import AptIndexer, YumIndexer
from app.services.linux.package_parser import PackageParseError, parse_deb, parse_rpm
from app.services.linux.snippets import build_snippets
from app.services.linux.versions import compare_deb_versions, rpmvercmp
from app.models.linux_repo import LinuxPackage, LinuxRepository, LinuxRepoType, RepoVisibility

BASE_URL = "http://testserver"
HAS_GPG = shutil.which(settings.GPG_BINARY) is not None
HAS_YUM_TOOLS = shutil.which("rpmbuild") is not None and shutil.which(settings.CREATEREPO_BINARY) is not None


# ------------------------------------------------------------- fixtures ----

def _ar_member(name: str, data: bytes) -> bytes:
    header = f"{name:<16}{0:<12}{0:<6}{0:<6}{100644:<8}{len(data):<10}`\n".encode()
    return header + data + (b"\n" if len(data) % 2 else b"")


def make_deb(name="hello-z9r", version="1.0.0-1", arch="amd64", extra_control="") -> bytes:
    """Build a minimal but valid .deb in pure Python (no dpkg needed)."""
    control = (
        f"Package: {name}\nVersion: {version}\nArchitecture: {arch}\n"
        "Maintainer: Zero9 Test <test@zero9repo.io>\nInstalled-Size: 1\nSection: utils\nPriority: optional\n"
        f"{extra_control}"
        "Description: Test package for Zero9Repo\n Long description line.\n .\n Second paragraph.\n"
    ).encode()

    def tar_gz(files: dict) -> bytes:
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tf:
            for fname, content in files.items():
                info = tarfile.TarInfo(fname)
                info.size = len(content)
                info.mode = 0o644
                tf.addfile(info, io.BytesIO(content))
        return buf.getvalue()

    control_tar = tar_gz({"./control": control})
    data_tar = tar_gz({f"./usr/share/doc/{name}/README": b"hello\n"})
    return b"!<arch>\n" + _ar_member("debian-binary", b"2.0\n") + _ar_member("control.tar.gz", control_tar) + _ar_member("data.tar.gz", data_tar)


def make_rpm(tmp: Path, name="hello-z9r", version="1.0.0", release="1", arch="noarch") -> Path:
    top = tmp / "rpmbuild"
    for d in ("BUILD", "RPMS", "SOURCES", "SPECS", "SRPMS", "BUILDROOT"):
        (top / d).mkdir(parents=True, exist_ok=True)
    spec = top / "SPECS" / f"{name}.spec"
    spec.write_text(f"""Name: {name}
Version: {version}
Release: {release}
Summary: Test package for Zero9Repo
License: MIT
BuildArch: {arch}
Packager: Zero9 Test <test@zero9repo.io>

%description
Test RPM for Zero9Repo.

%install
mkdir -p %{{buildroot}}/usr/share/{name}
echo hello > %{{buildroot}}/usr/share/{name}/README

%files
/usr/share/{name}/README
""")
    subprocess.run(
        ["rpmbuild", "--define", f"_topdir {top}", "--define", "_build_id_links none", "-bb", str(spec)],
        check=True, capture_output=True,
    )
    return next((top / "RPMS").rglob("*.rpm"))


async def _admin_headers(client: httpx.AsyncClient) -> dict:
    resp = await client.post("/api/auth/login", json={"username": settings.ADMIN_USERNAME, "password": settings.ADMIN_PASSWORD})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _basic(user: str, password: str) -> dict:
    return {"Authorization": "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()}


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=BASE_URL, timeout=120)


# ---------------------------------------------------------------- units ----

def test_validators_reject_traversal_and_injection():
    for bad in ["../etc", "a/b", "UPPER", "-lead", "a;rm -rf /", "a b", "", "x" * 80, "a..b"]:
        with pytest.raises(v.ValidationError):
            v.validate_slug(bad)
    assert v.validate_slug("my-repo-1") == "my-repo-1"

    for bad in ["../x", "noble;ls", "$(id)", "No Ble"]:
        with pytest.raises(v.ValidationError):
            v.validate_codename(bad)
    for bad in ["../main", "/main", "main/", "a//b", "main`id`"]:
        with pytest.raises(v.ValidationError):
            v.validate_component(bad)
    for bad in ["../../evil.deb", "evil.sh", "/abs/x.deb", "x.deb; rm -rf /", ".hidden.deb", "a\\b.deb", "a\nb.deb", ""]:
        with pytest.raises(v.ValidationError):
            v.validate_upload_filename(bad)
    for ok in ["hello_1.0-1_amd64.deb", "ExpanDrive v2026.12.11.deb", "Tool (x64) ñ.RPM", "a;b.deb"]:
        assert v.validate_upload_filename(ok) == ok

    root = Path(tempfile.mkdtemp())
    try:
        for bad in ["../x", "a/../../x", ".locks/1.lock", "dists/../../..", "a\x00b"]:
            with pytest.raises(v.ValidationError):
                v.safe_join(root, bad)
        # absolute paths are re-rooted inside the repository, never used as-is
        assert v.safe_join(root, "/etc/passwd") == root.resolve() / "etc/passwd"
        assert v.safe_join(root, "pool/main/h/hello/x.deb") == root.resolve() / "pool/main/h/hello/x.deb"
        # symlink escaping the root is refused
        os.symlink("/etc", root / "evil")
        with pytest.raises(v.ValidationError):
            v.safe_join(root, "evil/passwd")
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_version_comparison():
    assert compare_deb_versions("1.0-1", "1.0-2") < 0
    assert compare_deb_versions("1.0~rc1-1", "1.0-1") < 0
    assert compare_deb_versions("1:0.9", "2.0") > 0
    assert compare_deb_versions("1.10", "1.9") > 0
    assert compare_deb_versions("1.0", "1.0") == 0
    assert rpmvercmp("1.10", "1.9") > 0
    assert rpmvercmp("1.0~rc1", "1.0") < 0
    assert rpmvercmp("1.0^git1", "1.0") > 0
    assert rpmvercmp("1.0a", "1.0") > 0
    assert rpmvercmp("2.0", "2.0") == 0


def test_parse_deb_and_reject_invalid(tmp_path):
    deb = tmp_path / "x.deb"
    deb.write_bytes(make_deb(version="1:2.3-4"))
    parsed = parse_deb(deb)
    assert (parsed.name, parsed.version, parsed.arch) == ("hello-z9r", "1:2.3-4", "amd64")
    assert parsed.maintainer.startswith("Zero9 Test")
    assert parsed.summary == "Test package for Zero9Repo"
    assert parsed.canonical_filename == "hello-z9r_2.3-4_amd64.deb"
    assert len(parsed.sha256) == 64
    assert "Description: Test package for Zero9Repo\n Long description line." in parsed.control_text

    junk = tmp_path / "junk.deb"
    junk.write_bytes(b"this is not a package")
    with pytest.raises(PackageParseError):
        parse_deb(junk)

    evil = tmp_path / "evil.deb"
    evil.write_bytes(make_deb(name="../../etc/passwd"))
    with pytest.raises(PackageParseError):
        parse_deb(evil)

    if shutil.which("dpkg-deb"):
        # our fabricated package is accepted by the real tool too
        out = subprocess.run(["dpkg-deb", "--field", str(deb), "Package"], capture_output=True, text=True)
        assert out.stdout.strip() == "hello-z9r"


@pytest.mark.skipif(not HAS_YUM_TOOLS, reason="rpmbuild/createrepo_c not installed")
def test_parse_rpm(tmp_path):
    rpm = make_rpm(tmp_path, version="2.1.0", release="3.el9")
    parsed = parse_rpm(rpm)
    assert (parsed.name, parsed.version, parsed.release, parsed.arch) == ("hello-z9r", "2.1.0", "3.el9", "noarch")
    assert parsed.summary == "Test package for Zero9Repo"
    assert parsed.canonical_filename == "hello-z9r-2.1.0-3.el9.noarch.rpm"

    bad = tmp_path / "bad.rpm"
    bad.write_bytes(b"\x00" * 200)
    with pytest.raises(PackageParseError):
        parse_rpm(bad)


def _fake_repo(**kw) -> LinuxRepository:
    defaults = dict(id=1, name="Test", slug="test", description="desc", repo_type=LinuxRepoType.APT,
                    visibility=RepoVisibility.PUBLIC, distribution="noble", components=["main"],
                    architectures=["amd64", "arm64", "all"], el_version=None, gpg_key_id=None)
    defaults.update(kw)
    return LinuxRepository(**defaults)


def test_apt_metadata_render():
    repo = _fake_repo()
    pkgs = [
        LinuxPackage(name="hello", version="1.0-1", arch="amd64", component="main", rel_path="pool/main/h/hello/hello_1.0-1_amd64.deb",
                     size_bytes=10, md5="m", sha1="s1", sha256="s256", control="Package: hello\nVersion: 1.0-1\nArchitecture: amd64"),
        LinuxPackage(name="docs", version="2.0", arch="all", component="main", rel_path="pool/main/d/docs/docs_2.0_all.deb",
                     size_bytes=20, md5="m", sha1="s1", sha256="s256", control="Package: docs\nVersion: 2.0\nArchitecture: all"),
    ]
    files = AptIndexer().render(repo, pkgs)
    amd = files["main/binary-amd64/Packages"].decode()
    arm = files["main/binary-arm64/Packages"].decode()
    assert "Package: hello" in amd and "Filename: pool/main/h/hello/hello_1.0-1_amd64.deb" in amd
    assert "Package: docs" in amd and "Package: docs" in arm and "Package: hello" not in arm
    assert gzip.decompress(files["main/binary-amd64/Packages.gz"]).decode() == amd
    release = files["Release"].decode()
    assert "Codename: noble" in release and "Components: main" in release
    assert "SHA256:" in release and "main/binary-amd64/Packages.xz" in release


def test_yum_command_is_argument_list():
    cmd = YumIndexer().command(Path("/data/linux/yum/x"))
    assert isinstance(cmd, list) and cmd[0] == settings.CREATEREPO_BINARY and cmd[-1] == "/data/linux/yum/x"


def test_snippets_for_private_signed_repos():
    apt = _fake_repo(visibility=RepoVisibility.PRIVATE, gpg_key_id=1)
    text = "\n".join(s["content"] for s in build_snippets("https://repo.example.com", apt))
    assert "Signed-By: /etc/apt/keyrings/test.gpg" in text
    assert "/etc/apt/auth.conf.d/test.conf" in text and "machine repo.example.com/repo/apt/test" in text
    assert "deb [arch=amd64,arm64 signed-by=/etc/apt/keyrings/test.gpg] https://repo.example.com/repo/apt/test noble main" in text

    yum = _fake_repo(repo_type=LinuxRepoType.YUM, slug="rocky", distribution=None, components=[],
                     architectures=["x86_64", "noarch"], el_version="9", visibility=RepoVisibility.PRIVATE, gpg_key_id=1)
    text = "\n".join(s["content"] for s in build_snippets("https://repo.example.com", yum))
    assert "baseurl=https://repo.example.com/repo/yum/rocky" in text
    assert "repo_gpgcheck=1" in text and "gpgkey=https://repo.example.com/repo/yum/rocky/gpg.key" in text
    assert "username=<username>" in text and "sudo dnf makecache" in text


# ---------------------------------------------------------- integration ----

@pytest.mark.asyncio
async def test_create_repo_validation():
    await init_db_and_seed()
    async with _client() as client:
        headers = await _admin_headers(client)
        bad = await client.post("/api/linux/repos", headers=headers, json={"name": "x", "slug": "../evil", "repo_type": "apt"})
        assert bad.status_code == 422
        bad = await client.post("/api/linux/repos", headers=headers, json={
            "name": "x", "slug": f"ok-{uuid.uuid4().hex[:6]}", "repo_type": "apt", "distribution": "noble;rm -rf /"})
        assert bad.status_code == 422
        bad = await client.post("/api/linux/repos", headers=headers, json={
            "name": "x", "slug": f"ok-{uuid.uuid4().hex[:6]}", "repo_type": "apt", "components": ["../main"]})
        assert bad.status_code == 422
        # anonymous users cannot create
        anon = await client.post("/api/linux/repos", json={"name": "x", "slug": "anon", "repo_type": "apt"})
        assert anon.status_code == 401


@pytest.mark.asyncio
@pytest.mark.skipif(not HAS_GPG, reason="gpg not installed")
async def test_apt_repository_end_to_end(tmp_path):
    await init_db_and_seed()
    slug = f"apt-{uuid.uuid4().hex[:8]}"
    async with _client() as client:
        headers = await _admin_headers(client)

        key = await client.post("/api/linux/gpg-keys", headers=headers, json={"name": f"key-{slug}", "algorithm": "ed25519"})
        assert key.status_code == 201, key.text
        key_json = key.json()
        assert "private" not in " ".join(key_json.keys())
        assert "BEGIN PGP PUBLIC KEY BLOCK" in key_json["public_key"]

        created = await client.post("/api/linux/repos", headers=headers, json={
            "name": "Test APT", "slug": slug, "repo_type": "apt", "distribution": "noble",
            "components": ["main", "contrib"], "architectures": ["amd64", "arm64", "all"],
            "visibility": "public", "gpg_key_id": key_json["id"], "retention_max_versions": 2,
        })
        assert created.status_code == 201, created.text
        repo = created.json()

        # Upload .deb (wait for metadata)
        deb = make_deb(version="1.0.0-1")
        up = await client.post(f"/api/linux/repos/{slug}/packages?wait=true", headers=headers,
                               files={"file": ("hello-z9r_1.0.0-1_amd64.deb", deb)}, data={"component": "main"})
        assert up.status_code == 201, up.text
        assert up.json()["index_status"] == "ready"
        assert up.json()["package"]["rel_path"] == "pool/main/h/hello-z9r/hello-z9r_1.0.0-1_amd64.deb"

        # Duplicate is rejected, overwrite allowed
        dup = await client.post(f"/api/linux/repos/{slug}/packages", headers=headers, files={"file": ("Hello Z9R v1.0.0.deb", deb)})
        assert dup.status_code == 409
        ow = await client.post(f"/api/linux/repos/{slug}/packages?wait=true", headers=headers,
                               files={"file": ("a.deb", deb)}, data={"overwrite": "true"})
        assert ow.status_code == 201

        # Wrong extension / wrong arch / unknown component / garbage
        assert (await client.post(f"/api/linux/repos/{slug}/packages", headers=headers, files={"file": ("x.rpm", deb)})).status_code == 400
        assert (await client.post(f"/api/linux/repos/{slug}/packages", headers=headers, files={"file": ("x.deb", make_deb(arch="s390x"))})).status_code == 400
        assert (await client.post(f"/api/linux/repos/{slug}/packages", headers=headers, files={"file": ("x.deb", deb)}, data={"component": "non-free"})).status_code == 400
        assert (await client.post(f"/api/linux/repos/{slug}/packages", headers=headers, files={"file": ("x.deb", b"garbage")})).status_code == 400
        assert (await client.post(f"/api/linux/repos/{slug}/packages", headers=headers, files={"file": ("../../x.deb", deb)})).status_code in (400, 422)

        # Signed metadata is served and verifies with the public key
        base = f"/repo/apt/{slug}"
        inrelease = await client.get(f"{base}/dists/noble/InRelease")
        assert inrelease.status_code == 200
        assert "BEGIN PGP SIGNED MESSAGE" in inrelease.text and "Codename: noble" in inrelease.text
        release = await client.get(f"{base}/dists/noble/Release")
        release_gpg = await client.get(f"{base}/dists/noble/Release.gpg")
        pubkey = await client.get(f"{base}/gpg.key")
        assert pubkey.status_code == 200 and "BEGIN PGP PUBLIC KEY BLOCK" in pubkey.text
        (tmp_path / "Release").write_bytes(release.content)
        (tmp_path / "Release.gpg").write_bytes(release_gpg.content)
        (tmp_path / "InRelease").write_bytes(inrelease.content)
        from app.services.linux.gpg import verify
        assert await verify(pubkey.text, tmp_path / "Release", tmp_path / "Release.gpg")
        assert await verify(pubkey.text, tmp_path / "InRelease")

        packages = await client.get(f"{base}/dists/noble/main/binary-amd64/Packages")
        assert "Package: hello-z9r" in packages.text and "Filename: pool/main/h/hello-z9r/" in packages.text
        assert (await client.get(f"{base}/dists/noble/main/binary-amd64/Packages.gz")).status_code == 200
        assert (await client.get(f"{base}/dists/noble/contrib/binary-arm64/Packages")).status_code == 200

        pool = await client.get(f"{base}/pool/main/h/hello-z9r/hello-z9r_1.0.0-1_amd64.deb")
        assert pool.status_code == 200 and pool.content == deb
        head = await client.head(f"{base}/pool/main/h/hello-z9r/hello-z9r_1.0.0-1_amd64.deb")
        assert head.status_code == 200

        # Path traversal on the serving endpoint
        for bad in ["/%2e%2e/%2e%2e/%2e%2e/%2e%2e/etc/passwd", "/.locks", "/dists/..%2f..%2f..%2f..%2fetc%2fpasswd", "/pool/%2e%2e%2f%2e%2e%2f.locks"]:
            r = await client.get(f"{base}{bad}")
            assert r.status_code in (400, 404), (bad, r.status_code)
            assert "root:" not in r.text

        # Retention: keep 2 newest versions
        for ver in ("1.1.0-1", "1.2.0-1"):
            r = await client.post(f"/api/linux/repos/{slug}/packages?wait=true", headers=headers,
                                  files={"file": (f"hello-z9r_{ver}_amd64.deb", make_deb(version=ver))})
            assert r.status_code == 201, r.text
        assert r.json()["removed_by_retention"][0]["version"] == "1.0.0-1"
        pkgs = (await client.get(f"/api/linux/repos/{slug}/packages", headers=headers)).json()
        assert sorted(p["version"] for p in pkgs) == ["1.1.0-1", "1.2.0-1"]
        assert (await client.get(f"{base}/pool/main/h/hello-z9r/hello-z9r_1.0.0-1_amd64.deb")).status_code == 404

        # Private repository requires Basic Auth (password or API token)
        upd = await client.put(f"/api/linux/repos/{slug}", headers=headers, json={"visibility": "private"})
        assert upd.status_code == 200 and upd.json()["visibility"] == "private"
        assert (await client.get(f"{base}/dists/noble/InRelease")).status_code == 401
        assert (await client.get(f"{base}/gpg.key")).status_code == 200
        ok = await client.get(f"{base}/dists/noble/InRelease", headers=_basic(settings.ADMIN_USERNAME, settings.ADMIN_PASSWORD))
        assert ok.status_code == 200
        tok = await client.post("/api/auth/tokens", headers=headers, json={"name": f"apt-{slug}"})
        raw = tok.json().get("raw_token") or tok.json().get("token")
        assert (await client.get(f"{base}/dists/noble/InRelease", headers=_basic(settings.ADMIN_USERNAME, raw))).status_code == 200

        snippets = (await client.get(f"/api/linux/repos/{slug}/snippets", headers=headers)).json()
        assert any("auth.conf.d" in s["content"] for s in snippets)

        # Delete a package -> metadata rebuilt
        pkg_id = next(p["id"] for p in pkgs if p["version"] == "1.2.0-1")
        d = await client.delete(f"/api/linux/repos/{slug}/packages/{pkg_id}?wait=true", headers=headers)
        assert d.status_code == 200
        packages = await client.get(f"{base}/dists/noble/main/binary-amd64/Packages", headers=headers)
        assert "Version: 1.2.0-1" not in packages.text and "Version: 1.1.0-1" in packages.text

        # Disabled repo -> 503 for clients
        await client.put(f"/api/linux/repos/{slug}", headers=headers, json={"enabled": False})
        assert (await client.get(f"{base}/dists/noble/InRelease", headers=headers)).status_code == 503

        # Key in use cannot be deleted; repo delete removes files
        assert (await client.delete(f"/api/linux/gpg-keys/{key_json['id']}", headers=headers)).status_code == 400
        assert (await client.delete(f"/api/linux/repos/{slug}", headers=headers)).status_code == 200
        assert not (settings.LINUX_REPO_DIR / "apt" / slug).exists()
        assert (await client.delete(f"/api/linux/gpg-keys/{key_json['id']}", headers=headers)).status_code == 200


@pytest.mark.asyncio
@pytest.mark.skipif(not (HAS_GPG and HAS_YUM_TOOLS), reason="gpg/rpmbuild/createrepo_c not installed")
async def test_yum_repository_end_to_end(tmp_path):
    await init_db_and_seed()
    slug = f"yum-{uuid.uuid4().hex[:8]}"
    rpm_path = make_rpm(tmp_path, version="3.0.0", release="1.el9")
    async with _client() as client:
        headers = await _admin_headers(client)
        key = (await client.post("/api/linux/gpg-keys", headers=headers, json={"name": f"key-{slug}", "algorithm": "ed25519"})).json()
        created = await client.post("/api/linux/repos", headers=headers, json={
            "name": "Test YUM", "slug": slug, "repo_type": "yum", "el_version": "9",
            "architectures": ["x86_64", "noarch"], "gpg_key_id": key["id"],
        })
        assert created.status_code == 201, created.text

        up = await client.post(f"/api/linux/repos/{slug}/packages?wait=true", headers=headers,
                               files={"file": (rpm_path.name, rpm_path.read_bytes())})
        assert up.status_code == 201, up.text
        body = up.json()
        assert body["index_status"] == "ready", (await client.get(f"/api/linux/repos/{slug}", headers=headers)).json()["index_log"]
        assert body["package"]["rel_path"] == "Packages/h/hello-z9r-3.0.0-1.el9.noarch.rpm"

        base = f"/repo/yum/{slug}"
        repomd = await client.get(f"{base}/repodata/repomd.xml")
        assert repomd.status_code == 200 and "primary" in repomd.text and "filelists" in repomd.text and "other" in repomd.text
        asc = await client.get(f"{base}/repodata/repomd.xml.asc")
        assert asc.status_code == 200 and "BEGIN PGP SIGNATURE" in asc.text
        (tmp_path / "repomd.xml").write_bytes(repomd.content)
        (tmp_path / "repomd.xml.asc").write_bytes(asc.content)
        from app.services.linux.gpg import verify
        assert await verify(key["public_key"], tmp_path / "repomd.xml", tmp_path / "repomd.xml.asc")

        rpm = await client.get(f"{base}/Packages/h/hello-z9r-3.0.0-1.el9.noarch.rpm")
        assert rpm.status_code == 200 and rpm.content == rpm_path.read_bytes()

        # .deb is refused in a YUM repository
        assert (await client.post(f"/api/linux/repos/{slug}/packages", headers=headers, files={"file": ("a.deb", make_deb())})).status_code == 400

        assert (await client.delete(f"/api/linux/repos/{slug}", headers=headers)).status_code == 200
        assert (await client.delete(f"/api/linux/gpg-keys/{key['id']}", headers=headers)).status_code == 200


@pytest.mark.asyncio
async def test_distribution_list_includes_latest_ubuntu(monkeypatch):
    from app.services.linux import distros

    monkeypatch.setattr(settings, "DISTRO_INFO_REMOTE_URL", "")
    monkeypatch.setattr(settings, "EL_INFO_REMOTE_URL", "")
    data = await distros.list_distributions(force_refresh=True)
    ubuntu = {e["codename"]: e for e in data["ubuntu"]}
    assert ubuntu["resolute"]["version"].startswith("26.04") and ubuntu["resolute"]["lts"]
    assert "noble" in ubuntu and "trixie" in {e["codename"] for e in data["debian"]}

    parsed = distros.parse_csv("ubuntu", "version,codename,series,created,release,eol\n27.04,Tenacious T-Rex,tenacious,2026-10-16,2027-04-22,2028-01-20\n")
    assert parsed[0]["codename"] == "tenacious" and parsed[0]["name"] == "Tenacious T-Rex"

    async with _client() as client:
        headers = await _admin_headers(client)
        resp = await client.get("/api/linux/distributions", headers=headers)
        assert resp.status_code == 200
        body = resp.json()
        assert "resolute" in [c["codename"] for c in body["codenames"]]
        # EOL releases are listed (flagged) by default
        assert any(c["codename"] == "focal" and c["status"] == "eol" for c in body["codenames"])
        el = {e["major"]: e for e in body["el_versions"]}
        assert el["10"]["status"] == "supported" and el["7"]["status"] == "eol" and "Rocky" in el["9"]["products"]

    rows = distros.parse_eol_json("rocky-linux", [
        {"cycle": "11", "releaseDate": "2030-06-01", "eol": "2040-05-31"},
        {"cycle": "8", "releaseDate": "2021-06-21", "eol": "2029-05-31"},
        {"cycle": "weird", "eol": True},
    ])
    assert [(r["product"], r["major"]) for r in rows] == [("Rocky", "11"), ("Rocky", "8")]
