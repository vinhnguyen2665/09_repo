import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import apiClient from './client';
import {
  User,
  ApiToken,
  Repository,
  Artifact,
  FileTreeNode,
  FilePreview,
  SystemOverviewStats,
  LinuxRepo,
  LinuxPackage,
  PackageUploadResult,
  GpgKey,
  ClientSnippet,
  DistroRelease,
  ElVersion,
} from '../types';

// ================= AUTH & USER =================

export const useCurrentUser = () => {
  return useQuery({
    queryKey: ['auth', 'me'],
    queryFn: async () => {
      const { data } = await apiClient.get<User>('/auth/me');
      return data;
    },
    retry: false,
  });
};

export const useUserTokens = () => {
  return useQuery({
    queryKey: ['auth', 'tokens'],
    queryFn: async () => {
      const { data } = await apiClient.get<ApiToken[]>('/auth/tokens');
      return data;
    },
  });
};

export const useCreateApiToken = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: { name: string }) => {
      const { data } = await apiClient.post<ApiToken>('/auth/tokens', payload);
      return data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['auth', 'tokens'] });
    },
  });
};

export const useRevokeApiToken = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (tokenId: number) => {
      const { data } = await apiClient.delete(`/auth/tokens/${tokenId}`);
      return data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['auth', 'tokens'] });
    },
  });
};

// ================= STATS & DASHBOARD =================

export const useOverviewStats = () => {
  return useQuery({
    queryKey: ['stats', 'overview'],
    queryFn: async () => {
      const { data } = await apiClient.get<SystemOverviewStats>('/stats/overview');
      return data;
    },
    refetchInterval: 10000,
  });
};

// ================= REPOSITORIES =================

export const useRepositories = () => {
  return useQuery({
    queryKey: ['repositories'],
    queryFn: async () => {
      const { data } = await apiClient.get<Repository[]>('/repositories');
      return data;
    },
  });
};

export const useCreateRepository = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: Partial<Repository>) => {
      const { data } = await apiClient.post<Repository>('/repositories', payload);
      return data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['repositories'] });
      queryClient.invalidateQueries({ queryKey: ['stats', 'overview'] });
    },
  });
};

export const useUpdateRepository = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ name, data }: { name: string; data: Partial<Repository> }) => {
      const res = await apiClient.put<Repository>(`/repositories/${name}`, data);
      return res.data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['repositories'] });
    },
  });
};

export const useDeleteRepository = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (name: string) => {
      const { data } = await apiClient.delete(`/repositories/${name}`);
      return data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['repositories'] });
      queryClient.invalidateQueries({ queryKey: ['stats', 'overview'] });
    },
  });
};

// ================= STORAGE EXPLORER =================

export const useFileTree = (repoName: string) => {
  return useQuery({
    queryKey: ['storage', 'tree', repoName],
    queryFn: async () => {
      if (!repoName) return [];
      const { data } = await apiClient.get<FileTreeNode[]>(`/storage/tree?repo_name=${encodeURIComponent(repoName)}`);
      return data;
    },
    enabled: !!repoName,
  });
};

export const useInspectArtifact = (repoName: string, path: string) => {
  return useQuery({
    queryKey: ['storage', 'inspect', repoName, path],
    queryFn: async () => {
      if (!repoName || !path) return null;
      const { data } = await apiClient.get<Artifact>(`/storage/inspect?repo_name=${encodeURIComponent(repoName)}&path=${encodeURIComponent(path)}`);
      return data;
    },
    enabled: !!repoName && !!path,
  });
};

export const usePreviewFile = (repoName: string, path: string) => {
  return useQuery({
    queryKey: ['storage', 'preview', repoName, path],
    queryFn: async () => {
      if (!repoName || !path) return null;
      const { data } = await apiClient.get<FilePreview>(`/storage/preview?repo_name=${encodeURIComponent(repoName)}&path=${encodeURIComponent(path)}`);
      return data;
    },
    enabled: !!repoName && !!path,
  });
};

export const useDeleteArtifact = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ repoName, path }: { repoName: string; path: string }) => {
      const { data } = await apiClient.delete(`/storage/artifact?repo_name=${encodeURIComponent(repoName)}&path=${encodeURIComponent(path)}`);
      return data;
    },
    onSuccess: (_, variables) => {
      queryClient.invalidateQueries({ queryKey: ['storage', 'tree', variables.repoName] });
      queryClient.invalidateQueries({ queryKey: ['stats', 'overview'] });
      queryClient.invalidateQueries({ queryKey: ['repositories'] });
    },
  });
};

// ================= USERS MANAGEMENT =================

export const useUsers = () => {
  return useQuery({
    queryKey: ['users'],
    queryFn: async () => {
      const { data } = await apiClient.get<User[]>('/users');
      return data;
    },
  });
};

export const useCreateUser = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: { username: string; email: string; password: string; role: string }) => {
      const { data } = await apiClient.post<User>('/users', payload);
      return data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['users'] });
    },
  });
};

export const useDeleteUser = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (userId: number) => {
      const { data } = await apiClient.delete(`/users/${userId}`);
      return data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['users'] });
    },
  });
};

// ================= LINUX PACKAGE REPOSITORIES (APT / YUM) =================

