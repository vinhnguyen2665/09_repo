import React, { useState } from 'react';
import { Modal, Tabs, Form, Input, Select, Button, Table, Tag, message, Popconfirm, Empty } from 'antd';
import { KeyRound, Copy, Trash2, Plus, Upload } from 'lucide-react';
import { useGpgKeys, useGenerateGpgKey, useImportGpgKey, useDeleteGpgKey } from '../../api/queries';
import { GpgKey } from '../../types';

interface GpgKeyManagerModalProps {
  isOpen: boolean;
  onClose: () => void;
}

const errorText = (err: any) => {
  const d = err?.response?.data?.detail;
  return Array.isArray(d) ? d.map((x: any) => x.msg).join('; ') : d || 'Request failed';
};

export const GpgKeyManagerModal: React.FC<GpgKeyManagerModalProps> = ({ isOpen, onClose }) => {
  const { data: keys, isLoading } = useGpgKeys();
  const generate = useGenerateGpgKey();
  const importKey = useImportGpgKey();
  const deleteKey = useDeleteGpgKey();
  const [tab, setTab] = useState('list');
  const [genForm] = Form.useForm();
  const [impForm] = Form.useForm();

  const copy = (text: string, what: string) => {
    navigator.clipboard.writeText(text);
    message.success(`${what} copied`);
  };

  const columns = [
    {
      title: 'Name',
      dataIndex: 'name',
      render: (name: string, k: GpgKey) => (
        <div>
          <div className="font-semibold text-slate-100">{name}</div>
          <div className="text-[11px] text-slate-500">{k.uid}</div>
        </div>
      ),
    },
    {
      title: 'Fingerprint',
      dataIndex: 'fingerprint',
      render: (fp: string) => <span className="font-mono text-[11px] text-slate-300">{fp.replace(/(.{4})/g, '$1 ').trim()}</span>,
    },
    { title: 'Algorithm', dataIndex: 'algorithm', render: (a: string) => <Tag color="geekblue">{a}</Tag> },
    {
      title: 'Used by',
      dataIndex: 'used_by',
      render: (u: string[]) => (u.length ? u.map((s) => <Tag key={s}>{s}</Tag>) : <span className="text-slate-500 text-xs">—</span>),
    },
    {
      title: '',
      key: 'actions',
      render: (_: unknown, k: GpgKey) => (
        <div className="flex gap-1 justify-end">
          <Button size="small" type="text" icon={<Copy className="w-3.5 h-3.5" />} onClick={() => copy(k.public_key, 'Public key')} title="Copy public key" />
          <Popconfirm
            title="Delete this key?"
            description="Repositories must be detached first. This cannot be undone."
            onConfirm={async () => {
              try {
                await deleteKey.mutateAsync(k.id);
                message.success('Key deleted');
              } catch (e) {
                message.error(errorText(e));
              }
            }}
          >
            <Button size="small" type="text" danger icon={<Trash2 className="w-3.5 h-3.5" />} disabled={k.used_by.length > 0} />
          </Popconfirm>
        </div>
      ),
    },
  ];

  return (
    <Modal
      title={
        <div className="flex items-center gap-2 text-slate-100">
          <KeyRound className="w-5 h-5 text-amber-400" />
          <span>GPG Signing Keys</span>
        </div>
      }
      open={isOpen}
      onCancel={onClose}
      width={860}
      footer={null}
    >
      <p className="text-xs text-slate-400 mb-2">
        Private keys are stored encrypted on the server and are never returned by the API. Only the public key is exposed at
        <span className="font-mono"> /repo/&lt;type&gt;/&lt;slug&gt;/gpg.key</span>.
      </p>
      <Tabs
        activeKey={tab}
        onChange={setTab}
        items={[
          {
            key: 'list',
            label: 'Keys',
            children: (
              <Table
                size="small"
                rowKey="id"
                loading={isLoading}
                dataSource={keys || []}
                columns={columns as any}
                pagination={false}
                locale={{ emptyText: <Empty description="No keys yet: generate or import one" /> }}
              />
            ),
          },
          {
            key: 'generate',
            label: (
              <span className="flex items-center gap-1">
                <Plus className="w-3.5 h-3.5" /> Generate
              </span>
            ),
            children: (
              <Form
                form={genForm}
                layout="vertical"
                initialValues={{ algorithm: 'ed25519', expire: '0', owner_name: 'Zero9Repo Signing Key', owner_email: 'repo@zero9repo.local' }}
                onFinish={async (values) => {
                  try {
                    await generate.mutateAsync(values);
                    message.success('Key generated');
                    genForm.resetFields();
                    setTab('list');
                  } catch (e) {
                    message.error(errorText(e));
                  }
                }}
              >
                <div className="grid grid-cols-2 gap-4">
                  <Form.Item label="Key name" name="name" rules={[{ required: true }]}>
                    <Input placeholder="release-2026" />
                  </Form.Item>
                  <Form.Item label="Algorithm" name="algorithm">
                    <Select
                      options={[
                        { label: 'Ed25519 (fast, modern)', value: 'ed25519' },
                        { label: 'RSA 4096 (widest compatibility)', value: 'rsa4096' },
                        { label: 'RSA 3072', value: 'rsa3072' },
                      ]}
                    />
                  </Form.Item>
                  <Form.Item label="Owner name" name="owner_name" rules={[{ required: true }]}>
                    <Input />
                  </Form.Item>
                  <Form.Item label="Owner email" name="owner_email" rules={[{ required: true, type: 'email' }]}>
                    <Input />
                  </Form.Item>
                  <Form.Item label="Expiry" name="expire" extra="0 = never, or e.g. 2y / 365d">
                    <Input />
                  </Form.Item>
                </div>
                <Button type="primary" htmlType="submit" loading={generate.isPending} className="bg-blue-600">
                  Generate Key
                </Button>
              </Form>
            ),
          },
          {
            key: 'import',
            label: (
              <span className="flex items-center gap-1">
                <Upload className="w-3.5 h-3.5" /> Import
              </span>
            ),
            children: (
              <Form
                form={impForm}
                layout="vertical"
                onFinish={async (values) => {
                  try {
                    await importKey.mutateAsync(values);
                    message.success('Key imported');
                    impForm.resetFields();
                    setTab('list');
                  } catch (e) {
                    message.error(errorText(e));
                  }
                }}
              >
                <Form.Item label="Key name" name="name" rules={[{ required: true }]}>
                  <Input placeholder="existing-release-key" />
                </Form.Item>
                <Form.Item
                  label="ASCII-armored private key"
                  name="private_key"
                  rules={[{ required: true }]}
                  extra="gpg --armor --export-secret-keys <KEYID>"
                >
                  <Input.TextArea rows={8} className="font-mono text-xs" placeholder="-----BEGIN PGP PRIVATE KEY BLOCK-----" />
                </Form.Item>
                <Form.Item label="Passphrase (if protected)" name="passphrase">
                  <Input.Password autoComplete="new-password" />
                </Form.Item>
                <Button type="primary" htmlType="submit" loading={importKey.isPending} className="bg-blue-600">
                  Import Key
                </Button>
              </Form>
            ),
          },
        ]}
      />
    </Modal>
  );
};
