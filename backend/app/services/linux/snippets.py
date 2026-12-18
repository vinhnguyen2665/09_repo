"""
Copy-paste client configuration for APT (DEB822 + legacy one-line) and
DNF/YUM, including private repositories (Basic Auth with an API token).
"""
from typing import Dict, List
from urllib.parse import urlsplit

from app.models.linux_repo import LinuxRepository, LinuxRepoType, RepoVisibility

USER_PLACEHOLDER = "<username>"
TOKEN_PLACEHOLDER = "<api-token>"


def repo_url(base_url: str, repo: LinuxRepository) -> str:
    return f"{base_url.rstrip('/')}/repo/{repo.repo_type.value}/{repo.slug}"


def _snippet(id_: str, title: str, content: str, language: str = "bash", description: str = "") -> Dict[str, str]:
    return {"id": id_, "title": title, "language": language, "content": content.strip() + "\n", "description": description}


def apt_snippets(base_url: str, repo: LinuxRepository) -> List[Dict[str, str]]:
    url = repo_url(base_url, repo)
    slug = repo.slug
    keyring = f"/etc/apt/keyrings/{slug}.gpg"
    signed = repo.gpg_key_id is not None
    private = repo.visibility == RepoVisibility.PRIVATE
    components = " ".join(repo.components or ["main"])
    arches = [a for a in (repo.architectures or []) if a != "all"]
    # apt only sends auth.conf credentials over plain HTTP when the machine entry carries "http://"
    host_path = url.split("://", 1)[1] if url.startswith("https://") else url

    out: List[Dict[str, str]] = []

    if private:
        out.append(_snippet(
            "apt-auth",
            "1. Credentials (/etc/apt/auth.conf.d)",
            f"""sudo install -d -m 0755 /etc/apt/auth.conf.d
sudo tee /etc/apt/auth.conf.d/{slug}.conf > /dev/null <<'EOF'
machine {host_path}
login {USER_PLACEHOLDER}
password {TOKEN_PLACEHOLDER}
EOF
sudo chmod 600 /etc/apt/auth.conf.d/{slug}.conf""",
            description="Private repository: APT reads Basic Auth credentials from auth.conf.d. Use a Zero9Repo API token as password.",
        ))

    if signed:
        out.append(_snippet(
            "apt-key",
            f"{len(out) + 1}. Import the signing key",
            f"""sudo install -d -m 0755 /etc/apt/keyrings
curl -fsSL {url}/gpg.key | sudo gpg --dearmor --yes -o {keyring}
sudo chmod 644 {keyring}""",
        ))

    deb822_lines = [
        "Types: deb",
        f"URIs: {url}",
        f"Suites: {repo.distribution}",
        f"Components: {components}",
    ]
    if arches:
        deb822_lines.append(f"Architectures: {' '.join(arches)}")
    deb822_lines.append(f"Signed-By: {keyring}" if signed else "Trusted: yes")
    deb822 = "\n".join(deb822_lines)
    out.append(_snippet(
        "apt-deb822",
        f"{len(out) + 1}. Add the source (DEB822, Ubuntu 24.04+ / Debian 12+)",
        f"""sudo tee /etc/apt/sources.list.d/{slug}.sources > /dev/null <<'EOF'
{deb822}
EOF
sudo apt update""",
    ))

    opts = []
    if arches:
        opts.append(f"arch={','.join(arches)}")
    opts.append(f"signed-by={keyring}" if signed else "trusted=yes")
    one_line = f"deb [{' '.join(opts)}] {url} {repo.distribution} {components}"
    out.append(_snippet(
        "apt-list",
        "Alternative: legacy one-line format (.list)",
        f"""echo "{one_line}" | sudo tee /etc/apt/sources.list.d/{slug}.list
sudo apt update""",
        description="Use either the .sources file or the .list file, not both.",
    ))

    curl_auth = f"-u {USER_PLACEHOLDER}:{TOKEN_PLACEHOLDER} "
    out.append(_snippet(
        "apt-upload",
        "Publish a .deb (CI / curl)",
        f"""curl -fsS {curl_auth}\\
  -F "file=@./my-package_1.0.0_amd64.deb" \\
  -F "component={(repo.components or ['main'])[0]}" \\
  "{base_url.rstrip('/')}/api/linux/repos/{slug}/packages?wait=true\"""",
        description="Requires a developer or admin account. Add -F overwrite=true to replace an existing version.",
    ))
    return out


def yum_snippets(base_url: str, repo: LinuxRepository) -> List[Dict[str, str]]:
    url = repo_url(base_url, repo)
    slug = repo.slug
    signed = repo.gpg_key_id is not None
    private = repo.visibility == RepoVisibility.PRIVATE

    lines = [
        f"[{slug}]",
        f"name={repo.name}",
        f"baseurl={url}",
        "enabled=1",
        "gpgcheck=0",
        f"repo_gpgcheck={1 if signed else 0}",
    ]
    if signed:
        lines.append(f"gpgkey={url}/gpg.key")
    if private:
        lines += [f"username={USER_PLACEHOLDER}", f"password={TOKEN_PLACEHOLDER}"]
    lines.append("metadata_expire=300")
    repo_file = "\n".join(lines)

    out = [
        _snippet(
            "yum-repo",
            f"1. Add /etc/yum.repos.d/{slug}.repo (RHEL / Rocky / AlmaLinux {repo.el_version or ''})".replace("  ", " "),
            f"""sudo tee /etc/yum.repos.d/{slug}.repo > /dev/null <<'EOF'
{repo_file}
EOF
{"sudo chmod 600 /etc/yum.repos.d/" + slug + ".repo" if private else ""}
sudo dnf makecache --repo {slug}""",
            description=(
                "repo_gpgcheck verifies the signed repomd.xml. Set gpgcheck=1 (and add the packager's key to gpgkey) "
                "if the RPMs themselves are signed."
                + (" Private repository: use a Zero9Repo API token as password." if private else "")
            ),
        ),
    ]
    if signed:
        out.append(_snippet(
            "yum-key",
            "Optional: import the key into the RPM database",
            f"sudo rpm --import {url}/gpg.key",
        ))
    out.append(_snippet(
        "yum-upload",
        "Publish an .rpm (CI / curl)",
        f"""curl -fsS -u {USER_PLACEHOLDER}:{TOKEN_PLACEHOLDER} \\
  -F "file=@./my-package-1.0.0-1.el{repo.el_version or '9'}.x86_64.rpm" \\
  "{base_url.rstrip('/')}/api/linux/repos/{slug}/packages?wait=true\"""",
        description="Requires a developer or admin account. Add -F overwrite=true to replace an existing version.",
    ))
    return out


def build_snippets(base_url: str, repo: LinuxRepository) -> List[Dict[str, str]]:
    if repo.repo_type == LinuxRepoType.APT:
        return apt_snippets(base_url, repo)
    return yum_snippets(base_url, repo)
