import React, { useState } from 'react';
import { Button, Segmented, Spin, Empty, Modal, message, Tag } from 'antd';
import { Package, Plus, KeyRound, Copy, Check, Pencil, Trash2, Lock, Globe, ShieldCheck, ShieldOff, ShieldAlert, LogIn } from 'lucide-react';
import { useLinuxRepos, useDeleteLinuxRepo } from '../../api/queries';
import { useAuth } from '../../context/AuthContext';
import { LinuxRepo } from '../../types';
import { formatBytes } from '../dashboard/StorageGauge';
import { LinuxRepoFormModal } from './LinuxRepoFormModal';
import { LinuxRepoDetailDrawer } from './LinuxRepoDetailDrawer';
import { GpgKeyManagerModal } from './GpgKeyManagerModal';
import { IndexStatusTag } from './IndexStatusTag';

export const LinuxRepoManager: React.FC = () => {
  const { isAuthenticated, openLoginModal, user } = useAuth();
  const { data: repos, isLoading } = useLinuxRepos();
  const deleteMutation = useDeleteLinuxRepo();

  const [typeFilter, setTypeFilter] = useState<string>('all');
  const [formOpen, setFormOpen] = useState(false);
  const [editing, setEditing] = useState<LinuxRepo | null>(null);
  const [detailSlug, setDetailSlug] = useState<string | null>(null);
  const [keysOpen, setKeysOpen] = useState(false);
  const [copied, setCopied] = useState('');

  const isAdmin = user?.role === 'admin';

  if (!isAuthenticated) {
    return (
      <div className="glass-panel rounded-3xl p-12 text-center max-w-lg mx-auto my-12 space-y-6 border border-slate-800 shadow-2xl">
        <div className="w-16 h-16 rounded-2xl bg-gradient-to-tr from-emerald-600 to-teal-600 flex items-center justify-center mx-auto">
          <ShieldAlert className="w-8 h-8 text-white" />
        </div>
        <div className="space-y-2">
          <h2 className="text-xl font-bold text-slate-100">Sign In Required</h2>
          <p className="text-sm text-slate-400">Please sign in to manage APT and YUM/DNF repositories.</p>
        </div>
        <Button type="primary" size="large" icon={<LogIn className="w-4 h-4" />} onClick={openLoginModal} className="bg-blue-600 mx-auto flex items-center gap-2">
          Sign In Now
        </Button>
      </div>
    );
  }

  const filtered = (repos || []).filter((r) => typeFilter === 'all' || r.repo_type === typeFilter);

  const handleCopy = (repo: LinuxRepo) => {
    navigator.clipboard.writeText(repo.repo_url || '');
    setCopied(repo.slug);
    message.success(`Copied URL of ${repo.slug}`);
    setTimeout(() => setCopied(''), 1500);
  };

  const handleDelete = (repo: LinuxRepo) => {
    Modal.confirm({
      title: 'Delete Linux Repository',
      content: `Permanently delete '${repo.slug}', its ${repo.package_count} packages and all published metadata?`,
      okText: 'Delete Forever',
      okType: 'danger',
      onOk: async () => {
        try {
          await deleteMutation.mutateAsync(repo.slug);
          message.success(`Repository ${repo.slug} deleted`);
        } catch {
          message.error('Failed to delete repository');
        }
      },
    });
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-bold text-slate-100 tracking-tight flex items-center gap-2.5">
            <Package className="w-5 h-5 text-emerald-400" />
            Linux Package Repositories
          </h2>
          <p className="text-xs text-slate-400">Signed APT (Debian / Ubuntu) and YUM/DNF (RHEL / Rocky / AlmaLinux) repositories</p>
        </div>
        <div className="flex items-center gap-2">
          <Button icon={<KeyRound className="w-4 h-4" />} onClick={() => setKeysOpen(true)} className="flex items-center gap-1.5 text-xs h-9 rounded-xl">
            GPG Keys
          </Button>
          {isAdmin && (
            <Button
              type="primary"
              icon={<Plus className="w-4 h-4" />}
              onClick={() => {
                setEditing(null);
                setFormOpen(true);
              }}
              className="bg-blue-600 hover:bg-blue-500 border-none flex items-center gap-1.5 text-xs h-9 px-4 rounded-xl shadow-lg shadow-blue-600/20"
            >
              Create Repository
            </Button>
          )}
        </div>
      </div>

      <div className="flex items-center gap-3 p-4 rounded-2xl bg-slate-900/60 border border-slate-800/80">
        <span className="text-xs text-slate-400 font-medium">Type:</span>
        <Segmented
          value={typeFilter}
          onChange={(v) => setTypeFilter(v as string)}
          options={[
            { label: 'All', value: 'all' },
            { label: '🐧 APT', value: 'apt' },
            { label: '🎩 YUM / DNF', value: 'yum' },
          ]}
        />
      </div>

      {isLoading ? (
        <div className="h-64 flex items-center justify-center">
          <Spin size="large" />
        </div>
      ) : filtered.length === 0 ? (
        <div className="p-12 text-center">
          <Empty description={<span className="text-slate-500">No Linux repositories yet</span>} />
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
          {filtered.map((repo) => (
            <div
              key={repo.id}
              className="glass-panel glass-panel-hover rounded-2xl p-5 flex flex-col justify-between space-y-4 cursor-pointer"
              onClick={() => setDetailSlug(repo.slug)}
            >
              <div className="space-y-3">
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-center gap-2.5">
                    <span className="text-2xl">{repo.repo_type === 'apt' ? '🐧' : '🎩'}</span>
                    <div>
                      <div className="flex items-center gap-2">
                        <h3 className="font-mono font-bold text-slate-100 text-sm">{repo.slug}</h3>
                        {!repo.enabled && (
                          <span className="text-[10px] px-1.5 rounded bg-rose-500/20 text-rose-400 border border-rose-500/30">DISABLED</span>
                        )}
                      </div>
                      <p className="text-[11px] text-slate-400 truncate max-w-[200px]">{repo.description || repo.name}</p>
                    </div>
                  </div>
                  <IndexStatusTag status={repo.index_status} />
                </div>

                <div
                  className="flex items-center justify-between px-3 py-1.5 rounded-lg bg-slate-900/90 border border-slate-800 text-xs font-mono"
                  onClick={(e) => e.stopPropagation()}
                >
                  <span className="text-slate-400 truncate max-w-[230px]" title={repo.repo_url}>
                    {repo.repo_url}
                  </span>
                  <Button
                    type="text"
                    size="small"
                    icon={copied === repo.slug ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5 text-slate-400" />}
                    onClick={() => handleCopy(repo)}
                  />
                </div>

                <div className="flex flex-wrap gap-1 text-[10px]">
                  <Tag color={repo.repo_type === 'apt' ? 'orange' : 'red'} className="mr-0">
                    {repo.repo_type === 'apt' ? `${repo.distribution} · ${repo.components.join(',')}` : `EL ${repo.el_version}`}
                  </Tag>
                  {repo.architectures.map((a) => (
                    <Tag key={a} className="mr-0">
                      {a}
                    </Tag>
                  ))}
                </div>

                <div className="flex items-center gap-3 text-[11px] text-slate-400">
                  <span className="flex items-center gap-1">
                    {repo.visibility === 'private' ? <Lock className="w-3 h-3 text-amber-400" /> : <Globe className="w-3 h-3 text-sky-400" />}
                    {repo.visibility}
                  </span>
                  <span className="flex items-center gap-1">
                    {repo.gpg_key_id ? <ShieldCheck className="w-3 h-3 text-emerald-400" /> : <ShieldOff className="w-3 h-3 text-rose-400" />}
                    {repo.gpg_key_id ? 'signed' : 'unsigned'}
                  </span>
                  {repo.retention_max_versions ? <span>keep {repo.retention_max_versions}</span> : null}
                </div>
              </div>

              <div className="pt-3 border-t border-slate-800/80 flex items-center justify-between text-xs" onClick={(e) => e.stopPropagation()}>
                <div className="text-slate-400 font-mono text-[11px]">
                  <strong>{repo.package_count}</strong> packages • {formatBytes(repo.total_size_bytes || 0)}
                </div>
                {isAdmin && (
                  <div className="flex items-center gap-1">
                    <Button
                      type="text"
                      size="small"
                      icon={<Pencil className="w-3.5 h-3.5 text-slate-400" />}
                      onClick={() => {
                        setEditing(repo);
                        setFormOpen(true);
                      }}
                    />
                    <Button type="text" size="small" danger icon={<Trash2 className="w-3.5 h-3.5 text-rose-400" />} onClick={() => handleDelete(repo)} />
                  </div>
                )}
              </div>
            </div>
          ))}
        </div>
      )}

      {formOpen && <LinuxRepoFormModal isOpen={formOpen} repo={editing} onClose={() => setFormOpen(false)} />}
      <LinuxRepoDetailDrawer slug={detailSlug} onClose={() => setDetailSlug(null)} />
      <GpgKeyManagerModal isOpen={keysOpen} onClose={() => setKeysOpen(false)} />
    </div>
  );
};
