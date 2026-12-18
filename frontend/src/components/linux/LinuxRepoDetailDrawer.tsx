import React, { useMemo, useState } from 'react';
import { Drawer, Tabs, Table, Button, Upload, Select, Checkbox, Tag, Input, Popconfirm, Progress, message, Empty, Tooltip } from 'antd';
import { Copy, Check, Trash2, UploadCloud, RefreshCw, Download, Terminal, FileText, Package } from 'lucide-react';
import {
  useLinuxRepo,
  useLinuxPackages,
  useUploadLinuxPackage,
  useDeleteLinuxPackage,
  useLinuxSnippets,
  useRebuildLinuxRepo,
} from '../../api/queries';
import { LinuxPackage } from '../../types';
import { formatBytes } from '../dashboard/StorageGauge';
import { IndexStatusTag } from './IndexStatusTag';

interface LinuxRepoDetailDrawerProps {
  slug: string | null;
  onClose: () => void;
}

const errorText = (err: any) => {
  const d = err?.response?.data?.detail;
  return Array.isArray(d) ? d.map((x: any) => x.msg).join('; ') : d || 'Request failed';
};

export const LinuxRepoDetailDrawer: React.FC<LinuxRepoDetailDrawerProps> = ({ slug, onClose }) => {
  const { data: repo } = useLinuxRepo(slug);
  const { data: packages, isLoading: pkgsLoading } = useLinuxPackages(slug);
  const { data: snippets } = useLinuxSnippets(slug, repo ? `${repo.visibility}-${repo.gpg_key_id}-${repo.updated_at}` : undefined);
  const upload = useUploadLinuxPackage();
  const deletePkg = useDeleteLinuxPackage();
  const rebuild = useRebuildLinuxRepo();

  const [component, setComponent] = useState<string | undefined>();
  const [overwrite, setOverwrite] = useState(false);
  const [progress, setProgress] = useState<number | null>(null);
  const [search, setSearch] = useState('');
  const [copied, setCopied] = useState('');

  const ext = repo?.repo_type === 'apt' ? '.deb' : '.rpm';

  const filtered = useMemo(
    () => (packages || []).filter((p) => !search || p.name.toLowerCase().includes(search.toLowerCase())),
    [packages, search]
  );

  const copy = (text: string, key: string) => {
    navigator.clipboard.writeText(text);
    setCopied(key);
    message.success('Copied to clipboard');
    setTimeout(() => setCopied(''), 1500);
  };

  const handleUpload = async (file: File) => {
    if (!repo) return;
    try {
      setProgress(0);
      const res = await upload.mutateAsync({
        slug: repo.slug,
        file,
        component: repo.repo_type === 'apt' ? component || repo.components[0] : undefined,
        overwrite,
        onProgress: setProgress,
      });
      message.success(`Uploaded ${res.package.name} ${res.package.full_version} (${res.package.arch}); metadata is rebuilding`);
      if (res.removed_by_retention.length) {
        message.info(`Retention removed ${res.removed_by_retention.map((p) => p.full_version).join(', ')}`);
      }
    } catch (e) {
      message.error(errorText(e));
    } finally {
      setProgress(null);
    }
  };

  const columns = [
    {
      title: 'Package',
      dataIndex: 'name',
      render: (name: string, p: LinuxPackage) => (
        <div>
          <div className="font-mono font-semibold text-slate-100">{name}</div>
          {p.summary && <div className="text-[11px] text-slate-500 truncate max-w-[260px]">{p.summary}</div>}
        </div>
      ),
    },
    { title: 'Version', dataIndex: 'full_version', render: (v: string) => <span className="font-mono text-xs">{v}</span> },
    { title: 'Arch', dataIndex: 'arch', render: (a: string) => <Tag>{a}</Tag> },
    ...(repo?.repo_type === 'apt'
      ? [{ title: 'Component', dataIndex: 'component', render: (c: string) => <Tag color="purple">{c}</Tag> }]
      : []),
    { title: 'Size', dataIndex: 'size_bytes', render: (s: number) => <span className="text-xs">{formatBytes(s)}</span> },
    {
      title: 'SHA256',
      dataIndex: 'sha256',
      render: (h: string) => (
        <Tooltip title={h}>
          <span className="font-mono text-[11px] text-slate-400 cursor-pointer" onClick={() => copy(h, h)}>
            {h.slice(0, 12)}…
          </span>
        </Tooltip>
      ),
    },
    {
      title: 'Uploaded',
      dataIndex: 'created_at',
      render: (d: string, p: LinuxPackage) => (
        <div className="text-[11px] text-slate-400">
          {new Date(d).toLocaleString()}
          {p.uploaded_by && <div>by {p.uploaded_by}</div>}
        </div>
      ),
    },
    {
      title: '',
      key: 'actions',
      render: (_: unknown, p: LinuxPackage) => (
        <div className="flex gap-1 justify-end">
          <Button size="small" type="text" icon={<Download className="w-3.5 h-3.5" />} href={p.download_url} target="_blank" />
          <Popconfirm
            title={`Delete ${p.filename}?`}
            description="The file is removed and the metadata rebuilt."
            okButtonProps={{ danger: true }}
            onConfirm={async () => {
              try {
                await deletePkg.mutateAsync({ slug: repo!.slug, packageId: p.id });
                message.success('Package deleted');
              } catch (e) {
                message.error(errorText(e));
              }
            }}
          >
            <Button size="small" type="text" danger icon={<Trash2 className="w-3.5 h-3.5" />} />
          </Popconfirm>
        </div>
      ),
    },
  ];

  return (
    <Drawer
      open={!!slug}
      onClose={onClose}
      width={980}
      styles={{
        header: { background: '#0b1120', borderBottom: '1px solid #1e293b' },
        body: { background: '#0b1120' },
      }}
      title={
        repo && (
          <div className="flex items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <span className="text-xl">{repo.repo_type === 'apt' ? '🐧' : '🎩'}</span>
              <div>
                <div className="font-mono text-slate-100">{repo.slug}</div>
                <div className="text-[11px] text-slate-400 font-normal">{repo.name}</div>
              </div>
            </div>
            <div className="flex items-center gap-2">
              <IndexStatusTag status={repo.index_status} />
              <Button
                size="small"
                icon={<RefreshCw className={`w-3.5 h-3.5 ${repo.index_status === 'indexing' ? 'animate-spin' : ''}`} />}
                onClick={() => rebuild.mutate(repo.slug)}
                disabled={repo.index_status === 'indexing'}
              >
                Rebuild metadata
              </Button>
            </div>
          </div>
        )
      }
    >
      {repo && (
        <Tabs
          items={[
            {
              key: 'packages',
              label: (
                <span className="flex items-center gap-1.5">
                  <Package className="w-4 h-4" /> Packages ({packages?.length || 0})
                </span>
              ),
              children: (
                <div className="space-y-4">
                  <div className="p-4 rounded-xl bg-slate-900/60 border border-slate-800 space-y-3">
                    <div className="flex flex-wrap items-center gap-3">
                      {repo.repo_type === 'apt' && (
                        <div className="flex items-center gap-2 text-xs text-slate-400">
                          Component
                          <Select
                            size="small"
                            value={component || repo.components[0]}
                            onChange={setComponent}
                            options={repo.components.map((c) => ({ label: c, value: c }))}
                            style={{ width: 140 }}
                          />
                        </div>
                      )}
                      <Checkbox checked={overwrite} onChange={(e) => setOverwrite(e.target.checked)}>
                        <span className="text-xs text-slate-300">Overwrite existing version</span>
                      </Checkbox>
                    </div>
                    <Upload.Dragger
                      accept={ext}
                      multiple
                      showUploadList={false}
                      disabled={!repo.enabled || progress !== null}
                      customRequest={async ({ file, onSuccess }) => {
                        await handleUpload(file as File);
                        onSuccess?.({});
                      }}
                    >
                      <div className="py-2 text-slate-300 flex flex-col items-center gap-1">
                        <UploadCloud className="w-7 h-7 text-blue-400" />
                        <div className="text-sm">
                          Drop <span className="font-mono">{ext}</span> files here or click to browse
                        </div>
                        <div className="text-[11px] text-slate-500">
                          Allowed architectures: {repo.architectures.join(', ')}
                          {repo.retention_max_versions ? ` · keeps the newest ${repo.retention_max_versions} versions` : ''}
                        </div>
                      </div>
                    </Upload.Dragger>
                    {progress !== null && <Progress percent={progress} size="small" status="active" />}
                  </div>

                  <Input.Search placeholder="Filter by package name" allowClear onChange={(e) => setSearch(e.target.value)} className="max-w-xs" />
                  <Table
                    size="small"
                    rowKey="id"
                    loading={pkgsLoading}
                    dataSource={filtered}
                    columns={columns as any}
                    pagination={{ pageSize: 20, hideOnSinglePage: true }}
                    locale={{ emptyText: <Empty description={`No packages yet: upload a ${ext} file`} /> }}
                  />
                </div>
              ),
            },
            {
              key: 'client',
              label: (
                <span className="flex items-center gap-1.5">
                  <Terminal className="w-4 h-4" /> Client setup
                </span>
              ),
              children: (
                <div className="space-y-4">
                  {repo.visibility === 'private' && (
                    <div className="text-xs p-3 rounded-lg bg-amber-950/30 border border-amber-500/30 text-amber-200">
                      Private repository: replace <span className="font-mono">&lt;username&gt;</span> and{' '}
                      <span className="font-mono">&lt;api-token&gt;</span> with your account and an API token (Access &amp; Users → API Tokens).
                    </div>
                  )}
                  {!repo.gpg_key_id && (
                    <div className="text-xs p-3 rounded-lg bg-rose-950/30 border border-rose-500/30 text-rose-200">
                      No signing key attached: clients must trust this repository explicitly. Attach a GPG key in the repository settings.
                    </div>
                  )}
                  {(snippets || []).map((s) => (
                    <div key={s.id} className="rounded-xl border border-slate-800 bg-slate-950/70 overflow-hidden">
                      <div className="flex items-center justify-between px-3 py-2 bg-slate-900/80 border-b border-slate-800">
                        <span className="text-xs font-semibold text-slate-200">{s.title}</span>
                        <Button
                          size="small"
                          type="text"
                          icon={copied === s.id ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                          onClick={() => copy(s.content, s.id)}
                        />
                      </div>
                      <pre className="m-0 p-3 text-[12px] leading-relaxed font-mono text-emerald-200 whitespace-pre-wrap break-all">{s.content}</pre>
                      {s.description && <div className="px-3 pb-2 text-[11px] text-slate-500">{s.description}</div>}
                    </div>
                  ))}
                </div>
              ),
            },
            {
              key: 'status',
              label: (
                <span className="flex items-center gap-1.5">
                  <FileText className="w-4 h-4" /> Index status
                </span>
              ),
              children: (
                <div className="space-y-3 text-xs text-slate-300">
                  <div className="grid grid-cols-2 gap-3">
                    <div>Status: <IndexStatusTag status={repo.index_status} /></div>
                    <div>Last indexed: {repo.last_indexed_at ? new Date(repo.last_indexed_at).toLocaleString() : 'never'}</div>
                    <div>
                      Signing key:{' '}
                      {repo.gpg_key_name ? (
                        <span className="font-mono">{repo.gpg_key_name} ({repo.gpg_fingerprint?.slice(-16)})</span>
                      ) : (
                        'none'
                      )}
                    </div>
                    <div>
                      URL: <span className="font-mono">{repo.repo_url}</span>
                    </div>
                  </div>
                  <pre className="p-3 rounded-lg bg-slate-950 border border-slate-800 font-mono text-[11px] whitespace-pre-wrap max-h-96 overflow-auto">
                    {repo.index_log || 'No indexing run yet.'}
                  </pre>
                </div>
              ),
            },
          ]}
        />
      )}
    </Drawer>
  );
};
