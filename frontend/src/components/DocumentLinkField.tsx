import React, { useState } from 'react';
import { Input, Button, Space, Upload, Tooltip, message } from 'antd';
import { UploadOutlined, EyeOutlined, LinkOutlined } from '@ant-design/icons';
import { apiClient } from '../api/client';

export function openDocumentUrl(rawUrl?: string | null): void {
  const trimmed = (rawUrl || '').trim();
  if (!trimmed) return;

  if (trimmed.startsWith('/api/v1/files/')) {
    const token = localStorage.getItem('access_token') || '';
    const sep = trimmed.includes('?') ? '&' : '?';
    const targetUrl = token ? `${trimmed}${sep}token=${encodeURIComponent(token)}` : trimmed;
    window.open(targetUrl, '_blank', 'noopener,noreferrer');
    return;
  }

  const lower = trimmed.toLowerCase();
  if (lower.startsWith('http://') || lower.startsWith('https://')) {
    window.open(trimmed, '_blank', 'noopener,noreferrer');
    return;
  }

  if (/^[a-z][a-z0-9+.-]*:/i.test(trimmed)) {
    message.error('Небезопасная или неподдерживаемая ссылка');
    return;
  }

  window.open(`https://${trimmed}`, '_blank', 'noopener,noreferrer');
}

interface DocumentLinkInputProps {
  value?: string;
  onChange?: (val?: string) => void;
  placeholder?: string;
}

export const DocumentLinkInput: React.FC<DocumentLinkInputProps> = ({
  value,
  onChange,
  placeholder = 'Вставьте ссылку или загрузите скан...',
}) => {
  const [uploading, setUploading] = useState(false);

  const handleUpload = async (file: File) => {
    if (file.size > 15 * 1024 * 1024) {
      message.error('Размер файла превышает 15 МБ');
      return false;
    }
    setUploading(true);
    try {
      const res = await apiClient.uploadFile(file);
      onChange?.(res.url);
      message.success(`Файл «${res.original_name}» загружен`);
    } catch (err: any) {
      message.error(err.response?.data?.detail || 'Ошибка загрузки файла');
    } finally {
      setUploading(false);
    }
    return false;
  };

  return (
    <Space.Compact style={{ width: '100%' }}>
      <Input
        prefix={<LinkOutlined style={{ color: '#bfbfbf' }} />}
        value={value}
        onChange={(e) => onChange?.(e.target.value)}
        placeholder={placeholder}
        allowClear
      />
      <Upload
        showUploadList={false}
        beforeUpload={handleUpload}
        accept=".pdf,.jpg,.jpeg,.png,.webp,.doc,.docx"
      >
        <Tooltip title="Загрузить скан (PDF, фото, Word до 15 МБ)">
          <Button icon={<UploadOutlined />} loading={uploading}>
            Файл
          </Button>
        </Tooltip>
      </Upload>
      {value && value.trim() && (
        <Tooltip title="Открыть документ">
          <Button icon={<EyeOutlined />} onClick={() => openDocumentUrl(value)} />
        </Tooltip>
      )}
    </Space.Compact>
  );
};