export const useLinuxRepos = () => {
  return useQuery({
    queryKey: ['linux', 'repos'],
    queryFn: async () => {
      const { data } = await apiClient.get<LinuxRepo[]>('/linux/repos');
      return data;
    },
    // keep polling while any repository is (re)building its metadata
    refetchInterval: (query) =>
      (query.state.data as LinuxRepo[] | undefined)?.some((r) => r.index_status === 'indexing') ? 2000 : false,
  });
};

export const useLinuxRepo = (slug: string | null) => {
  return useQuery({
    queryKey: ['linux', 'repo', slug],
    queryFn: async () => {
      const { data } = await apiClient.get<LinuxRepo>(`/linux/repos/${slug}`);
      return data;
    },
    enabled: !!slug,
    refetchInterval: (query) => ((query.state.data as LinuxRepo | undefined)?.index_status === 'indexing' ? 2000 : false),
  });
};

const invalidateLinux = (queryClient: ReturnType<typeof useQueryClient>) => {
  queryClient.invalidateQueries({ queryKey: ['linux'] });
};

export const useCreateLinuxRepo = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: Partial<LinuxRepo>) => {
      const { data } = await apiClient.post<LinuxRepo>('/linux/repos', payload);
      return data;
    },
    onSuccess: () => invalidateLinux(queryClient),
  });
};

export const useUpdateLinuxRepo = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ slug, data }: { slug: string; data: Partial<LinuxRepo> }) => {
      const res = await apiClient.put<LinuxRepo>(`/linux/repos/${slug}`, data);
      return res.data;
    },
    onSuccess: () => invalidateLinux(queryClient),
  });
};

export const useDeleteLinuxRepo = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (slug: string) => {
      const { data } = await apiClient.delete(`/linux/repos/${slug}`);
      return data;
    },
    onSuccess: () => invalidateLinux(queryClient),
  });
};

export const useRebuildLinuxRepo = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (slug: string) => {
      const { data } = await apiClient.post<LinuxRepo>(`/linux/repos/${slug}/rebuild`);
      return data;
    },
    onSuccess: () => invalidateLinux(queryClient),
  });
};

export const useLinuxPackages = (slug: string | null) => {
  return useQuery({
    queryKey: ['linux', 'packages', slug],
    queryFn: async () => {
      const { data } = await apiClient.get<LinuxPackage[]>(`/linux/repos/${slug}/packages`);
      return data;
    },
    enabled: !!slug,
  });
};

export const useUploadLinuxPackage = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({
      slug,
      file,
      component,
      overwrite,
      onProgress,
    }: {
      slug: string;
      file: File;
      component?: string;
      overwrite?: boolean;
      onProgress?: (percent: number) => void;
    }) => {
      const form = new FormData();
      form.append('file', file);
      if (component) form.append('component', component);
      form.append('overwrite', overwrite ? 'true' : 'false');
      const { data } = await apiClient.post<PackageUploadResult>(`/linux/repos/${slug}/packages`, form, {
        headers: { 'Content-Type': 'multipart/form-data' },
        onUploadProgress: (e) => {
          if (onProgress && e.total) onProgress(Math.round((e.loaded * 100) / e.total));
        },
      });
      return data;
    },
    onSuccess: () => invalidateLinux(queryClient),
  });
};

export const useDeleteLinuxPackage = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ slug, packageId }: { slug: string; packageId: number }) => {
      const { data } = await apiClient.delete(`/linux/repos/${slug}/packages/${packageId}`);
      return data;
    },
    onSuccess: () => invalidateLinux(queryClient),
  });
};

export const useLinuxSnippets = (slug: string | null, version?: string) => {
  return useQuery({
    queryKey: ['linux', 'snippets', slug, version],
    queryFn: async () => {
      const { data } = await apiClient.get<ClientSnippet[]>(`/linux/repos/${slug}/snippets`);
      return data;
    },
    enabled: !!slug,
  });
};

export const useGpgKeys = () => {
  return useQuery({
    queryKey: ['linux', 'gpg-keys'],
    queryFn: async () => {
      const { data } = await apiClient.get<GpgKey[]>('/linux/gpg-keys');
      return data;
    },
  });
};

export const useGenerateGpgKey = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: { name: string; owner_name: string; owner_email: string; algorithm: string; expire: string }) => {
      const { data } = await apiClient.post<GpgKey>('/linux/gpg-keys', payload);
      return data;
    },
    onSuccess: () => invalidateLinux(queryClient),
  });
};

export const useImportGpgKey = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: { name: string; private_key: string; passphrase?: string }) => {
      const { data } = await apiClient.post<GpgKey>('/linux/gpg-keys/import', payload);
      return data;
    },
    onSuccess: () => invalidateLinux(queryClient),
  });
};

export const useDeleteGpgKey = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (keyId: number) => {
      const { data } = await apiClient.delete(`/linux/gpg-keys/${keyId}`);
      return data;
    },
    onSuccess: () => invalidateLinux(queryClient),
  });
};

export const useDistributions = () => {
  return useQuery({
    queryKey: ['linux', 'distributions'],
    queryFn: async () => {
      const { data } = await apiClient.get<{ codenames: DistroRelease[]; el_versions: ElVersion[] }>('/linux/distributions');
      return data;
    },
    staleTime: 60 * 60 * 1000,
  });
};
