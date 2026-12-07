import React, { useEffect, useState, useCallback } from 'react';
import {
  Table, Card, Button, Input, Select, Tag, Space, Modal, Form,
  Row, Col, message, Typography, Tooltip, Popconfirm, DatePicker
} from 'antd';
import {
  PlusOutlined, SearchOutlined, EditOutlined, DeleteOutlined, SwapOutlined, CarOutlined, FileTextOutlined, UploadOutlined
} from '@ant-design/icons';
import { apiClient } from '../api/client';
import { Driver, Department, Vehicle } from '../types';
import { useAuth } from '../context/AuthContext';
import { DocumentLinkInput, openDocumentUrl } from '../components/DocumentLinkField';
import { ExcelImportModal } from '../components/ExcelImportModal';
import dayjs from 'dayjs';

const { Text } = Typography;
const { Option } = Select;

export const DriversPage: React.FC = () => {
  const [drivers, setDrivers] = useState<Driver[]>([]);
  const [departments, setDepartments] = useState<Department[]>([]);
  const [vehicles, setVehicles] = useState<Vehicle[]>([]);
  const [loading, setLoading] = useState(false);

  // Filters
  const [searchQuery, setSearchQuery] = useState('');
  const [selectedDept, setSelectedDept] = useState<number | undefined>();
  const [selectedStatus, setSelectedStatus] = useState<string | undefined>();

  // Driver Modal
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [isImportOpen, setIsImportOpen] = useState(false);
  const [editingDriver, setEditingDriver] = useState<Driver | null>(null);

  // Assignment Modal
  const [isAssignModalOpen, setIsAssignModalOpen] = useState(false);
  const [assignTargetDriver, setAssignTargetDriver] = useState<Driver | null>(null);
  const [saving, setSaving] = useState(false);

  const [form] = Form.useForm();
  const [assignForm] = Form.useForm();
  const { hasRole } = useAuth();

  const loadReferences = useCallback(async () => {
    try {
      const [dList, vList] = await Promise.all([
        apiClient.getDepartments(),
        apiClient.getVehicles(),
      ]);
      setDepartments(dList);
      setVehicles(vList);
    } catch {
      message.error('Ошибка загрузки справочников');
    }
  }, []);

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const drList = await apiClient.getDrivers({
        query: searchQuery,
        department_id: selectedDept,
        status: selectedStatus,
      });
      setDrivers(drList);
    } catch {
      message.error('Ошибка загрузки списка водителей');
    } finally {
      setLoading(false);
    }
  }, [searchQuery, selectedDept, selectedStatus]);

  useEffect(() => {
    loadReferences();
  }, [loadReferences]);

  useEffect(() => {
    const timer = setTimeout(() => {
      loadData();
    }, searchQuery ? 300 : 0);
    return () => clearTimeout(timer);
  }, [loadData, searchQuery]);

  const hasActiveFilters = Boolean(searchQuery || selectedDept || selectedStatus);

  const handleResetFilters = () => {
    setSearchQuery('');
    setSelectedDept(undefined);
    setSelectedStatus(undefined);
  };

  const handleOpenModal = (d?: Driver) => {
    form.resetFields();
    if (d) {
      setEditingDriver(d);
      form.setFieldsValue(d);
    } else {
      setEditingDriver(null);
      form.setFieldsValue({ status: 'ACTIVE', position: 'Инсталлятор' });
    }
    setIsModalOpen(true);
  };

  const handleSaveDriver = async (values: any) => {
    setSaving(true);
    try {
      if (editingDriver) {
        await apiClient.updateDriver(editingDriver.id, values);
        message.success('Данные сотрудника обновлены');
      } else {
        await apiClient.createDriver(values);
        message.success('Сотрудник добавлен в базу');
      }
      setIsModalOpen(false);
      loadData();
    } catch (err: any) {
      message.error(err.response?.data?.detail || 'Ошибка сохранения');
    } finally {
      setSaving(false);
    }
  };

  const handleDeleteDriver = async (id: number) => {
    try {
      await apiClient.deleteDriver(id);
      message.success('Сотрудник удален');
      loadData();
    } catch (err: any) {
      message.error(err.response?.data?.detail || 'Ошибка удаления');
    }
  };

  const handleOpenAssignModal = (d: Driver) => {
    setAssignTargetDriver(d);
    assignForm.resetFields();
    assignForm.setFieldsValue({
      driver_id: d.id,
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
      message.success('Автомобиль успешно закреплен за сотрудником');
      setIsAssignModalOpen(false);
      loadData();
      loadReferences();
    } catch (err: any) {
      message.error(err.response?.data?.detail || 'Ошибка закрепления');
    } finally {
      setSaving(false);
    }
  };

  const columns = [
    {
      title: 'ФИО сотрудника',
      dataIndex: 'full_name',
      key: 'full_name',
      render: (text: string) => <Text strong>{text}</Text>,
    },
    {
      title: 'Телефон',
      dataIndex: 'phone',
      key: 'phone',
      render: (t: string) => t || <Text type="secondary">—</Text>,
    },
    {
      title: 'Должность',
      dataIndex: 'position',
      key: 'position',
      render: (pos: string) => <Tag color="blue">{pos || 'Водитель'}</Tag>,
    },
    {
      title: 'Подразделение',
      dataIndex: 'department_name',
      key: 'department_name',
      render: (d: string) => d || <Text type="secondary">—</Text>,
    },
    {
      title: 'Закрепленный автомобиль',
      key: 'vehicle',
      render: (_: any, r: Driver) => (
        <div>
          {r.current_vehicle_plate ? (
            <Tag color="cyan" icon={<CarOutlined />}>{r.current_vehicle_plate}</Tag>
          ) : (
            <Text type="secondary">Нет автомобиля</Text>
          )}
        </div>
      ),
    },
    {
      title: 'Договор вождения',
      key: 'driving_contract',
      render: (_: any, r: Driver) => {
        if (!r.driving_contract_number && !r.driving_contract_url) {
          return <Text type="secondary">—</Text>;
        }
        return (
          <Space orientation="vertical" size={2}>
            {r.driving_contract_number && <Text>{r.driving_contract_number}</Text>}
            {r.driving_contract_url && (
              <Button
                size="small"
                type="link"
                icon={<FileTextOutlined />}
                style={{ padding: 0, height: 'auto' }}
                onClick={() => openDocumentUrl(r.driving_contract_url)}
              >
                Открыть скан
              </Button>
            )}
          </Space>
        );
      },
    },
    {
      title: 'Статус',
      dataIndex: 'status',
      key: 'status',
      render: (st: string) => {
        const map: Record<string, { label: string; color: string }> = {
          ACTIVE: { label: 'Работает', color: 'green' },
          VACATION: { label: 'В отпуске', color: 'gold' },
          SICK_LEAVE: { label: 'Больничный', color: 'volcano' },
          DISMISSED: { label: 'Уволен', color: 'red' },
          SUSPENDED: { label: 'Отстранен', color: 'default' },
        };
        const item = map[st] || { label: st, color: 'default' };
        return <Tag color={item.color}>{item.label}</Tag>;
      },
    },
    {
      title: 'Действия',
      key: 'actions',
      width: 140,
      render: (_: any, r: Driver) => (
        <Space size="small">
          {hasRole(['admin', 'dispatcher']) && (
            <>
              <Tooltip title="Закрепить за автомобилем">
                <Button size="small" icon={<SwapOutlined />} onClick={() => handleOpenAssignModal(r)} />
              </Tooltip>
              <Tooltip title="Редактировать">
                <Button size="small" icon={<EditOutlined />} onClick={() => handleOpenModal(r)} />
              </Tooltip>
            </>
          )}
          {hasRole(['admin']) && (
            <Popconfirm title="Удалить сотрудника?" onConfirm={() => handleDeleteDriver(r.id)} okText="Да" cancelText="Нет">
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
          <Col xs={24} sm={10} md={8}>
            <Input
              placeholder="Поиск по ФИО, телефону, должности..."
              prefix={<SearchOutlined />}
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              onPressEnter={loadData}
              allowClear
            />
          </Col>
          <Col xs={12} sm={6} md={5}>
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
          <Col xs={12} sm={4} md={4}>
            <Select
              placeholder="Статус"
              style={{ width: '100%' }}
              allowClear
              value={selectedStatus}
              onChange={setSelectedStatus}
            >
              <Option value="ACTIVE">Работает</Option>
              <Option value="VACATION">В отпуске</Option>
              <Option value="SICK_LEAVE">Больничный</Option>
              <Option value="SUSPENDED">Отстранен</Option>
              <Option value="DISMISSED">Уволен</Option>
            </Select>
          </Col>
          <Col xs={24} sm={24} md={7} style={{ textAlign: 'right' }}>
            <Space wrap>
              {hasActiveFilters && (
                <Button onClick={handleResetFilters}>Сбросить</Button>
              )}
              {hasRole(['admin', 'dispatcher']) && (
                <>
                  <Button icon={<UploadOutlined />} onClick={() => setIsImportOpen(true)}>
                    Импорт Excel
                  </Button>
                  <Button icon={<PlusOutlined />} type="primary" onClick={() => handleOpenModal()}>
                    Добавить водителя
                  </Button>
                </>
              )}
            </Space>
          </Col>
        </Row>
      </Card>

      <Card>
        <div style={{ marginBottom: 12 }}>
          <Text strong>Всего сотрудников в реестре: {drivers.length}</Text>
        </div>
        <Table
          dataSource={drivers}
          columns={columns}
          rowKey="id"
          loading={loading}
          scroll={{ x: 'max-content' }}
          pagination={{ pageSize: 25, showSizeChanger: true }}
        />
      </Card>

      {/* Driver Form Modal */}
      <Modal
        title={editingDriver ? `Редактирование: ${editingDriver.full_name}` : 'Новый водитель / сотрудник'}
        open={isModalOpen}
        onCancel={() => setIsModalOpen(false)}
        onOk={() => form.submit()}
        confirmLoading={saving}
        okText="Сохранить"
        cancelText="Отмена"
      >
        <Form form={form} layout="vertical" onFinish={handleSaveDriver}>
          <Form.Item name="full_name" label="ФИО сотрудника" rules={[{ required: true, message: 'Введите ФИО' }]}>
            <Input placeholder="Иванов Иван Иванович (поддерживаются казахские символы)" />
          </Form.Item>

          <Row gutter={16}>
            <Col span={12}>
              <Form.Item name="phone" label="Номер телефона">
                <Input placeholder="87071234567" />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="position" label="Должность">
                <Select>
                  <Option value="Водитель">Водитель</Option>
                  <Option value="Бригадир">Бригадир</Option>
                  <Option value="Инсталлятор">Инсталлятор</Option>
                  <Option value="Сварщик ВОЛС">Сварщик ВОЛС</Option>
                  <Option value="Помощник сварщика">Помощник сварщика</Option>
                  <Option value="Монтажник">Монтажник</Option>
                  <Option value="Техник ОИС">Техник ОИС</Option>
                  <Option value="Старший инженер">Старший инженер</Option>
                </Select>
              </Form.Item>
            </Col>
          </Row>

          <Row gutter={16}>
            <Col span={12}>
              <Form.Item name="department_id" label="Подразделение">
                <Select placeholder="Выберите подразделение" allowClear>
                  {departments.map((d) => (
                    <Option key={d.id} value={d.id}>{d.name}</Option>
                  ))}
                </Select>
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="status" label="Статус">
                <Select>
                  <Option value="ACTIVE">Работает</Option>
                  <Option value="VACATION">В отпуске</Option>
                  <Option value="SICK_LEAVE">Больничный</Option>
                  <Option value="DISMISSED">Уволен</Option>
                  <Option value="SUSPENDED">Отстранен</Option>
                </Select>
              </Form.Item>
            </Col>
          </Row>

          <Row gutter={16}>
            <Col span={24}>
              <Form.Item name="driving_contract_number" label="Договор вождения (№ и дата)">
                <Input placeholder="ДВ-014 от 12.03.2026" />
              </Form.Item>
            </Col>
            <Col span={24}>
              <Form.Item name="driving_contract_url" label="Скан / ссылка на договор вождения">
                <DocumentLinkInput placeholder="Ссылка на договор или загрузите файл..." />
              </Form.Item>
            </Col>
          </Row>

          <Form.Item name="notes" label="Примечания">
            <Input.TextArea rows={2} placeholder="Номер удостоверения, права, комментарии..." />
          </Form.Item>
        </Form>
      </Modal>

      {/* Assign Vehicle Modal */}
      <Modal
        title={`Закрепить автомобиль за: ${assignTargetDriver?.full_name}`}
        open={isAssignModalOpen}
        onCancel={() => setIsAssignModalOpen(false)}
        onOk={() => assignForm.submit()}
        confirmLoading={saving}
        okText="Закрепить"
        cancelText="Отмена"
      >
        <Form form={assignForm} layout="vertical" onFinish={handleSaveAssignment}>
          <Form.Item name="driver_id" hidden>
            <Input />
          </Form.Item>

          <Form.Item name="vehicle_id" label="Выберите автомобиль" rules={[{ required: true, message: 'Выберите автомобиль' }]}>
            <Select showSearch allowClear placeholder="Поиск по гос. номеру или марке" optionFilterProp="children">
              {vehicles.map((v) => (
                <Option key={v.id} value={v.id}>
                  {v.plate_display} ({v.brand_model}) - {v.department_name || 'Без отдела'}
                </Option>
              ))}
            </Select>
          </Form.Item>

          <Row gutter={16}>
            <Col span={12}>
              <Form.Item name="assignment_type" label="Тип закрепления">
                <Select>
                  <Option value="PRIMARY">Основное закрепление</Option>
                  <Option value="TEMPORARY">Временная замена</Option>
                  <Option value="SHIFT">Сменный водитель</Option>
                </Select>
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="start_date" label="Дата начала" rules={[{ required: true, message: 'Укажите дату' }]}>
                <DatePicker format="DD.MM.YYYY" style={{ width: '100%' }} />
              </Form.Item>
            </Col>
          </Row>

          <Form.Item name="reason" label="Причина">
            <Input placeholder="Плановое закрепление / замена..." />
          </Form.Item>
        </Form>
      </Modal>

      <ExcelImportModal
        open={isImportOpen}
        entity="drivers"
        onClose={() => setIsImportOpen(false)}
        onSuccess={loadData}
      />
    </div>
  );
};
