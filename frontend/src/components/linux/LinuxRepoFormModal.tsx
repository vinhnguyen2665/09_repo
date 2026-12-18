import React, { useEffect, useState } from 'react';
import { Modal, Form, Input, Radio, Select, InputNumber, Button, Switch, AutoComplete, message } from 'antd';
import { Package } from 'lucide-react';
import { useCreateLinuxRepo, useUpdateLinuxRepo, useGpgKeys, useDistributions } from '../../api/queries';
import { LinuxRepo, LinuxRepoType } from '../../types';

interface LinuxRepoFormModalProps {
  isOpen: boolean;
  onClose: () => void;
  repo?: LinuxRepo | null; // edit mode when provided
}

const APT_ARCHES = ['amd64', 'arm64', 'armhf', 'i386', 'ppc64el', 's390x', 'riscv64', 'all'];
const RPM_ARCHES = ['x86_64', 'aarch64', 'noarch', 'ppc64le', 's390x', 'i686', 'src'];
// Fallback when the server's distro list is unavailable
const CODENAMES = ['resolute', 'noble', 'jammy', 'trixie', 'bookworm', 'stable'];
const COMPONENTS = ['main', 'contrib', 'non-free', 'universe', 'restricted', 'testing'];

const slugify = (s: string) =>
  s
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 64);

