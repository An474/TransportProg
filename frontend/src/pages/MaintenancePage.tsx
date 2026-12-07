import React, { useEffect, useState, useCallback } from 'react';
import {
  Table, Card, Button, Input, Select, Tag, Space, Modal, Form,
  Row, Col, DatePicker, message, Typography, Tooltip, Popconfirm, InputNumber
} from 'antd';
import {
  PlusOutlined, SearchOutlined, EditOutlined, CheckCircleOutlined, CarOutlined, DownloadOutlined, UploadOutlined, DeleteOutlined
} from '@ant-design/icons';
import dayjs from 'dayjs';
import { apiClient } from '../api/client';
import { MaintenanceRecord, Vehicle } from '../types';
import { useAuth } from '../context/AuthContext';
import { ExcelImportModal } from '../components/ExcelImportModal';
import { formatCurrency, formatNumber } from '../utils/formatters';

const { Text } = Typography;
const { Option } = Select;

export const MaintenancePage: React.FC = () => {
  const [records, setRecords] = useState<MaintenanceRecord[]>([]);
  const [vehicles, setVehicles] = useState<Vehicle[]>([]);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [exporting, setExporting] = useState(false);

  // Filters
  const [searchQuery, setSearchQuery] = useState('');
  const [selectedType, setSelectedType] = useState<string | undefined>();
  const [selectedStatus, setSelectedStatus] = useState<string | undefined>();

  // Modal
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [isImportOpen, setIsImportOpen] = useState(false);
  const [editingRecord, setEditingRecord] = useState<MaintenanceRecord | null>(null);

  const [form] = Form.useForm();
  const { hasRole } = useAuth();

  const loadReferences = useCallback(async () => {
    try {
      const vList = await apiClient.getVehicles();
      setVehicles(vList);
    } catch {
      message.error('Ошибка загрузки списка автомобилей');
    }
  }, []);

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const mList = await apiClient.getMaintenance({
        query: searchQuery,
        service_type: selectedType,
        status: selectedStatus,
      });
      setRecords(mList);
    } catch {
      message.error('Ошибка загрузки записей ТО и ремонтов');
    } finally {
      setLoading(false);
    }
  }, [searchQuery, selectedType, selectedStatus]);

  useEffect(() => {
    loadReferences();
  }, [loadReferences]);

  useEffect(() => {
    const timer = setTimeout(() => {
      loadData();
    }, searchQuery ? 300 : 0);
    return () => clearTimeout(timer);
  }, [loadData, searchQuery]);

  const hasActiveFilters = Boolean(searchQuery || selectedType || selectedStatus);

  const handleResetFilters = () => {
    setSearchQuery('');
    setSelectedType(undefined);
    setSelectedStatus(undefined);
  };

  const handleExport = async () => {
    setExporting(true);
    try {
      await apiClient.downloadFile(
        '/reports/export/maintenance',
        `Maintenance_Registry_${dayjs().format('YYYYMMDD')}.xlsx`,
        {
          query: searchQuery,
          service_type: selectedType,
          status: selectedStatus,
        }
      );
      message.success('Реестр ТО и ремонтов успешно выгружен в Excel');
    } catch {
      message.error('Ошибка выгрузки файла');
    } finally {
      setExporting(false);
    }
  };

  const handleOpenModal = (r?: MaintenanceRecord) => {
    form.resetFields();
    if (r) {
      setEditingRecord(r);
      form.setFieldsValue({
        ...r,
        request_date: dayjs(r.request_date),
        appointment_date: r.appointment_date ? dayjs(r.appointment_date) : null,
        completion_date: r.completion_date ? dayjs(r.completion_date) : null,
      });
    } else {
      setEditingRecord(null);
      form.setFieldsValue({
        request_date: dayjs(),
        service_type: 'SCHEDULED_TO',
        status: 'REQUESTED',
        contractor: 'СТО Хабаров',
      });
    }
    setIsModalOpen(true);
  };

  const handleVehicleSelect = (vId: number) => {
    const v = vehicles.find((item) => item.id === vId);
    if (v && !editingRecord && v.current_mileage > 0) {
      form.setFieldsValue({ mileage_at_service: v.current_mileage });
    }
  };

  const handleSave = async (values: any) => {
    setSaving(true);
    try {
      const payload = {
        ...values,
        request_date: values.request_date.format('YYYY-MM-DD'),
        appointment_date: values.appointment_date ? values.appointment_date.format('YYYY-MM-DD') : null,
        completion_date: values.completion_date ? values.completion_date.format('YYYY-MM-DD') : null,
      };

      if (editingRecord) {
        await apiClient.updateMaintenance(editingRecord.id, payload);
        message.success('Запись обновлена');
      } else {
        await apiClient.createMaintenance(payload);
        message.success('Заявка на ТО/ремонт зарегистрирована');
      }
      setIsModalOpen(false);
      loadData();
    } catch (err: any) {
      message.error(err.response?.data?.detail || 'Ошибка сохранения');
    } finally {
      setSaving(false);
    }
  };

  const handleComplete = async (r: MaintenanceRecord) => {
    try {
      await apiClient.updateMaintenance(r.id, {
        status: 'COMPLETED',
        completion_date: dayjs().format('YYYY-MM-DD')
      });
      message.success('Ремонт завершен, статус автомобиля восстановлен');
      loadData();
    } catch (err: any) {
      message.error(err.response?.data?.detail || 'Ошибка завершения записи ТО');
    }
  };

  const handleDelete = async (id: number) => {
    try {
      await apiClient.deleteMaintenance(id);
      message.success('Запись ТО/ремонта удалена');
      loadData();
    } catch (err: any) {
      message.error(err.response?.data?.detail || 'Ошибка удаления');
    }
  };

  const serviceTypeMap: Record<string, { label: string; color: string }> = {
    SCHEDULED_TO: { label: 'Плановое ТО', color: 'blue' },
    BODY_DAMAGE: { label: 'Кузовной дефект', color: 'volcano' },
    TOW_TRUCK: { label: 'Эвакуатор', color: 'purple' },
    WINDSHIELD: { label: 'Лобовое стекло', color: 'cyan' },
    WHEEL_ALIGNMENT: { label: 'Геометрия колес', color: 'geekblue' },
    REPAIR: { label: 'Слесарный ремонт', color: 'orange' },
    OTHER: { label: 'Прочее', color: 'default' },
  };

  const columns = [
    {
      title: 'Автомобиль',
      dataIndex: 'plate_number',
      key: 'plate_number',
      render: (t: string) => <Tag color="blue" icon={<CarOutlined />}>{t}</Tag>,
    },
    {
      title: 'Вид работ',
      dataIndex: 'service_type',
      key: 'service_type',
      render: (type: string) => {
        const item = serviceTypeMap[type] || { label: type, color: 'default' };
        return <Tag color={item.color}>{item.label}</Tag>;
      },
    },
    {
      title: 'Описание / Причина',
      dataIndex: 'description',
      key: 'description',
      render: (d: string) => <Text strong>{d}</Text>,
    },
    {
      title: 'Дата заявки',
      dataIndex: 'request_date',
      key: 'request_date',
      render: (d: string) => dayjs(d).format('DD.MM.YYYY'),
    },
    {
      title: 'Запись на',
      dataIndex: 'appointment_date',
      key: 'appointment_date',
      render: (d: string) => d ? dayjs(d).format('DD.MM.YYYY') : <Text type="secondary">—</Text>,
    },
    {
      title: 'Пробег (км)',
      dataIndex: 'mileage_at_service',
      key: 'mileage_at_service',
      render: (m: number) => m > 0 ? `${formatNumber(m)} км` : <Text type="secondary">—</Text>,
    },
    {
      title: 'Подрядчик / СТО',
      dataIndex: 'contractor',
      key: 'contractor',
      render: (c: string) => c || <Text type="secondary">—</Text>,
    },
    {
      title: 'Документ',
      dataIndex: 'document_number',
      key: 'document_number',
      render: (doc: string) => doc ? <Tag>{doc}</Tag> : <Text type="secondary">—</Text>,
    },
    {
      title: 'Стоимость',
      dataIndex: 'cost',
      key: 'cost',
      render: (cost: number) => cost > 0 ? <Text strong>{formatCurrency(cost)}</Text> : <Text type="secondary">—</Text>,
    },
    {
      title: 'Статус',
      dataIndex: 'status',
      key: 'status',
      render: (st: string) => {
        const map: Record<string, { label: string; color: string }> = {
          REQUESTED: { label: 'Заявка', color: 'orange' },
          SCHEDULED: { label: 'Записан', color: 'blue' },
          IN_PROGRESS: { label: 'В ремонте', color: 'red' },
          COMPLETED: { label: 'Завершено', color: 'green' },
          CANCELLED: { label: 'Отменено', color: 'default' },
        };
        const item = map[st] || { label: st, color: 'default' };
        return <Tag color={item.color}>{item.label}</Tag>;
      },
    },
    {
      title: 'Действия',
      key: 'actions',
      render: (_: any, r: MaintenanceRecord) => (
        <Space size="small">
          {hasRole(['admin', 'dispatcher']) && (
            <>
              <Tooltip title="Редактировать">
                <Button size="small" icon={<EditOutlined />} onClick={() => handleOpenModal(r)} />
              </Tooltip>
              {r.status !== 'COMPLETED' && r.status !== 'CANCELLED' && (
                <Popconfirm
                  title="Завершить ремонт и вернуть авто в строй?"
                  onConfirm={() => handleComplete(r)}
                  okText="Да"
                  cancelText="Нет"
                >
                  <Button size="small" type="primary" icon={<CheckCircleOutlined />}>
                    Готово
                  </Button>
                </Popconfirm>
              )}
            </>
          )}
          {hasRole(['admin']) && (
            <Popconfirm
              title="Удалить запись ТО/ремонта?"
              onConfirm={() => handleDelete(r.id)}
              okText="Удалить"
              cancelText="Отмена"
            >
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
        <Row gutter={[12, 12]} align="middle">
          <Col xs={24} sm={10} md={8}>
            <Input
              placeholder="Поиск по авто, описанию, СТО, ЕРП..."
              prefix={<SearchOutlined />}
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              onPressEnter={loadData}
              allowClear
            />
          </Col>
          <Col xs={12} sm={6} md={5}>
            <Select
              placeholder="Вид обслуживания"
              style={{ width: '100%' }}
              allowClear
              value={selectedType}
              onChange={setSelectedType}
            >
              <Option value="SCHEDULED_TO">Плановое ТО</Option>
              <Option value="TOW_TRUCK">Эвакуатор</Option>
              <Option value="REPAIR">Ремонт</Option>
              <Option value="WINDSHIELD">Замена лобового</Option>
              <Option value="WHEEL_ALIGNMENT">Геометрия</Option>
              <Option value="BODY_DAMAGE">Кузовной дефект</Option>
              <Option value="OTHER">Прочее</Option>
            </Select>
          </Col>
          <Col xs={12} sm={6} md={4}>
            <Select
              placeholder="Статус"
              style={{ width: '100%' }}
              allowClear
              value={selectedStatus}
              onChange={setSelectedStatus}
            >
              <Option value="REQUESTED">Заявка</Option>
              <Option value="SCHEDULED">Записан</Option>
              <Option value="IN_PROGRESS">В ремонте</Option>
              <Option value="COMPLETED">Завершено</Option>
              <Option value="CANCELLED">Отменено</Option>
            </Select>
          </Col>
          <Col xs={24} sm={24} md={7} style={{ textAlign: 'right' }}>
            <Space wrap>
              {hasActiveFilters && (
                <Button onClick={handleResetFilters}>Сбросить</Button>
              )}
              <Button icon={<DownloadOutlined />} loading={exporting} onClick={handleExport}>
                Выгрузить в Excel
              </Button>
              {hasRole(['admin', 'dispatcher']) && (
                <>
                  <Button icon={<UploadOutlined />} onClick={() => setIsImportOpen(true)}>
                    Импорт Excel
                  </Button>
                  <Button icon={<PlusOutlined />} type="primary" onClick={() => handleOpenModal()}>
                    Заявка на ТО / Ремонт
                  </Button>
                </>
              )}
            </Space>
          </Col>
        </Row>
      </Card>

      <Card>
        <div style={{ marginBottom: 12, display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
          <Text strong>Записей в выборке: {records.length}</Text>
          <Text type="secondary">
            Общая сумма по выборке: <b>{formatCurrency(records.reduce((acc, r) => acc + (r.cost || 0), 0))}</b>
          </Text>
        </div>
        <Table
          dataSource={records}
          columns={columns}
          rowKey="id"
          loading={loading}
          scroll={{ x: 'max-content' }}
          pagination={{ pageSize: 20, showSizeChanger: true }}
        />
      </Card>

      {/* Modal */}
      <Modal
        title={editingRecord ? 'Редактирование записи ТО / Ремонта' : 'Заявка на ТО / Ремонт / Эвакуацию'}
        open={isModalOpen}
        onCancel={() => setIsModalOpen(false)}
        onOk={() => form.submit()}
        confirmLoading={saving}
        okText="Сохранить"
        cancelText="Отмена"
        width={650}
      >
        <Form form={form} layout="vertical" onFinish={handleSave}>
          <Row gutter={16}>
            <Col span={12}>
              <Form.Item name="vehicle_id" label="Автомобиль" rules={[{ required: true, message: 'Выберите автомобиль' }]}>
                <Select showSearch allowClear placeholder="Выберите ТС" optionFilterProp="children" onChange={handleVehicleSelect}>
                  {vehicles.map((v) => (
                    <Option key={v.id} value={v.id}>
                      {v.plate_display} ({v.brand_model})
                    </Option>
                  ))}
                </Select>
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="service_type" label="Вид работ" rules={[{ required: true }]}>
                <Select>
                  <Option value="SCHEDULED_TO">Плановое ТО (замена масла, фильтра)</Option>
                  <Option value="TOW_TRUCK">Эвакуатор</Option>
                  <Option value="REPAIR">Слесарный ремонт (сцепление, ходовая...)</Option>
                  <Option value="WINDSHIELD">Замена лобового стекла</Option>
                  <Option value="WHEEL_ALIGNMENT">Геометрия колес (развал-схождение)</Option>
                  <Option value="BODY_DAMAGE">Кузовное повреждение / дефект</Option>
                  <Option value="OTHER">Прочее</Option>
                </Select>
              </Form.Item>
            </Col>
          </Row>

          <Form.Item name="description" label="Описание работ / Неисправность" rules={[{ required: true, message: 'Укажите описание' }]}>
            <Input placeholder="Замена масла, лопнул патрубок, замена колодок..." />
          </Form.Item>

          <Row gutter={16}>
            <Col span={12}>
              <Form.Item name="request_date" label="Дата запроса" rules={[{ required: true }]}>
                <DatePicker format="DD.MM.YYYY" style={{ width: '100%' }} />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="appointment_date" label="Дата записи на СТО">
                <DatePicker format="DD.MM.YYYY" style={{ width: '100%' }} />
              </Form.Item>
            </Col>
          </Row>

          <Row gutter={16}>
            <Col span={8}>
              <Form.Item name="mileage_at_service" label="Пробег ТС (км)">
                <InputNumber min={0} placeholder="27317" style={{ width: '100%' }} />
              </Form.Item>
            </Col>
            <Col span={8}>
              <Form.Item name="contractor" label="Подрядчик / СТО">
                <Input placeholder="СТО Хабаров, ИП Мухраев..." />
              </Form.Item>
            </Col>
            <Col span={8}>
              <Form.Item name="status" label="Статус">
                <Select>
                  <Option value="REQUESTED">Заявка</Option>
                  <Option value="SCHEDULED">Записан</Option>
                  <Option value="IN_PROGRESS">В ремонте</Option>
                  <Option value="COMPLETED">Завершено</Option>
                  <Option value="CANCELLED">Отменено</Option>
                </Select>
              </Form.Item>
            </Col>
          </Row>

          <Row gutter={16}>
            <Col span={12}>
              <Form.Item name="document_number" label="Номер документа (ЕРП / Договор / Акт)">
                <Input placeholder="ЕРП №5700, Акт №1..." />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="cost" label="Стоимость работ (₸)">
                <InputNumber min={0} placeholder="0" style={{ width: '100%' }} />
              </Form.Item>
            </Col>
          </Row>

          <Form.Item name="notes" label="Примечания">
            <Input.TextArea rows={2} placeholder="Приемщик, комментарии..." />
          </Form.Item>
        </Form>
      </Modal>

      <ExcelImportModal
        open={isImportOpen}
        entity="maintenance"
        onClose={() => setIsImportOpen(false)}
        onSuccess={loadData}
      />
    </div>
  );
};
