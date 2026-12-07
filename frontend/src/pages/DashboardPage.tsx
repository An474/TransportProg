import React, { useEffect, useState, useCallback } from 'react';
import { Row, Col, Card, Statistic, Table, Tag, Typography, Button, Space, Spin, Alert, message } from 'antd';
import {
  CarOutlined,
  WarningOutlined,
  SafetyCertificateOutlined,
  DollarOutlined,
  FileTextOutlined,
  SwapOutlined,
  DownloadOutlined,
  ReloadOutlined,
  TeamOutlined
} from '@ant-design/icons';
import { useNavigate } from 'react-router-dom';
import { apiClient } from '../api/client';
import { DashboardStats, Vehicle, Fine } from '../types';
import { useAuth } from '../context/AuthContext';
import { formatDate } from '../utils/formatters';

const { Title, Text } = Typography;

export const DashboardPage: React.FC = () => {
  const [stats, setStats] = useState<DashboardStats | null>(null);
  const [urgentVehicles, setUrgentVehicles] = useState<Vehicle[]>([]);
  const [unpaidFines, setUnpaidFines] = useState<Fine[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [exporting, setExporting] = useState(false);
  const navigate = useNavigate();
  const { hasRole } = useAuth();

  const handleExport = async () => {
    setExporting(true);
    try {
      await apiClient.downloadFile('/reports/export/vehicles', `Vehicles_Registry.xlsx`);
      message.success('Реестр автопарка выгружен');
    } catch {
      message.error('Не удалось выгрузить реестр автопарка');
    } finally {
      setExporting(false);
    }
  };

  const loadData = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    try {
      const [dashStats, vehiclesData, finesData] = await Promise.all([
        apiClient.getDashboardStats(),
        apiClient.getVehicles(),
        apiClient.getFines()
      ]);
      setStats(dashStats);

      // Filter & sort critical vehicles strictly where numeric days <= 15 (ignore null/unset dates)
      const minDays = (v: Vehicle) => {
        const vals = [v.days_to_insurance, v.days_to_inspection].filter((d): d is number => typeof d === 'number');
        return vals.length > 0 ? Math.min(...vals) : 99999;
      };
      const urgent = vehiclesData
        .filter((v) =>
          v.insurance_state === 'EXPIRED' ||
          v.inspection_state === 'EXPIRED' ||
          (typeof v.days_to_insurance === 'number' && v.days_to_insurance <= 15) ||
          (typeof v.days_to_inspection === 'number' && v.days_to_inspection <= 15)
        )
        .sort((a, b) => minDays(a) - minDays(b))
        .slice(0, 8);
      setUrgentVehicles(urgent);

      // Top unpaid / refused fines (exclude not-our-car)
      const criticalFines = finesData
        .filter((f) => !f.is_not_our_car && ['REFUSED', 'NOTIFIED', 'NEW', 'DISPUTED'].includes(f.status))
        .slice(0, 8);
      setUnpaidFines(criticalFines);
    } catch {
      setLoadError('Не удалось загрузить сводные данные дашборда. Проверьте подключение к серверу.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  if (loading && !stats) {
    return <div style={{ textAlign: 'center', padding: 80 }}><Spin size="large" /></div>;
  }

  if (loadError || !stats) {
    return (
      <div style={{ padding: 24 }}>
        <Alert
          type="error"
          showIcon
          title="Ошибка загрузки панели управления"
          description={loadError || 'Данные недоступны'}
          action={
            <Button icon={<ReloadOutlined />} type="primary" onClick={loadData}>
              Повторить
            </Button>
          }
        />
      </div>
    );
  }

  return (
    <div>
      <div className="page-header-bar" style={{ marginBottom: 20 }}>
        <div>
          <Title level={3} style={{ margin: 0 }}>Панель управления автопарком</Title>
          <Text type="secondary">Оперативная сводка на текущую дату</Text>
        </div>
        <Space wrap>
          {hasRole(['admin', 'dispatcher']) && (
            <>
              <Button icon={<FileTextOutlined />} onClick={() => navigate('/waybills')}>Выписать путевой</Button>
              <Button icon={<SwapOutlined />} onClick={() => navigate('/assignments')}>Оформить пересадку</Button>
              <Button icon={<WarningOutlined />} danger onClick={() => navigate('/fines')}>Внести штраф</Button>
            </>
          )}
          <Button icon={<ReloadOutlined />} loading={loading} onClick={loadData}>
            Обновить
          </Button>
          <Button icon={<DownloadOutlined />} type="primary" loading={exporting} onClick={handleExport}>
            Экспорт в Excel
          </Button>
        </Space>
      </div>

      {/* Summary KPI Cards */}
      <Row gutter={[16, 16]}>
        <Col xs={24} sm={12} lg={6}>
          <Card hoverable onClick={() => navigate('/vehicles')} style={{ borderLeft: '4px solid #1890ff' }}>
            <Statistic
              title="Всего автопарка"
              value={stats.total_vehicles}
              prefix={<CarOutlined style={{ color: '#1890ff' }} />}
              suffix={<Text type="secondary" style={{ fontSize: 13 }}>ед.</Text>}
            />
            <div style={{ marginTop: 8, fontSize: 12, color: '#8c8c8c' }}>
              В строю: <span style={{ color: '#52c41a', fontWeight: 600 }}>{stats.active_vehicles}</span> | Ремонт: <span style={{ color: '#fa8c16', fontWeight: 600 }}>{stats.repair_vehicles}</span> | Резерв: <span style={{ color: '#1677ff', fontWeight: 600 }}>{stats.reserve_vehicles}</span>
            </div>
          </Card>
        </Col>

        <Col xs={24} sm={12} lg={6}>
          <Card hoverable onClick={() => navigate('/vehicles?inspection_state=EXPIRED')} style={{ borderLeft: '4px solid #f5222d' }}>
            <Statistic
              title="Просрочен техосмотр"
              value={stats.inspection_expired}
              styles={{ content: { color: '#cf1322' } }}
              prefix={<WarningOutlined style={{ color: '#f5222d' }} />}
              suffix={<Text type="secondary" style={{ fontSize: 13 }}>авто</Text>}
            />
            <div style={{ marginTop: 8, fontSize: 12, color: '#8c8c8c' }}>
              Требуют внимания (&lt;30 дн): <span style={{ color: '#faad14', fontWeight: 600 }}>{stats.inspection_warning}</span>
            </div>
          </Card>
        </Col>

        <Col xs={24} sm={12} lg={6}>
          <Card hoverable onClick={() => navigate('/vehicles?insurance_state=EXPIRED')} style={{ borderLeft: '4px solid #fa8c16' }}>
            <Statistic
              title="Просрочена страховка"
              value={stats.insurance_expired}
              styles={{ content: { color: '#d46b08' } }}
              prefix={<SafetyCertificateOutlined style={{ color: '#fa8c16' }} />}
              suffix={<Text type="secondary" style={{ fontSize: 13 }}>авто</Text>}
            />
            <div style={{ marginTop: 8, fontSize: 12, color: '#8c8c8c' }}>
              Истекает (&lt;30 дн): <span style={{ color: '#faad14', fontWeight: 600 }}>{stats.insurance_warning}</span>
            </div>
          </Card>
        </Col>

        <Col xs={24} sm={12} lg={6}>
          <Card hoverable onClick={() => navigate('/fines?unpaid=true')} style={{ borderLeft: '4px solid #722ed1' }}>
            <Statistic
              title="Неоплаченные штрафы"
              value={stats.unpaid_fines}
              styles={{ content: { color: stats.unpaid_fines > 0 ? '#cf1322' : '#52c41a' } }}
              prefix={<DollarOutlined style={{ color: '#722ed1' }} />}
              suffix={<Text type="secondary" style={{ fontSize: 13 }}>протоколов</Text>}
            />
            <div style={{ marginTop: 8, fontSize: 12, color: '#8c8c8c' }}>
              <TeamOutlined /> Водителей: <b>{stats.active_drivers}</b> | ПЛ на руках: <b>{stats.active_waybills}</b>
            </div>
          </Card>
        </Col>
      </Row>

      {/* Critical Lists */}
      <Row gutter={[16, 16]} style={{ marginTop: 20 }}>
        <Col xs={24} lg={14}>
          <Card
            title={
              <Space>
                <WarningOutlined style={{ color: '#faad14' }} />
                <span>Срочный контроль: Страховки и Техосмотры</span>
              </Space>
            }
            extra={<Button type="link" onClick={() => navigate('/vehicles')}>Все автомобили</Button>}
          >
            <Table
              dataSource={urgentVehicles}
              rowKey="id"
              pagination={false}
              size="small"
              scroll={{ x: 'max-content' }}
              rowClassName={() => 'clickable-row'}
              onRow={(r) => ({
                onClick: () =>
                  navigate(
                    r.inspection_state === 'EXPIRED'
                      ? '/vehicles?inspection_state=EXPIRED'
                      : r.insurance_state === 'EXPIRED'
                        ? '/vehicles?insurance_state=EXPIRED'
                        : '/vehicles'
                  ),
              })}
              columns={[
                {
                  title: 'Гос. номер',
                  dataIndex: 'plate_display',
                  render: (text) => <Text strong>{text}</Text>,
                },
                {
                  title: 'Марка',
                  dataIndex: 'brand_model',
                },
                {
                  title: 'Водитель',
                  dataIndex: 'current_driver_name',
                  render: (t) => t || <Text type="secondary">Не назначен</Text>,
                },
                {
                  title: 'Техосмотр',
                  dataIndex: 'inspection_expiry',
                  render: (val, r) => {
                    if (!val) return <Tag>Нет данных</Tag>;
                    if (r.inspection_state === 'EXPIRED') return <Tag color="error">Просрочен на {Math.abs(r.days_to_inspection || 0)} дн.</Tag>;
                    if (r.inspection_state === 'WARNING') return <Tag color="warning">{r.days_to_inspection} дн.</Tag>;
                    return <Tag color="success">до {formatDate(val)}</Tag>;
                  }
                },
                {
                  title: 'Страховка',
                  dataIndex: 'insurance_expiry',
                  render: (val, r) => {
                    if (!val) return <Tag>Нет данных</Tag>;
                    if (r.insurance_state === 'EXPIRED') return <Tag color="error">Просрочена на {Math.abs(r.days_to_insurance || 0)} дн.</Tag>;
                    if (r.insurance_state === 'WARNING') return <Tag color="warning">{r.days_to_insurance} дн.</Tag>;
                    return <Tag color="success">до {formatDate(val)}</Tag>;
                  }
                },
              ]}
            />
          </Card>
        </Col>

        <Col xs={24} lg={10}>
          <Card
            title={
              <Space>
                <DollarOutlined style={{ color: '#f5222d' }} />
                <span>Штрафы, требующие внимания</span>
              </Space>
            }
            extra={<Button type="link" onClick={() => navigate('/fines')}>Реестр штрафов</Button>}
          >
            <Table
              dataSource={unpaidFines}
              rowKey="id"
              pagination={false}
              size="small"
              scroll={{ x: 'max-content' }}
              rowClassName={() => 'clickable-row'}
              onRow={(r) => ({
                onClick: () => navigate(`/fines?status=${r.status}`),
              })}
              columns={[
                {
                  title: 'Гос. номер',
                  dataIndex: 'plate_number',
                  render: (t) => <Tag color="blue">{t}</Tag>,
                },
                {
                  title: '№ Протокола',
                  dataIndex: 'notice_number',
                  render: (t) => <Text style={{ fontSize: 12 }}>{t}</Text>
                },
                {
                  title: 'Водитель',
                  dataIndex: 'driver_name',
                  render: (t) => t || <Text type="secondary">Не определен</Text>
                },
                {
                  title: 'Статус',
                  dataIndex: 'status',
                  render: (st, r) => {
                    if (r.in_official_memo) return <Tag color="magenta">В служебке СБ</Tag>;
                    if (st === 'REFUSED') return <Tag color="error">Отказ оплаты</Tag>;
                    if (st === 'NOTIFIED') return <Tag color="warning">Оповещен</Tag>;
                    return <Tag color="orange">Новый</Tag>;
                  }
                }
              ]}
            />
          </Card>
        </Col>
      </Row>
    </div>
  );
};
