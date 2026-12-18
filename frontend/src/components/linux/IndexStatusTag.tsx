import React from 'react';
import { Tag } from 'antd';
import { IndexStatus } from '../../types';

const STYLES: Record<IndexStatus, { color: string; label: string }> = {
  idle: { color: 'default', label: 'IDLE' },
  indexing: { color: 'processing', label: 'INDEXING' },
  ready: { color: 'success', label: 'READY' },
  error: { color: 'error', label: 'ERROR' },
};

export const IndexStatusTag: React.FC<{ status: IndexStatus }> = ({ status }) => {
  const s = STYLES[status] || STYLES.idle;
  return (
    <Tag color={s.color} className="mr-0 text-[10px] font-semibold">
      {s.label}
    </Tag>
  );
};
