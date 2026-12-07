import React, { useEffect, useState, useCallback } from 'react';
import {
  Table, Card, Button, Input, Select, Tag, Space, Modal, Form,
  Row, Col, DatePicker, message, Typography, Tooltip, Drawer, Tabs, Descriptions, Popconfirm, Alert, Divider, Checkbox, InputNumber
} from 'antd';
import {
  PlusOutlined, SearchOutlined, DownloadOutlined, UploadOutlined,
  EditOutlined, DeleteOutlined, InfoCircleOutlined, SwapOutlined, EyeOutlined
} from '@ant-design/icons';
import { useSearchParams } from 'react-router-dom';
import dayjs from 'dayjs';
import { apiClient } from '../api/client';
import { Vehicle, Company, Department, Driver } from '../types';
import { useAuth } from '../context/AuthContext';
import { DocumentLinkInput, openDocumentUrl } from '../components/DocumentLinkField';
import { ExcelImportModal } from '../components/ExcelImportModal';
import {
  ASSIGNMENT_TYPE_META,
  FINE_STATUS_META,
  MAINTENANCE_STATUS_META,
  MAINTENANCE_TYPE_META,
  VEHICLE_STATUS_META,
  formatCurrency,
  formatDate,
  formatNumber,
  getEnumMeta,
} from '../utils/formatters';

const { Text } = Typography;
const { Option } = Select;

