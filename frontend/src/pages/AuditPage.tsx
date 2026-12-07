import React, { useEffect, useState, useCallback } from 'react';
import { Table, Card, Tag, Typography, message, Select, Row, Col, Space, Input, Button } from 'antd';
import { UserOutlined, SearchOutlined, ReloadOutlined } from '@ant-design/icons';
import dayjs from 'dayjs';
import { apiClient } from '../api/client';
import { AuditLog } from '../types';
import {
  AUDIT_ACTION_META,
  AUDIT_ENTITY_META,
  AUDIT_FIELD_LABELS,
  formatAuditValue,
} from '../utils/formatters';

const { Title, Text } = Typography;

function renderChanges(raw?: string) {
  if (!raw) return <Text type="secondary">—</Text>;
  try {
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== 'object') return String(raw);
    const entries = Object.entries(parsed);
    if (entries.length === 0) return <Text type="secondary">—</Text>;
    return (
      <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
        {entries.map(([key, val]) => {
          const label = AUDIT_FIELD_LABELS[key] || key;
          if (val && typeof val === 'object' && 'old' in val && 'new' in val) {
            const diff = val as { old: unknown; new: unknown };
            return (
              <div key={key} style={{ fontSize: 12 }}>
                <Text strong>{label}:</Text>{' '}
                <Text type="secondary">{formatAuditValue(diff.old)}</Text>{' '}
                → <Text>{formatAuditValue(diff.new)}</Text>
              </div>
            );
          }
          return (
            <div key={key} style={{ fontSize: 12 }}>
              <Text strong>{label}:</Text> <Text>{formatAuditValue(val)}</Text>
            </div>
          );
        })}
      </div>
    );
  } catch {
    return raw;
  }
}

export const AuditPage: React.FC = () => {
  const [logs, setLogs] = useState<AuditLog[]>([]);
  const [loading, setLoading] = useState(false);
  const [selectedEntity, setSelectedEntity] = useState<string | undefined>();
  const [selectedAction, setSelectedAction] = useState<string | undefined>();
  const [usernameFilter, setUsernameFilter] = useState('');

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const data = await apiClient.getAuditLogs({
        entity_name: selectedEntity,
        action: selectedAction,
        username: usernameFilter.trim() || undefined,
        limit: 150,
      });
      setLogs(data);
    } catch {
      message.error('Ошибка загрузки журнала аудита');
    } finally {
      setLoading(false);
    }
  }, [selectedEntity, selectedAction, usernameFilter]);

  useEffect(() => {
    const timer = setTimeout(() => {
      loadData();
    }, usernameFilter ? 300 : 0);
    return () => clearTimeout(timer);
  }, [loadData, usernameFilter]);

  const hasActiveFilters = Boolean(selectedEntity || selectedAction || usernameFilter.trim());
  const handleResetFilters = () => {
    setSelectedEntity(undefined);
    setSelectedAction(undefined);
    setUsernameFilter('');
  };

  const entityOptions = Object.entries(AUDIT_ENTITY_META)
    .filter(([k]) => k !== 'IMPORT_WAYbills')
    .map(([value, meta]) => ({ value, label: meta.label }));

  const actionOptions = Object.entries(AUDIT_ACTION_META).map(([value, meta]) => ({
    value,
    label: meta.label,
  }));

  const columns = [
    {
      title: 'Время',
      dataIndex: 'created_at',
      key: 'created_at',
      width: 170,
      render: (t: string) => dayjs(t).format('DD.MM.YYYY HH:mm:ss'),
    },
    {
      title: 'Сотрудник',
      dataIndex: 'username',
      key: 'username',
      width: 150,
      render: (u: string) => (
        <Space>
          <UserOutlined />
          <Text strong>{u}</Text>
        </Space>
      ),
    },
    {
      title: 'Действие',
      dataIndex: 'action',
      key: 'action',
      width: 170,
      render: (act: string) => {
        const meta = AUDIT_ACTION_META[act] || { label: act, color: 'default' };
        return <Tag color={meta.color}>{meta.label}</Tag>;
      },
    },
    {
      title: 'Раздел',
      dataIndex: 'entity_name',
      key: 'entity_name',
      width: 180,
      render: (e: string) => {
        const meta = AUDIT_ENTITY_META[e] || { label: e, color: 'default' };
        return <Tag color={meta.color}>{meta.label}</Tag>;
      },
    },
    {
      title: 'Детализация изменений',
      dataIndex: 'changes_json',
      key: 'changes_json',
      render: (raw: string) => renderChanges(raw),
    },
  ];

  return (
    <div>
      <Card style={{ marginBottom: 16 }}>
        <Row gutter={[12, 12]} align="middle">
          <Col xs={24} lg={8}>
            <Title level={4} style={{ margin: 0 }}>Журнал действий и аудита системы</Title>
            <Text type="secondary">Фиксация всех созданий, правок и удалений с указанием автора и времени</Text>
          </Col>
          <Col xs={24} sm={8} lg={4}>
            <Input
              placeholder="Логин сотрудника..."
              prefix={<SearchOutlined />}
              value={usernameFilter}
              onChange={(e) => setUsernameFilter(e.target.value)}
              allowClear
            />
          </Col>
          <Col xs={12} sm={8} lg={4}>
            <Select
              placeholder="Фильтр по разделу"
              style={{ width: '100%' }}
              allowClear
              showSearch
              optionFilterProp="label"
              value={selectedEntity}
              onChange={setSelectedEntity}
              options={entityOptions}
            />
          </Col>
          <Col xs={12} sm={8} lg={4}>
            <Select
              placeholder="Фильтр по действию"
              style={{ width: '100%' }}
              allowClear
              optionFilterProp="label"
              value={selectedAction}
              onChange={setSelectedAction}
              options={actionOptions}
            />
          </Col>
          <Col xs={24} lg={4} style={{ textAlign: 'right' }}>
            <Space wrap>
              {hasActiveFilters && <Button onClick={handleResetFilters}>Сбросить</Button>}
              <Button icon={<ReloadOutlined />} onClick={loadData}>Обновить</Button>
            </Space>
          </Col>
        </Row>
      </Card>

      <Card>
        <div style={{ marginBottom: 12 }}>
          <Text strong>Показано записей: {logs.length}</Text>
        </div>
        <Table
          dataSource={logs}
          columns={columns}
          rowKey="id"
          loading={loading}
          scroll={{ x: 'max-content' }}
          pagination={{ pageSize: 25, showSizeChanger: true }}
        />
      </Card>
    </div>
  );
};
