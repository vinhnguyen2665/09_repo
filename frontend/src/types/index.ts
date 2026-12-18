export type UserRole = 'admin' | 'developer' | 'reader';

export interface User {
  id: number;
  username: string;
  email: string;
  role: UserRole;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  user: User;
}

export interface ApiToken {
  id: number;
  name: string;
  token_prefix: string;
  created_at: string;
  expires_at?: string | null;
  raw_token?: string;
}

export type RepoFormat = 'maven' | 'npm' | 'docker' | 'pypi';
export type RepoType = 'hosted' | 'proxy' | 'group';

export interface Repository {
  id: number;
  name: string;
  format: RepoFormat;
  type: RepoType;
  description?: string;
  is_online: boolean;
  upstream_url?: string | null;
  cache_ttl_hours?: number;
  member_repo_names?: string[];
  extra_config?: Record<string, any>;
  endpoint_url?: string;
  total_artifacts?: number;
  total_size_bytes?: number;
  created_at: string;
  updated_at: string;
}

export interface Artifact {
  id: number;
  repo_name: string;
  path: string;
  filename: string;
  size_bytes: number;
  content_type: string;
  sha1?: string | null;
  md5?: string | null;
  sha256?: string | null;
  is_cached_proxy: boolean;
  downloads_count: number;
  created_at: string;
  updated_at: string;
  last_downloaded_at?: string | null;
}

export interface FileTreeNode {
  name: string;
  path: string;
  is_dir: boolean;
  size_bytes?: number;
  updated_at?: string;
  sha1?: string;
  md5?: string;
  sha256?: string;
  is_cached_proxy?: boolean;
  children?: FileTreeNode[] | null;
}

export interface FilePreview {
  filename: string;
  path: string;
  content_type: string;
  size_bytes: number;
  content: string;
  is_text: boolean;
}

export interface StorageStats {
  total_size_bytes: number;
  private_hosted_bytes: number;
  proxy_cached_bytes: number;
  total_artifacts: number;
  total_downloads: number;
  total_repositories: number;
  storage_free_bytes: number;
  storage_total_bytes: number;
}

export interface RepoStats {
  name: string;
  format: string;
  type: string;
  artifacts_count: number;
  total_size_bytes: number;
  downloads_count: number;
}

export interface RecentActivityItem {
  action: 'upload' | 'download' | 'cache_miss_fetched' | 'delete';
  repo_name: string;
  artifact_path: string;
  size_bytes: number;
  timestamp: string;
}

export interface SystemOverviewStats {
  storage: StorageStats;
  repositories: RepoStats[];
  recent_activity: RecentActivityItem[];
}

// ================= LINUX PACKAGE REPOSITORIES =================

export type LinuxRepoType = 'apt' | 'yum';
export type RepoVisibility = 'public' | 'private';
export type IndexStatus = 'idle' | 'indexing' | 'ready' | 'error';

export interface LinuxRepo {
  id: number;
  name: string;
  slug: string;
  description: string;
  repo_type: LinuxRepoType;
  visibility: RepoVisibility;
  enabled: boolean;
  distribution?: string | null;
  components: string[];
  architectures: string[];
  el_version?: string | null;
  retention_max_versions?: number | null;
  gpg_key_id?: number | null;
  gpg_key_name?: string | null;
  gpg_fingerprint?: string | null;
  index_status: IndexStatus;
  index_log?: string | null;
  last_indexed_at?: string | null;
  created_at: string;
  updated_at: string;
  repo_url?: string;
  package_count: number;
  total_size_bytes: number;
}

export interface LinuxPackage {
  id: number;
  repo_id: number;
  name: string;
  epoch?: string | null;
  version: string;
  release?: string | null;
  full_version: string;
  arch: string;
  component?: string | null;
  filename: string;
  rel_path: string;
  size_bytes: number;
  sha256: string;
  maintainer?: string | null;
  summary?: string | null;
  description?: string | null;
  uploaded_by?: string | null;
  created_at: string;
  download_url?: string;
}

export interface PackageUploadResult {
  package: LinuxPackage;
  removed_by_retention: LinuxPackage[];
  index_status: IndexStatus;
}

export interface GpgKey {
  id: number;
  name: string;
  fingerprint: string;
  uid: string;
  algorithm: string;
  public_key: string;
  created_at: string;
  expires_at?: string | null;
  used_by: string[];
}

export interface ClientSnippet {
  id: string;
  title: string;
  language: string;
  content: string;
  description?: string;
}

export interface DistroRelease {
  distro: 'ubuntu' | 'debian';
  version: string;
  codename: string;
  name: string;
  release?: string | null;
  eol?: string | null;
  status: 'supported' | 'upcoming' | 'eol';
  lts: boolean;
  label: string;
}

export interface ElVersion {
  major: string;
  release?: string | null;
  eol?: string | null;
  products: string[];
  status: 'supported' | 'upcoming' | 'eol';
  label: string;
}