export const LinuxRepoFormModal: React.FC<LinuxRepoFormModalProps> = ({ isOpen, onClose, repo }) => {
  const [form] = Form.useForm();
  const isEdit = !!repo;
  const createMutation = useCreateLinuxRepo();
  const updateMutation = useUpdateLinuxRepo();
  const { data: keys } = useGpgKeys();
  const { data: distroData } = useDistributions();
  const distros = distroData?.codenames;
  const elVersions = distroData?.el_versions;
  const [repoType, setRepoType] = useState<LinuxRepoType>(repo?.repo_type || 'apt');
  const [slugTouched, setSlugTouched] = useState(false);
  const slugValue = Form.useWatch('slug', form);

  useEffect(() => {
    if (repo) {
      setRepoType(repo.repo_type);
      form.setFieldsValue({
        ...repo,
        gpg_key_id: repo.gpg_key_id ?? 0,
        retention_max_versions: repo.retention_max_versions ?? null,
      });
    } else {
      form.resetFields();
      setRepoType('apt');
      setSlugTouched(false);
    }
  }, [repo, form, isOpen]);

  const handleTypeChange = (t: LinuxRepoType) => {
    setRepoType(t);
    form.setFieldsValue(
      t === 'apt'
        ? { architectures: ['amd64', 'arm64', 'all'], components: ['main'], distribution: 'noble' }
        : { architectures: ['x86_64', 'aarch64', 'noarch'], el_version: '9' }
    );
  };

  const handleFinish = async (values: any) => {
    const payload: Partial<LinuxRepo> = {
      name: values.name?.trim(),
      description: values.description || '',
      visibility: values.visibility,
      enabled: values.enabled,
      architectures: values.architectures,
      gpg_key_id: values.gpg_key_id || (isEdit ? 0 : null),
      retention_max_versions: values.retention_max_versions || (isEdit ? 0 : null),
    };
    if (repoType === 'apt') {
      payload.distribution = values.distribution;
      payload.components = values.components;
    } else {
      payload.el_version = values.el_version;
    }
    try {
      if (isEdit && repo) {
        await updateMutation.mutateAsync({ slug: repo.slug, data: payload });
        message.success(`Repository '${repo.slug}' updated`);
      } else {
        await createMutation.mutateAsync({ ...payload, slug: values.slug, repo_type: repoType });
        message.success(`Repository '${values.slug}' created`);
      }
      onClose();
    } catch (err: any) {
      const detail = err.response?.data?.detail;
      message.error(Array.isArray(detail) ? detail.map((d: any) => d.msg).join('; ') : detail || 'Request failed');
    }
  };

  return (
    <Modal
      title={
        <div className="flex items-center gap-2 text-slate-100">
          <Package className="w-5 h-5 text-emerald-400" />
          <span>{isEdit ? `Edit ${repo?.slug}` : 'Create Linux Repository'}</span>
        </div>
      }
      open={isOpen}
      onCancel={onClose}
      width={640}
      footer={null}
      destroyOnClose
    >
      <Form
        form={form}
        layout="vertical"
        onFinish={handleFinish}
        initialValues={{
          repo_type: 'apt',
          visibility: 'public',
          enabled: true,
          distribution: 'noble',
          components: ['main'],
          architectures: ['amd64', 'arm64', 'all'],
          el_version: '9',
          gpg_key_id: keys?.[0]?.id ?? 0,
        }}
        className="mt-4"
      >
        {!isEdit && (
          <Form.Item label={<span className="text-slate-300">Repository Type</span>} name="repo_type">
            <Radio.Group onChange={(e) => handleTypeChange(e.target.value)} buttonStyle="solid">
              <Radio.Button value="apt">🐧 APT (Debian / Ubuntu)</Radio.Button>
              <Radio.Button value="yum">🎩 YUM / DNF (RHEL / Rocky / Alma)</Radio.Button>
            </Radio.Group>
          </Form.Item>
        )}

        <div className="grid grid-cols-2 gap-4">
          <Form.Item
            label={<span className="text-slate-300">Display Name</span>}
            name="name"
            rules={[{ required: true, message: 'Name is required' }]}
          >
            <Input
              placeholder="Internal Ubuntu Packages"
              onChange={(e) => {
                if (!isEdit && !slugTouched) form.setFieldsValue({ slug: slugify(e.target.value) });
              }}
            />
          </Form.Item>
          <Form.Item
            label={<span className="text-slate-300">Slug (URL path)</span>}
            name="slug"
            rules={[
              { required: !isEdit, message: 'Slug is required' },
              { pattern: /^[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?$/, message: 'lowercase letters, digits and -' },
            ]}
            extra={<span className="text-[11px] text-slate-500 font-mono">/repo/{repoType}/{slugValue || repo?.slug || '<slug>'}</span>}
          >
            <Input disabled={isEdit} placeholder="ubuntu-internal" onChange={() => setSlugTouched(true)} />
          </Form.Item>
        </div>

        <Form.Item label={<span className="text-slate-300">Description</span>} name="description">
          <Input placeholder="Packages built by CI for our Ubuntu servers" />
        </Form.Item>

        {repoType === 'apt' ? (
          <div className="grid grid-cols-2 gap-4">
            <Form.Item
              label={<span className="text-slate-300">Distribution (codename)</span>}
              name="distribution"
              rules={[{ required: true }]}
            >
              <AutoComplete
                placeholder="noble"
                filterOption={(input, option: any) => String(option?.value ?? '').includes(input.toLowerCase())}
                options={
                  (distros && distros.length
                    ? (['ubuntu', 'debian'] as const).map((d) => ({
                        label: d === 'ubuntu' ? 'Ubuntu' : 'Debian',
                        options: distros
                          .filter((r) => r.distro === d)
                          .map((r) => ({
                            value: r.codename,
                            label: (
                              <span className="flex justify-between gap-2">
                                <span className="font-mono">{r.codename}</span>
                                <span className={`text-[11px] ${r.status === 'eol' ? 'text-slate-500' : 'text-slate-400'}`}>
                                  {r.version}
                                  {r.status === 'upcoming' && <span className="ml-1 text-sky-400">· upcoming</span>}
                                  {r.status === 'eol' && <span className="ml-1 px-1 rounded bg-rose-500/20 text-rose-300 font-semibold">EOL</span>}
                                </span>
                              </span>
                            ),
                          })),
                      }))
                    : CODENAMES.map((c) => ({ label: c, value: c }))) as any
                }
              />
            </Form.Item>
            <Form.Item label={<span className="text-slate-300">Components</span>} name="components" rules={[{ required: true }]}>
              <Select mode="tags" options={COMPONENTS.map((c) => ({ label: c, value: c }))} />
            </Form.Item>
          </div>
        ) : (
          <Form.Item label={<span className="text-slate-300">EL Version</span>} name="el_version" rules={[{ required: true }]}>
            <Select
              showSearch
              optionFilterProp="value"
              options={(elVersions && elVersions.length
                ? elVersions
                : [{ major: '10', products: [], status: 'supported' }, { major: '9', products: [], status: 'supported' }, { major: '8', products: [], status: 'supported' }]
              ).map((e: any) => ({
                value: e.major,
                label: (
                  <span className="flex justify-between gap-2">
                    <span>
                      EL {e.major}
                      {e.products?.length ? <span className="text-[11px] text-slate-400"> · {e.products.join(', ')}</span> : null}
                    </span>
                    <span className="text-[11px]">
                      {e.status === 'upcoming' && <span className="text-sky-400">upcoming</span>}
                      {e.status === 'eol' && <span className="px-1 rounded bg-rose-500/20 text-rose-300 font-semibold">EOL</span>}
                      {e.status === 'supported' && e.eol && <span className="text-slate-500">until {e.eol}</span>}
                    </span>
                  </span>
                ),
              }))}
            />
          </Form.Item>
        )}

        <Form.Item
          label={<span className="text-slate-300">Architectures</span>}
          name="architectures"
          rules={[{ required: true }]}
        >
          <Select mode="tags" options={(repoType === 'apt' ? APT_ARCHES : RPM_ARCHES).map((a) => ({ label: a, value: a }))} />
        </Form.Item>

        <div className="grid grid-cols-2 gap-4">
          <Form.Item label={<span className="text-slate-300">Signing Key (GPG)</span>} name="gpg_key_id">
            <Select
              options={[
                { label: 'None (unsigned)', value: 0 },
                ...(keys || []).map((k) => ({ label: `${k.name} · ${k.fingerprint.slice(-16)}`, value: k.id })),
              ]}
            />
          </Form.Item>
          <Form.Item
            label={<span className="text-slate-300">Retention (max versions / package)</span>}
            name="retention_max_versions"
          >
            <InputNumber min={0} max={1000} placeholder="unlimited" className="w-full" />
          </Form.Item>
        </div>

        <div className="grid grid-cols-2 gap-4">
          <Form.Item label={<span className="text-slate-300">Visibility</span>} name="visibility">
            <Radio.Group>
              <Radio value="public">Public</Radio>
              <Radio value="private">Private (Basic Auth)</Radio>
            </Radio.Group>
          </Form.Item>
          <Form.Item label={<span className="text-slate-300">Enabled</span>} name="enabled" valuePropName="checked">
            <Switch />
          </Form.Item>
        </div>

        <div className="flex justify-end gap-2 pt-2">
          <Button onClick={onClose}>Cancel</Button>
          <Button
            type="primary"
            htmlType="submit"
            loading={createMutation.isPending || updateMutation.isPending}
            className="bg-blue-600"
          >
            {isEdit ? 'Save Changes' : 'Create Repository'}
          </Button>
        </div>
      </Form>
    </Modal>
  );
};
