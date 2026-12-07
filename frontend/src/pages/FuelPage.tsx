import React, { useEffect, useState, useCallback } from 'react';
import {
  Table, Card, Button, Input, Select, Tag, Space, Modal, Form,
  Row, Col, DatePicker, message, Typography, Popconfirm, Tooltip, Alert, InputNumber
} from 'antd';
import {
  PlusOutlined, DeleteOutlined, EditOutlined, CarOutlined, UploadOutlined, SearchOutlined
} from '@ant-design/icons';
import dayjs from 'dayjs';
import { apiClient } from '../api/client';
import { FuelLog, Vehicle, Driver } from '../types';
import { useAuth } from '../context/AuthContext';
import { ExcelImportModal } from '../components/ExcelImportModal';
import { formatNumber } from '../utils/formatters';

const { Title, Text } = Typography;
const { Option } = Select;

export const FuelPage: React.FC = () => {
  const [logs, setLogs] = useState<FuelLog[]>([]);
  const [vehicles, setVehicles] = useState<Vehicle[]>([]);
  const [drivers, setDrivers] = useState<Driver[]>([]);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [selectedVehicle, setSelectedVehicle] = useState<number | undefined>();
  const [searchQuery, setSearchQuery] = useState('');

  // Modal
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [isImportOpen, setIsImportOpen] = useState(false);
  const [editingFuel, setEditingFuel] = useState<FuelLog | null>(null);
  const [form] = Form.useForm();
  const { hasRole } = useAuth();

  const watchedRate = Form.useWatch('consumption_rate', form);
  const watchedDistance = Form.useWatch('distance_traveled', form);
  const watchedActual = Form.useWatch('actual_liters', form);

  const previewRate = Number(watchedRate) || 0;
  const previewDistance = Number(watchedDistance) || 0;
  const previewActual = Number(watchedActual) || 0;
  const previewCalculated = previewRate > 0 && previewDistance > 0
    ? Number(((previewDistance * previewRate) / 100).toFixed(2))
    : 0;
  const previewDeviation = Number((previewActual - previewCalculated).toFixed(2));

  const loadReferences = useCallback(async () => {
    try {
      const [vList, dList] = await Promise.all([
        apiClient.getVehicles(),
        apiClient.getDrivers(),
      ]);
      setVehicles(vList);
      setDrivers(dList);
    } catch {
      message.error('Ошибка загрузки справочников');
    }
  }, []);

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const fList = await apiClient.getFuelLogs({
        vehicle_id: selectedVehicle,
        query: searchQuery.trim() || undefined,
      });
      setLogs(fList);
    } catch {
      message.error('Ошибка загрузки данных ГСМ');
    } finally {
      setLoading(false);
    }
  }, [selectedVehicle, searchQuery]);

  useEffect(() => {
    loadReferences();
  }, [loadReferences]);

  useEffect(() => {
    const timer = setTimeout(() => {
      loadData();
    }, searchQuery ? 300 : 0);
    return () => clearTimeout(timer);
  }, [loadData, searchQuery]);

  const handleOpenModal = (record?: FuelLog) => {
    form.resetFields();
    if (record) {
      setEditingFuel(record);
      form.setFieldsValue({
        ...record,
        period_date: dayjs(record.period_date),
      });
    } else {
      setEditingFuel(null);
      form.setFieldsValue({
        period_date: dayjs(),
        consumption_rate: 8.5,
        distance_traveled: 0,
        actual_liters: 0,
      });
    }
    setIsModalOpen(true);
  };

  const handleVehicleSelect = (vId: number) => {
    const v = vehicles.find((item) => item.id === vId);
    if (v) {
      const d = drivers.find((dr) => dr.full_name === v.current_driver_name);
      form.setFieldsValue({
        fuel_card_number: v.fuel_card_number || '',
        driver_id: d ? d.id : undefined,
      });
    }
  };

  const handleSave = async (values: any) => {
    setSaving(true);
    try {
      const payload = {
        ...values,
        consumption_rate: Number(values.consumption_rate) || 0,
        distance_traveled: Number(values.distance_traveled) || 0,
        actual_liters: Number(values.actual_liters) || 0,
        period_date: values.period_date.format('YYYY-MM-DD'),
      };
      if (editingFuel) {
        await apiClient.updateFuelLog(editingFuel.id, payload);
        message.success('Запись по ГСМ обновлена');
      } else {
        await apiClient.createFuelLog(payload);
        message.success('Запись по ГСМ сохранена');
      }
      setIsModalOpen(false);
      loadData();
    } catch (err: any) {
      message.error(err.response?.data?.detail || 'Ошибка сохранения');
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (id: number) => {
    try {
      await apiClient.deleteFuelLog(id);
      message.success('Запись удалена');
      loadData();
    } catch (err: any) {
      message.error(err.response?.data?.detail || 'Ошибка удаления записи');
    }
  };

  const columns = [
    {
      title: 'Дата',
      dataIndex: 'period_date',
      key: 'period_date',
      render: (d: string) => dayjs(d).format('DD.MM.YYYY'),
    },
    {
      title: 'Автомобиль',
      dataIndex: 'plate_number',
      key: 'plate_number',
      render: (t: string) => <Tag color="blue" icon={<CarOutlined />}>{t}</Tag>,
    },
    {
      title: 'Водитель',
      dataIndex: 'driver_name',
      key: 'driver_name',
      render: (t: string) => t || <Text type="secondary">—</Text>,
    },
    {
      title: 'Карта ГСМ',
      dataIndex: 'fuel_card_number',
      key: 'fuel_card_number',
      render: (c: string) => c ? <Tag color="cyan">№ {c}</Tag> : <Text type="secondary">—</Text>,
    },
    {
      title: 'Норма (л/100км)',
      dataIndex: 'consumption_rate',
      key: 'consumption_rate',
      render: (r: number) => `${r} л`,
    },
    {
      title: 'Пробег (км)',
      dataIndex: 'distance_traveled',
      key: 'distance_traveled',
      render: (d: number) => `${formatNumber(d)} км`,
    },
    {
      title: 'Расчет норма (л)',
      dataIndex: 'calculated_liters',
      key: 'calculated_liters',
      render: (l: number) => `${l} л`,
    },
    {
      title: 'Факт заправки (л)',
      dataIndex: 'actual_liters',
      key: 'actual_liters',
      render: (l: number) => <b>{l} л</b>,
    },
    {
      title: 'Отклонение (л)',
      dataIndex: 'deviation_liters',
      key: 'deviation_liters',
      render: (dev: number) => {
        if (dev > 0) return <Tag color="error">+{dev} л (перерасход)</Tag>;
        if (dev < 0) return <Tag color="success">{dev} л (экономия)</Tag>;
        return <Tag color="default">0 л</Tag>;
      },
    },
    {
      title: 'Примечания',
      dataIndex: 'notes',
      key: 'notes',
      render: (n: string) => n || <Text type="secondary">—</Text>,
    },
    {
      title: 'Действия',
      key: 'action',
      render: (_: any, r: FuelLog) => (
        <Space size="small">
          {hasRole(['admin', 'dispatcher']) && (
            <Tooltip title="Редактировать">
              <Button size="small" icon={<EditOutlined />} onClick={() => handleOpenModal(r)} />
            </Tooltip>
          )}
          {hasRole(['admin']) && (
            <Popconfirm title="Удалить запись?" onConfirm={() => handleDelete(r.id)} okText="Да" cancelText="Нет">
              <Tooltip title="Удалить">
                <Button size="small" danger icon={<DeleteOutlined />} />
              </Tooltip>
            </Popconfirm>
          )}
        </Space>
      ),
    },
  ];

  return (
    <div>
      <Card style={{ marginBottom: 16 }}>
        <div className="page-header-bar">
          <div>
            <Title level={4} style={{ margin: 0 }}>Учет расхода топлива и карт ГСМ</Title>
            <Text type="secondary">Контроль фактических заправок, расчетного расхода по пробегу и отклонений</Text>
          </div>
          <Space wrap>
            <Input
              placeholder="Поиск по авто, водителю, карте..."
              prefix={<SearchOutlined />}
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              allowClear
              style={{ width: 230 }}
            />
            <Select
              showSearch
              allowClear
              placeholder="Фильтр по автомобилю"
              optionFilterProp="children"
              value={selectedVehicle}
              onChange={setSelectedVehicle}
              style={{ width: 230 }}
            >
              {vehicles.map((v) => (
                <Option key={v.id} value={v.id}>
                  {v.plate_display} ({v.brand_model})
                </Option>
              ))}
            </Select>
            {(selectedVehicle || searchQuery) && (
              <Button onClick={() => { setSelectedVehicle(undefined); setSearchQuery(''); }}>Сбросить</Button>
            )}
            {hasRole(['admin', 'dispatcher']) && (
              <>
                <Button icon={<UploadOutlined />} onClick={() => setIsImportOpen(true)}>
                  Импорт Excel
                </Button>
                <Button type="primary" icon={<PlusOutlined />} onClick={() => handleOpenModal()}>
                  Внести заправку / расчет
                </Button>
              </>
            )}
          </Space>
        </div>
      </Card>

      <Card>
        <div style={{ marginBottom: 12, display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
          <Text strong>Записей ГСМ: {logs.length}</Text>
          <Space wrap>
            <Tag color="blue">Пробег: {formatNumber(logs.reduce((s, r) => s + (r.distance_traveled || 0), 0))} км</Tag>
            <Tag color="cyan">Залито: {logs.reduce((s, r) => s + (r.actual_liters || 0), 0).toFixed(1)} л</Tag>
          </Space>
        </div>
        <Table
          dataSource={logs}
          columns={columns}
          rowKey="id"
          loading={loading}
          scroll={{ x: 'max-content' }}
          pagination={{ pageSize: 20, showSizeChanger: true }}
        />
      </Card>

      {/* Modal */}
      <Modal
        title={editingFuel ? `Редактирование ГСМ: ${editingFuel.plate_number}` : 'Внесение данных по расходу топлива / заправке'}
        open={isModalOpen}
        onCancel={() => setIsModalOpen(false)}
        onOk={() => form.submit()}
        confirmLoading={saving}
        okText="Сохранить"
        cancelText="Отмена"
        width={620}
      >
        <Form form={form} layout="vertical" onFinish={handleSave}>
          <Row gutter={16}>
            <Col span={12}>
              <Form.Item name="vehicle_id" label="Автомобиль" rules={[{ required: true, message: 'Выберите автомобиль' }]}>
                <Select
                  showSearch
                  allowClear
                  placeholder="Выберите ТС"
                  optionFilterProp="children"
                  onChange={handleVehicleSelect}
                  disabled={Boolean(editingFuel)}
                >
                  {vehicles.map((v) => (
                    <Option key={v.id} value={v.id}>
                      {v.plate_display} ({v.brand_model}) - Карта: {v.fuel_card_number || 'нет'}
                    </Option>
                  ))}
                </Select>
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="driver_id" label="Водитель">
                <Select showSearch placeholder="Выберите водителя" optionFilterProp="children" allowClear>
                  {drivers.map((d) => (
                    <Option key={d.id} value={d.id}>
                      {d.full_name} ({d.position})
                    </Option>
                  ))}
                </Select>
              </Form.Item>
            </Col>
          </Row>

          <Row gutter={16}>
            <Col span={12}>
              <Form.Item name="period_date" label="Дата" rules={[{ required: true }]}>
                <DatePicker format="DD.MM.YYYY" style={{ width: '100%' }} />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="fuel_card_number" label="Номер карты ГСМ">
                <Input placeholder="96378" />
              </Form.Item>
            </Col>
          </Row>

          <Row gutter={16}>
            <Col span={8}>
              <Form.Item name="consumption_rate" label="Норма л/100км" rules={[{ required: true }]}>
                <InputNumber min={0} step={0.1} style={{ width: '100%' }} />
              </Form.Item>
            </Col>
            <Col span={8}>
              <Form.Item name="distance_traveled" label="Пробег (км)" rules={[{ required: true }]}>
                <InputNumber min={0} style={{ width: '100%' }} />
              </Form.Item>
            </Col>
            <Col span={8}>
              <Form.Item name="actual_liters" label="Факт залито (л)" rules={[{ required: true }]}>
                <InputNumber min={0} step={0.1} style={{ width: '100%' }} />
              </Form.Item>
            </Col>
          </Row>

          <Alert
            type={previewDeviation > 0 ? 'warning' : 'info'}
            showIcon
            style={{ marginBottom: 16 }}
            title={`Предварительный расчет: по норме ${previewCalculated} л | отклонение ${previewDeviation > 0 ? `+${previewDeviation}` : previewDeviation} л (${previewDeviation > 0 ? 'перерасход' : previewDeviation < 0 ? 'экономия' : 'в норме'})`}
          />

          <Form.Item name="notes" label="Примечание">
            <Input placeholder="Отклонение рассчитывается автоматически при сохранении..." />
          </Form.Item>
        </Form>
      </Modal>

      <ExcelImportModal
        open={isImportOpen}
        entity="fuel"
        onClose={() => setIsImportOpen(false)}
        onSuccess={loadData}
      />
    </div>
  );
};