export const VehiclesPage: React.FC = () => {
  const [searchParams, setSearchParams] = useSearchParams();
  const [vehicles, setVehicles] = useState<Vehicle[]>([]);
  const [companies, setCompanies] = useState<Company[]>([]);
  const [departments, setDepartments] = useState<Department[]>([]);
  const [drivers, setDrivers] = useState<Driver[]>([]);
  const [loading, setLoading] = useState(false);

  // Filters (initialized from URL query params for Dashboard card navigation)
  const [searchQuery, setSearchQuery] = useState('');
  const [selectedCompany, setSelectedCompany] = useState<number | undefined>();
  const [selectedDept, setSelectedDept] = useState<number | undefined>();
  const [selectedStatus, setSelectedStatus] = useState<string | undefined>(
    () => searchParams.get('status') || undefined
  );
  const [selectedInsState, setSelectedInsState] = useState<string | undefined>(
    () => searchParams.get('insurance_state') || undefined
  );
  const [selectedInspState, setSelectedInspState] = useState<string | undefined>(
    () => searchParams.get('inspection_state') || undefined
  );

  // Modals & Details
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [isImportOpen, setIsImportOpen] = useState(false);
  const [editingVehicle, setEditingVehicle] = useState<Vehicle | null>(null);
  const [drawerVehicleId, setDrawerVehicleId] = useState<number | null>(null);
  const [vehicleHistory, setVehicleHistory] = useState<any | null>(null);
  const [historyLoading, setHistoryLoading] = useState(false);

  // Quick assignment modal
  const [isAssignModalOpen, setIsAssignModalOpen] = useState(false);
  const [assignTargetVehicle, setAssignTargetVehicle] = useState<Vehicle | null>(null);
  const [exporting, setExporting] = useState(false);
  const [saving, setSaving] = useState(false);

  const [form] = Form.useForm();
  const [assignForm] = Form.useForm();
  const { hasRole } = useAuth();

  const loadReferences = useCallback(async () => {
    try {
      const [cList, dList, drList] = await Promise.all([
        apiClient.getCompanies(),
        apiClient.getDepartments(),
        apiClient.getDrivers(),
      ]);
      setCompanies(cList);
      setDepartments(dList);
      setDrivers(drList);
    } catch {
      message.error('Ошибка загрузки справочников');
    }
  }, []);

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const vList = await apiClient.getVehicles({
        query: searchQuery,
        company_id: selectedCompany,
        department_id: selectedDept,
        status: selectedStatus,
        insurance_state: selectedInsState,
        inspection_state: selectedInspState,
      });
      setVehicles(vList);
    } catch {
      message.error('Ошибка загрузки данных автопарка');
    } finally {
      setLoading(false);
    }
  }, [searchQuery, selectedCompany, selectedDept, selectedStatus, selectedInsState, selectedInspState]);

  useEffect(() => {
    loadReferences();
  }, [loadReferences]);

  useEffect(() => {
    const timer = setTimeout(() => {
      loadData();
    }, searchQuery ? 300 : 0);
    return () => clearTimeout(timer);
  }, [loadData, searchQuery]);

  const hasActiveFilters = Boolean(
    searchQuery || selectedCompany || selectedDept || selectedStatus || selectedInsState || selectedInspState
  );

  const handleResetFilters = () => {
    setSearchQuery('');
    setSelectedCompany(undefined);
    setSelectedDept(undefined);
    setSelectedStatus(undefined);
    setSelectedInsState(undefined);
    setSelectedInspState(undefined);
    setSearchParams({});
  };

  const handleExport = async () => {
    setExporting(true);
    try {
      await apiClient.downloadFile('/reports/export/vehicles', `Vehicles_Registry_${dayjs().format('YYYYMMDD')}.xlsx`);
      message.success('Реестр автопарка успешно выгружен в Excel');
    } catch {
      message.error('Ошибка выгрузки файла');
    } finally {
      setExporting(false);
    }
  };

  const handleOpenModal = (v?: Vehicle) => {
    form.resetFields();
    if (v) {
      setEditingVehicle(v);
      form.setFieldsValue({
        ...v,
        insurance_expiry: v.insurance_expiry ? dayjs(v.insurance_expiry) : null,
        inspection_expiry: v.inspection_expiry ? dayjs(v.inspection_expiry) : null,
        tech_passport_date: v.tech_passport_date ? dayjs(v.tech_passport_date) : null,
      });
    } else {
      setEditingVehicle(null);
      form.setFieldsValue({
        status: 'ACTIVE',
        fuel_type: 'АИ-92',
        inspection_interval_months: 12,
        has_gps: false,
        has_branding: false,
      });
    }
    setIsModalOpen(true);
  };

  const handleSaveVehicle = async (values: any) => {
    setSaving(true);
    try {
      const payload = {
        ...values,
        insurance_expiry: values.insurance_expiry ? values.insurance_expiry.format('YYYY-MM-DD') : null,
        inspection_expiry: values.inspection_expiry ? values.inspection_expiry.format('YYYY-MM-DD') : null,
        tech_passport_date: values.tech_passport_date ? values.tech_passport_date.format('YYYY-MM-DD') : null,
      };

      if (editingVehicle) {
        await apiClient.updateVehicle(editingVehicle.id, payload);
        message.success('Данные автомобиля успешно обновлены');
      } else {
        await apiClient.createVehicle(payload);
        message.success('Автомобиль успешно добавлен в базу');
      }
      setIsModalOpen(false);
      loadData();
    } catch (err: any) {
      message.error(err.response?.data?.detail || 'Ошибка сохранения');
    } finally {
      setSaving(false);
    }
  };

  const handleDeleteVehicle = async (id: number) => {
    try {
      await apiClient.deleteVehicle(id);
      message.success('Автомобиль удален');
      loadData();
    } catch (err: any) {
      message.error(err.response?.data?.detail || 'Ошибка удаления');
    }
  };

  const handleOpenDrawer = async (vehicleId: number) => {
    setDrawerVehicleId(vehicleId);
    setVehicleHistory(null);
    setHistoryLoading(true);
    try {
      const data = await apiClient.getVehicleHistory(vehicleId);
      setVehicleHistory(data);
    } catch {
      message.error('Ошибка загрузки карточки ТС');
    } finally {
      setHistoryLoading(false);
    }
  };

  const handleOpenAssignModal = (v: Vehicle) => {
    setAssignTargetVehicle(v);
    assignForm.resetFields();
    assignForm.setFieldsValue({
      vehicle_id: v.id,
      assignment_type: 'PRIMARY',
      start_date: dayjs(),
      reason: 'Плановое закрепление'
    });
    setIsAssignModalOpen(true);
  };

  const handleSaveAssignment = async (values: any) => {
    setSaving(true);
    try {
      await apiClient.createAssignment({
        ...values,
        start_date: values.start_date ? values.start_date.format('YYYY-MM-DD') : dayjs().format('YYYY-MM-DD'),
        end_date: values.end_date ? values.end_date.format('YYYY-MM-DD') : null,
      });
      message.success('Пересадка успешно зафиксирована');
      setIsAssignModalOpen(false);
      loadData();
      if (drawerVehicleId !== null && drawerVehicleId === values.vehicle_id) {
        handleOpenDrawer(drawerVehicleId);
      }
    } catch (err: any) {
      message.error(err.response?.data?.detail || 'Ошибка фиксации пересадки');
    } finally {
      setSaving(false);
    }
  };

  const columns = [
    {
      title: 'Гос. номер',
      dataIndex: 'plate_display',
      key: 'plate_display',
      fixed: 'left' as const,
      width: 130,
      render: (text: string, r: Vehicle) => (
        <a onClick={() => handleOpenDrawer(r.id)} style={{ fontWeight: 600, color: '#1677ff' }}>
          {text}
        </a>
      ),
    },
    {
      title: 'Марка / Модель',
      dataIndex: 'brand_model',
      key: 'brand_model',
      width: 170,
    },
    {
      title: 'Компания',
      dataIndex: 'company_name',
      key: 'company_name',
      width: 160,
      render: (t: string) => t || <Text type="secondary">—</Text>,
    },
    {
      title: 'Подразделение',
      dataIndex: 'department_name',
      key: 'department_name',
      width: 150,
      render: (t: string) => t || <Text type="secondary">—</Text>,
    },
    {
      title: 'Закрепленный водитель',
      key: 'driver',
      width: 220,
      render: (_: any, r: Vehicle) => (
        <div>
          {r.current_driver_name ? (
            <div>
              <Text strong style={{ fontSize: 13 }}>{r.current_driver_name}</Text>
              {r.current_driver_phone && (
                <div style={{ fontSize: 11, color: '#8c8c8c' }}>{r.current_driver_phone}</div>
              )}
            </div>
          ) : (
            <Tag color="default">Не закреплен</Tag>
          )}
        </div>
      ),
    },
    {
      title: 'Страховка (ОГПО)',
      key: 'insurance',
      width: 140,
      render: (_: any, r: Vehicle) => {
        if (!r.insurance_expiry) return <Tag>Нет даты</Tag>;
        if (r.insurance_state === 'EXPIRED') {
          return <Tag color="error">Истекла ({r.days_to_insurance} дн)</Tag>;
        }
        if (r.insurance_state === 'WARNING') {
          return <Tag color="warning">Осталось {r.days_to_insurance} дн</Tag>;
        }
        return <Tag color="success">до {dayjs(r.insurance_expiry).format('DD.MM.YY')}</Tag>;
      },
    },
    {
      title: 'Техосмотр',
      key: 'inspection',
      width: 140,
      render: (_: any, r: Vehicle) => {
        if (!r.inspection_expiry) return <Tag>Нет даты</Tag>;
        if (r.inspection_state === 'EXPIRED') {
          return <Tag color="error">Истек ({r.days_to_inspection} дн)</Tag>;
        }
        if (r.inspection_state === 'WARNING') {
          return <Tag color="warning">Осталось {r.days_to_inspection} дн</Tag>;
        }
        return <Tag color="success">до {dayjs(r.inspection_expiry).format('DD.MM.YY')}</Tag>;
      },
    },
    {
      title: 'Статус',
      dataIndex: 'status',
      key: 'status',
      width: 110,
      render: (st: string) => {
        const map: Record<string, { label: string; color: string }> = {
          ACTIVE: { label: 'В строю', color: 'green' },
          REPAIR: { label: 'В ремонте', color: 'orange' },
          RESERVE: { label: 'Резерв', color: 'blue' },
          WRITE_OFF: { label: 'Списание', color: 'red' },
          SOLD: { label: 'Продан', color: 'default' },
        };
        const item = map[st] || { label: st, color: 'default' };
        return <Tag color={item.color}>{item.label}</Tag>;
      },
    },
    {
      title: 'Действия',
      key: 'actions',
      fixed: 'right' as const,
      width: 150,
      render: (_: any, r: Vehicle) => (
        <Space size="small">
          <Tooltip title="Карточка ТС">
            <Button size="small" icon={<InfoCircleOutlined />} onClick={() => handleOpenDrawer(r.id)} />
          </Tooltip>
          {hasRole(['admin', 'dispatcher']) && (
            <>
              <Tooltip title="Пересадить водителя">
                <Button size="small" icon={<SwapOutlined />} onClick={() => handleOpenAssignModal(r)} />
              </Tooltip>
              <Tooltip title="Редактировать">
                <Button size="small" icon={<EditOutlined />} onClick={() => handleOpenModal(r)} />
              </Tooltip>
            </>
          )}
          {hasRole(['admin']) && (
            <Popconfirm title="Удалить автомобиль?" onConfirm={() => handleDeleteVehicle(r.id)} okText="Да" cancelText="Нет">
              <Button size="small" danger icon={<DeleteOutlined />} />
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
          <Col xs={24} sm={12} md={5}>
            <Input
              placeholder="Поиск по номеру, марке, VIN..."
              prefix={<SearchOutlined />}
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              onPressEnter={loadData}
              allowClear
            />
          </Col>
          <Col xs={12} sm={6} md={4}>
            <Select
              placeholder="Компания"
              style={{ width: '100%' }}
              allowClear
              value={selectedCompany}
              onChange={setSelectedCompany}
            >
              {companies.map((c) => (
                <Option key={c.id} value={c.id}>{c.name}</Option>
              ))}
            </Select>
          </Col>
          <Col xs={12} sm={6} md={4}>
            <Select
              placeholder="Подразделение"
              style={{ width: '100%' }}
              allowClear
              value={selectedDept}
              onChange={setSelectedDept}
            >
              {departments.map((d) => (
                <Option key={d.id} value={d.id}>{d.name}</Option>
              ))}
            </Select>
          </Col>
          <Col xs={8} sm={6} md={3}>
            <Select
              placeholder="Статус ТС"
              style={{ width: '100%' }}
              allowClear
              value={selectedStatus}
              onChange={setSelectedStatus}
            >
              <Option value="ACTIVE">В строю</Option>
              <Option value="REPAIR">В ремонте</Option>
              <Option value="RESERVE">Резерв</Option>
              <Option value="WRITE_OFF">Списание</Option>
              <Option value="SOLD">Продан</Option>
            </Select>
          </Col>
          <Col xs={8} sm={6} md={3}>
            <Select
              placeholder="Страховка"
              style={{ width: '100%' }}
              allowClear
              value={selectedInsState}
              onChange={setSelectedInsState}
            >
              <Option value="EXPIRED">Просрочена</Option>
              <Option value="WARNING">Скоро (&lt;30 дн)</Option>
              <Option value="OK">В норме</Option>
              <Option value="UNSET">Не указана</Option>
            </Select>
          </Col>
          <Col xs={8} sm={6} md={2}>
            <Select
              placeholder="Техосмотр"
              style={{ width: '100%' }}
              allowClear
              value={selectedInspState}
              onChange={setSelectedInspState}
            >
              <Option value="EXPIRED">Просрочен</Option>
              <Option value="WARNING">Скоро (&lt;30 дн)</Option>
              <Option value="OK">В норме</Option>
              <Option value="UNSET">Не указан</Option>
            </Select>
          </Col>
          <Col xs={24} sm={12} md={3} style={{ textAlign: 'right' }}>
            <Space wrap>
              {hasActiveFilters && (
                <Button onClick={handleResetFilters}>Сбросить</Button>
              )}
              {hasRole(['admin', 'dispatcher']) && (
                <Button icon={<PlusOutlined />} type="primary" onClick={() => handleOpenModal()}>
                  Добавить
                </Button>
              )}
            </Space>
          </Col>
        </Row>
      </Card>

      <Card>
        <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8, marginBottom: 12 }}>
          <Text strong>Найдено автомобилей: {vehicles.length}</Text>
          <Space wrap>
            {hasRole(['admin', 'dispatcher']) && (
              <Button icon={<UploadOutlined />} onClick={() => setIsImportOpen(true)}>
                Импорт Excel
              </Button>
            )}
            <Button icon={<DownloadOutlined />} loading={exporting} onClick={handleExport}>
              Выгрузить в Excel
            </Button>
          </Space>
        </div>

        <Table
          dataSource={vehicles}
          columns={columns}
          rowKey="id"
          loading={loading}
          scroll={{ x: 1250 }}
          pagination={{ pageSize: 25, showSizeChanger: true, pageSizeOptions: ['15', '25', '50', '100'] }}
        />
      </Card>

      {/* Create / Edit Modal */}
      <Modal
        title={editingVehicle ? `Редактирование: ${editingVehicle.plate_display}` : 'Новый автомобиль'}
        open={isModalOpen}
        onCancel={() => setIsModalOpen(false)}
        onOk={() => form.submit()}
        confirmLoading={saving}
        width={700}
        okText="Сохранить"
        cancelText="Отмена"
      >
        <Form form={form} layout="vertical" onFinish={handleSaveVehicle}>
          <Row gutter={16}>
            <Col span={12}>
              <Form.Item name="plate_number" label="Гос. номер" rules={[{ required: true, message: 'Введите гос. номер' }]}>
                <Input placeholder="014GI02" />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="brand_model" label="Марка / Модель" rules={[{ required: true, message: 'Введите марку' }]}>
                <Input placeholder="DFSK C 35" />
              </Form.Item>
            </Col>
          </Row>

          <Row gutter={16}>
            <Col span={12}>
              <Form.Item name="company_id" label="Компания-владелец">
                <Select placeholder="Выберите компанию" allowClear>
                  {companies.map((c) => (
                    <Option key={c.id} value={c.id}>{c.name}</Option>
                  ))}
                </Select>
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="department_id" label="Подразделение">
                <Select placeholder="Выберите подразделение" allowClear>
                  {departments.map((d) => (
                    <Option key={d.id} value={d.id}>{d.name}</Option>
                  ))}
                </Select>
              </Form.Item>
            </Col>
          </Row>

          <Row gutter={16}>
            <Col span={8}>
              <Form.Item name="fuel_type" label="Вид топлива">
                <Select>
                  <Option value="АИ-92">АИ-92</Option>
                  <Option value="АИ-95">АИ-95</Option>
                  <Option value="ДТ">ДТ (Дизель)</Option>
                  <Option value="Электро">Электро</Option>
                </Select>
              </Form.Item>
            </Col>
            <Col span={8}>
              <Form.Item name="fuel_card_number" label="Номер карты ГСМ">
                <Input placeholder="96378" />
              </Form.Item>
            </Col>
            <Col span={8}>
              <Form.Item name="status" label="Статус ТС">
                <Select>
                  <Option value="ACTIVE">В строю</Option>
                  <Option value="REPAIR">В ремонте</Option>
                  <Option value="RESERVE">В резерве</Option>
                  <Option value="WRITE_OFF">Списание</Option>
                  <Option value="SOLD">Продан</Option>
                </Select>
              </Form.Item>
            </Col>
          </Row>

          <Row gutter={16}>
            <Col span={12}>
              <Form.Item name="insurance_expiry" label="Страховка до">
                <DatePicker format="DD.MM.YYYY" style={{ width: '100%' }} />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="inspection_expiry" label="Техосмотр до">
                <DatePicker format="DD.MM.YYYY" style={{ width: '100%' }} />
              </Form.Item>
            </Col>
          </Row>

          <Row gutter={16}>
            <Col span={8}>
              <Form.Item name="current_mileage" label="Текущий пробег (км)">
                <InputNumber min={0} style={{ width: '100%' }} />
              </Form.Item>
            </Col>
            <Col span={8}>
              <Form.Item name="color" label="Цвет">
                <Input placeholder="Белый" />
              </Form.Item>
            </Col>
            <Col span={8}>
              <Form.Item name="vin" label="VIN номер">
                <Input placeholder="MXCCVABD..." />
              </Form.Item>
            </Col>
          </Row>

          <Row gutter={16} align="middle">
            <Col span={8}>
              <Form.Item name="inspection_interval_months" label="Период ТО (мес.)">
                <Select>
                  <Option value={12}>12 мес. (обычный)</Option>
                  <Option value={6}>6 мес. (коммерческий)</Option>
                </Select>
              </Form.Item>
            </Col>
            <Col span={8}>
              <Form.Item name="location_notes" label="Локация / Акт">
                <Input placeholder="Емцова 11, Шымкент..." />
              </Form.Item>
            </Col>
            <Col span={8} style={{ paddingTop: 14 }}>
              <Space>
                <Form.Item name="has_gps" valuePropName="checked" style={{ marginBottom: 0 }}>
                  <Checkbox>GPS трекер</Checkbox>
                </Form.Item>
                <Form.Item name="has_branding" valuePropName="checked" style={{ marginBottom: 0 }}>
                  <Checkbox>Бренд</Checkbox>
                </Form.Item>
              </Space>
            </Col>
          </Row>

          <Form.Item name="notes" label="Примечания и комментарии">
            <Input.TextArea rows={2} placeholder="Акты передачи, примечания..." />
          </Form.Item>

          <Divider style={{ margin: '12px 0' }}>Ссылки и сканы документов</Divider>

          <Row gutter={16}>
            <Col span={24}>
              <Form.Item name="tech_passport_url" label="Скан / ссылка на техпаспорт">
                <DocumentLinkInput placeholder="Ссылка на скан техпаспорта или загрузите файл..." />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="insurance_url" label="Скан / ссылка на страховой полис">
                <DocumentLinkInput placeholder="Ссылка на полис ОГПО..." />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="inspection_url" label="Скан / ссылка на техосмотр">
                <DocumentLinkInput placeholder="Ссылка на карту ТО..." />
              </Form.Item>
            </Col>
          </Row>
        </Form>
      </Modal>

      {/* Driver Transfer / Assignment Modal */}
      <Modal
        title={`Пересадка / Закрепление водителя: ${assignTargetVehicle?.plate_display}`}
        open={isAssignModalOpen}
        onCancel={() => setIsAssignModalOpen(false)}
        onOk={() => assignForm.submit()}
        confirmLoading={saving}
        okText="Закрепить водителя"
        cancelText="Отмена"
      >
        <Form form={assignForm} layout="vertical" onFinish={handleSaveAssignment}>
          <Form.Item name="vehicle_id" hidden>
            <Input />
          </Form.Item>

          <Form.Item name="driver_id" label="Выберите водителя" rules={[{ required: true, message: 'Выберите водителя' }]}>
            <Select showSearch allowClear placeholder="Поиск по ФИО водителя" optionFilterProp="children">
              {drivers.map((d) => (
                <Option key={d.id} value={d.id}>
                  {d.full_name} ({d.position}) {d.phone ? `- ${d.phone}` : ''}
                </Option>
              ))}
            </Select>
          </Form.Item>

          <Row gutter={16}>
            <Col span={12}>
              <Form.Item name="assignment_type" label="Тип закрепления">
                <Select>
                  <Option value="PRIMARY">Основное закрепление</Option>
                  <Option value="TEMPORARY">Временная замена (Пересадка)</Option>
                  <Option value="SHIFT">Сменный водитель</Option>
                </Select>
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="start_date" label="Дата передачи" rules={[{ required: true, message: 'Укажите дату' }]}>
                <DatePicker format="DD.MM.YYYY" style={{ width: '100%' }} />
              </Form.Item>
            </Col>
          </Row>

          <Form.Item name="reason" label="Причина передачи">
            <Input placeholder="Отпуск основного водителя, ремонт его авто, служебное задание..." />
          </Form.Item>

          <Form.Item name="notes" label="Примечание к передаче">
            <Input placeholder="Переданы ключи, акт приема, техпаспорт..." />
          </Form.Item>
        </Form>
      </Modal>

      {/* Vehicle Full History Drawer */}
      <Drawer
        title={`Карточка автомобиля: ${vehicleHistory?.vehicle?.plate_display || ''}`}
        placement="right"
        size="large"
        onClose={() => setDrawerVehicleId(null)}
        open={drawerVehicleId !== null}
      >
        {historyLoading || !vehicleHistory ? (
          <div style={{ textAlign: 'center', padding: 40 }}><Text type="secondary">Загрузка...</Text></div>
        ) : (
          <Tabs defaultActiveKey="info" items={[
            {
              key: 'info',
              label: 'Общая информация',
              children: (
                <div>
                  <Descriptions bordered column={{ xs: 1, sm: 2 }} size="small">
                    <Descriptions.Item label="Гос. номер">{vehicleHistory.vehicle.plate_display}</Descriptions.Item>
                    <Descriptions.Item label="Марка">{vehicleHistory.vehicle.brand_model}</Descriptions.Item>
                    <Descriptions.Item label="Компания">{vehicleHistory.vehicle.company_name || '—'}</Descriptions.Item>
                    <Descriptions.Item label="Подразделение">{vehicleHistory.vehicle.department_name || '—'}</Descriptions.Item>
                    <Descriptions.Item label="Топливо">{vehicleHistory.vehicle.fuel_type}</Descriptions.Item>
                    <Descriptions.Item label="Карта ГСМ">{vehicleHistory.vehicle.fuel_card_number || '—'}</Descriptions.Item>
                    <Descriptions.Item label="Страховка до">
                      {formatDate(vehicleHistory.vehicle.insurance_expiry)}
                    </Descriptions.Item>
                    <Descriptions.Item label="Техосмотр до">
                      {formatDate(vehicleHistory.vehicle.inspection_expiry)}
                    </Descriptions.Item>
                    <Descriptions.Item label="Текущий пробег">{formatNumber(vehicleHistory.vehicle.current_mileage)} км</Descriptions.Item>
                    <Descriptions.Item label="Статус">
                      <Tag color={getEnumMeta(VEHICLE_STATUS_META, vehicleHistory.vehicle.status).color}>
                        {getEnumMeta(VEHICLE_STATUS_META, vehicleHistory.vehicle.status).label}
                      </Tag>
                    </Descriptions.Item>
                    <Descriptions.Item label="VIN">{vehicleHistory.vehicle.vin || '—'}</Descriptions.Item>
                    <Descriptions.Item label="Цвет">{vehicleHistory.vehicle.color || '—'}</Descriptions.Item>
                    <Descriptions.Item label="GPS / Бренд">
                      <Space size={4}>
                        <Tag color={vehicleHistory.vehicle.has_gps ? 'green' : 'default'}>
                          GPS: {vehicleHistory.vehicle.has_gps ? 'Да' : 'Нет'}
                        </Tag>
                        <Tag color={vehicleHistory.vehicle.has_branding ? 'blue' : 'default'}>
                          Бренд: {vehicleHistory.vehicle.has_branding ? 'Да' : 'Нет'}
                        </Tag>
                      </Space>
                    </Descriptions.Item>
                    <Descriptions.Item label="Локация">{vehicleHistory.vehicle.location_notes || '—'}</Descriptions.Item>
                    <Descriptions.Item label="Скан техпаспорта">
                      {vehicleHistory.vehicle.tech_passport_url ? (
                        <Button
                          size="small"
                          type="link"
                          icon={<EyeOutlined />}
                          style={{ padding: 0 }}
                          onClick={() => openDocumentUrl(vehicleHistory.vehicle.tech_passport_url)}
                        >
                          Открыть скан
                        </Button>
                      ) : '—'}
                    </Descriptions.Item>
                    <Descriptions.Item label="Скан страховки">
                      {vehicleHistory.vehicle.insurance_url ? (
                        <Button
                          size="small"
                          type="link"
                          icon={<EyeOutlined />}
                          style={{ padding: 0 }}
                          onClick={() => openDocumentUrl(vehicleHistory.vehicle.insurance_url)}
                        >
                          Открыть скан
                        </Button>
                      ) : '—'}
                    </Descriptions.Item>
                    <Descriptions.Item label="Скан техосмотра" span={2}>
                      {vehicleHistory.vehicle.inspection_url ? (
                        <Button
                          size="small"
                          type="link"
                          icon={<EyeOutlined />}
                          style={{ padding: 0 }}
                          onClick={() => openDocumentUrl(vehicleHistory.vehicle.inspection_url)}
                        >
                          Открыть скан
                        </Button>
                      ) : '—'}
                    </Descriptions.Item>
                  </Descriptions>
                  {vehicleHistory.vehicle.notes && (
                    <div style={{ marginTop: 16 }}>
                      <Text strong>Примечания: </Text>
                      <Text>{vehicleHistory.vehicle.notes}</Text>
                    </div>
                  )}
                </div>
              )
            },
            {
              key: 'drivers',
              label: `Пересадки (${vehicleHistory.assignments.length})`,
              children: (
                <div>
                  {vehicleHistory.assignments.length === 0 && (
                    <Alert
                      type="info"
                      showIcon
                      style={{ marginBottom: 12 }}
                      title="Закрепления и пересадки ведутся отдельно от путевых листов"
                      description="Выписанные путевые листы отображаются на соседней вкладке «Путевые листы». Чтобы закрепить водителя за авто, нажмите кнопку «Пересадить водителя»."
                      action={
                        hasRole(['admin', 'dispatcher']) && (
                          <Button size="small" type="primary" onClick={() => handleOpenAssignModal(vehicleHistory.vehicle)}>
                            Закрепить водителя
                          </Button>
                        )
                      }
                    />
                  )}
                  <Table
                    dataSource={vehicleHistory.assignments}
                    rowKey="id"
                    size="small"
                    scroll={{ x: 'max-content' }}
                    pagination={false}
                    columns={[
                      { title: 'Водитель', dataIndex: 'driver_name' },
                      {
                        title: 'Тип',
                        dataIndex: 'assignment_type',
                        render: (t: string) => {
                          const meta = getEnumMeta(ASSIGNMENT_TYPE_META, t);
                          return <Tag color={meta.color}>{meta.label}</Tag>;
                        },
                      },
                      { title: 'С', dataIndex: 'start_date', render: (d: string) => formatDate(d) },
                      { title: 'По', dataIndex: 'end_date', render: (t: string) => t ? formatDate(t) : 'По наст. время' },
                      { title: 'Причина', dataIndex: 'reason', render: (r: string) => r || '—' },
                    ]}
                  />
                </div>
              )
            },
            {
              key: 'waybills',
              label: `Путевые листы (${vehicleHistory.waybills?.length || 0})`,
              children: (
                <Table
                  dataSource={vehicleHistory.waybills || []}
                  rowKey="id"
                  size="small"
                  scroll={{ x: 'max-content' }}
                  pagination={false}
                  columns={[
                    { title: '№ Путевки', dataIndex: 'waybill_number', render: (t: string) => <Text strong>{t}</Text> },
                    { title: 'Водитель', dataIndex: 'driver_name', render: (n: string) => n || '—' },
                    {
                      title: 'Период',
                      render: (_: any, w: any) => `${formatDate(w.issue_date)} – ${formatDate(w.valid_until)}`,
                    },
                    {
                      title: 'Пробег',
                      render: (_: any, w: any) =>
                        w.total_distance > 0
                          ? `${formatNumber(w.total_distance)} км (${formatNumber(w.start_odometer)} → ${formatNumber(w.end_odometer)})`
                          : `${formatNumber(w.start_odometer)} км`,
                    },
                    {
                      title: 'Статус',
                      dataIndex: 'status',
                      render: (st: string) => {
                        const map: Record<string, { label: string; color: string }> = {
                          ISSUED: { label: 'На руках', color: 'processing' },
                          RETURNED: { label: 'Сдан', color: 'success' },
                          OVERDUE: { label: 'Просрочен', color: 'error' },
                          LOST: { label: 'Утерян', color: 'default' },
                        };
                        const item = map[st] || { label: st, color: 'default' };
                        return <Tag color={item.color}>{item.label}</Tag>;
                      },
                    },
                  ]}
                />
              )
            },
            {
              key: 'fines',
              label: `Штрафы (${vehicleHistory.fines.length})`,
              children: (
                <Table
                  dataSource={vehicleHistory.fines}
                  rowKey="id"
                  size="small"
                  scroll={{ x: 'max-content' }}
                  pagination={false}
                  columns={[
                    { title: '№ Протокола', dataIndex: 'notice_number' },
                    { title: 'Дата', dataIndex: 'violation_date', render: (d: string) => formatDate(d) },
                    { title: 'Водитель', dataIndex: 'driver_name', render: (n: string) => n || '—' },
                    { title: 'Сумма', dataIndex: 'amount', render: (a: number) => a > 0 ? formatCurrency(a) : '—' },
                    {
                      title: 'Статус',
                      dataIndex: 'status',
                      render: (st: string) => {
                        const meta = getEnumMeta(FINE_STATUS_META, st);
                        return <Tag color={meta.color}>{meta.label}</Tag>;
                      },
                    },
                  ]}
                />
              )
            },
            {
              key: 'maintenance',
              label: `ТО и Ремонт (${vehicleHistory.maintenance.length})`,
              children: (
                <Table
                  dataSource={vehicleHistory.maintenance}
                  rowKey="id"
                  size="small"
                  scroll={{ x: 'max-content' }}
                  pagination={false}
                  columns={[
                    { title: 'Дата', dataIndex: 'request_date', render: (d: string) => formatDate(d) },
                    {
                      title: 'Тип',
                      dataIndex: 'service_type',
                      render: (t: string) => {
                        const meta = getEnumMeta(MAINTENANCE_TYPE_META, t);
                        return <Tag color={meta.color}>{meta.label}</Tag>;
                      },
                    },
                    { title: 'Описание', dataIndex: 'description', render: (d: string) => d || '—' },
                    { title: 'СТО', dataIndex: 'contractor', render: (c: string) => c || '—' },
                    {
                      title: 'Статус',
                      dataIndex: 'status',
                      render: (st: string) => {
                        const meta = getEnumMeta(MAINTENANCE_STATUS_META, st);
                        return <Tag color={meta.color}>{meta.label}</Tag>;
                      },
                    },
                  ]}
                />
              )
            }
          ]} />
        )}
      </Drawer>

      <ExcelImportModal
        open={isImportOpen}
        entity="vehicles"
        onClose={() => setIsImportOpen(false)}
        onSuccess={loadData}
      />
    </div>
  );
};
