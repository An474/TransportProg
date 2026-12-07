import React, { useEffect, useState, useCallback } from 'react';
import {
  Table, Card, Button, Input, Select, Tag, Space, Modal, Form,
  Row, Col, DatePicker, message, Typography, Tooltip, Popconfirm, Switch, Alert, Checkbox
} from 'antd';
import {
  PlusOutlined, SearchOutlined, DownloadOutlined, UploadOutlined,
  EditOutlined, DeleteOutlined, RobotOutlined, CarOutlined,
  QuestionCircleOutlined, ClearOutlined
} from '@ant-design/icons';
import { useSearchParams } from 'react-router-dom';
import dayjs from 'dayjs';
import { apiClient } from '../api/client';
import { Fine, Vehicle, Driver } from '../types';
import { useAuth } from '../context/AuthContext';
import { ExcelImportModal } from '../components/ExcelImportModal';
import { formatCurrency } from '../utils/formatters';

const { Text } = Typography;
const { Option } = Select;

export const FinesPage: React.FC = () => {
  const [searchParams, setSearchParams] = useSearchParams();
  const [fines, setFines] = useState<Fine[]>([]);
  const [vehicles, setVehicles] = useState<Vehicle[]>([]);
  const [drivers, setDrivers] = useState<Driver[]>([]);
  const [loading, setLoading] = useState(false);

  // Filters (initialized from URL query params for Dashboard card navigation)
  const [searchQuery, setSearchQuery] = useState('');
  const [selectedStatus, setSelectedStatus] = useState<string | undefined>(
    () => searchParams.get('status') || undefined
  );
  const [unpaidOnly, setUnpaidOnly] = useState<boolean>(
    () => searchParams.get('unpaid') === 'true'
  );
  const [onlyMemo, setOnlyMemo] = useState(false);

  // Modal
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [isImportOpen, setIsImportOpen] = useState(false);
  const [editingFine, setEditingFine] = useState<Fine | null>(null);
  const [detectedDriverInfo, setDetectedDriverInfo] = useState<string | null>(null);
  const [detectingDriver, setDetectingDriver] = useState(false);
  const [togglingMemoId, setTogglingMemoId] = useState<number | null>(null);
  const [exportingMemo, setExportingMemo] = useState(false);
  const [exportingAll, setExportingAll] = useState(false);
  const [clearingMemo, setClearingMemo] = useState(false);
  const [memoCount, setMemoCount] = useState(0);
  const [saving, setSaving] = useState(false);

  const [form] = Form.useForm();
  const { hasRole } = useAuth();

  const handleExportMemo = async () => {
    setExportingMemo(true);
    try {
      await apiClient.downloadFile('/reports/export/memo', `Sluzhebnaya_Zapiska_${dayjs().format('YYYYMMDD')}.xlsx`);
      message.success('Служебная записка успешно выгружена');
    } catch {
      message.error('Ошибка выгрузки файла');
    } finally {
      setExportingMemo(false);
    }
  };

  const handleExportAllFines = async () => {
    setExportingAll(true);
    try {
      await apiClient.downloadFile(
        '/reports/export/fines',
        `Fines_Registry_${dayjs().format('YYYYMMDD')}.xlsx`,
        {
          query: searchQuery,
          status: selectedStatus,
          in_official_memo: onlyMemo ? true : undefined,
        }
      );
      message.success('Реестр штрафов успешно выгружен в Excel');
    } catch {
      message.error('Ошибка выгрузки файла');
    } finally {
      setExportingAll(false);
    }
  };

  const handleClearMemo = async () => {
    setClearingMemo(true);
    try {
      const res = await apiClient.clearFinesMemo();
      message.success(res.message || 'Список служебной записки очищен');
      loadData();
    } catch (err: any) {
      message.error(err.response?.data?.detail || 'Ошибка очистки списка СБ');
    } finally {
      setClearingMemo(false);
    }
  };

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
      const [fList, memoList] = await Promise.all([
        apiClient.getFines({
          query: searchQuery,
          status: selectedStatus,
          in_official_memo: onlyMemo ? true : undefined,
        }),
        apiClient.getMemoCandidates(),
      ]);
      const rows = unpaidOnly
        ? fList.filter((f) => !f.is_not_our_car && ['NEW', 'NOTIFIED', 'REFUSED', 'DISPUTED'].includes(f.status))
        : fList;
      setFines(rows);
      setMemoCount(memoList.length);
    } catch {
      message.error('Ошибка загрузки штрафов');
    } finally {
      setLoading(false);
    }
  }, [searchQuery, selectedStatus, onlyMemo, unpaidOnly]);

  useEffect(() => {
    loadReferences();
  }, [loadReferences]);

  useEffect(() => {
    const timer = setTimeout(() => {
      loadData();
    }, searchQuery ? 300 : 0);
    return () => clearTimeout(timer);
  }, [loadData, searchQuery]);

  const hasActiveFilters = Boolean(searchQuery || selectedStatus || onlyMemo || unpaidOnly);

  const handleResetFilters = () => {
    setSearchQuery('');
    setSelectedStatus(undefined);
    setUnpaidOnly(false);
    setOnlyMemo(false);
    setSearchParams({});
  };

  const handleOpenModal = (f?: Fine) => {
    setDetectedDriverInfo(null);
    form.resetFields();
    if (f) {
      setEditingFine(f);
      form.setFieldsValue({
        ...f,
        violation_date: f.violation_date ? dayjs(f.violation_date) : null,
        accounting_date: f.accounting_date ? dayjs(f.accounting_date) : null,
        driver_notified_date: f.driver_notified_date ? dayjs(f.driver_notified_date) : null,
        payment_date: f.payment_date ? dayjs(f.payment_date) : null,
      });
    } else {
      setEditingFine(null);
      form.setFieldsValue({
        status: 'NEW',
        accounting_date: dayjs(),
        amount: 0,
        is_not_our_car: false,
        in_official_memo: false,
      });
    }
    setIsModalOpen(true);
  };

  const handleAutoDetect = async () => {
    const vId = form.getFieldValue('vehicle_id');
    const vDate = form.getFieldValue('violation_date');
    if (!vId || !vDate) {
      message.warning('Сначала выберите автомобиль и укажите дату нарушения');
      return;
    }

    setDetectingDriver(true);
    try {
      const res = await apiClient.autoDetectDriver(vId, vDate.format('YYYY-MM-DD'));
      if (res.driver_id) {
        form.setFieldsValue({ driver_id: res.driver_id });
        setDetectedDriverInfo(`Определен водитель: ${res.driver_name} (Источник: ${res.source})`);
        message.success(`Определен: ${res.driver_name}`);
      } else {
        setDetectedDriverInfo('Не удалось найти закрепление или путевой на эту дату');
        message.info('Водитель не найден в истории пересадок на эту дату');
      }
    } catch {
      message.error('Ошибка автоопределения');
    } finally {
      setDetectingDriver(false);
    }
  };

  const handleSaveFine = async (values: any) => {
    setSaving(true);
    try {
      const payload = {
        ...values,
        violation_date: values.violation_date ? values.violation_date.format('YYYY-MM-DD') : null,
        accounting_date: values.accounting_date ? values.accounting_date.format('YYYY-MM-DD') : null,
        driver_notified_date: values.driver_notified_date ? values.driver_notified_date.format('YYYY-MM-DD') : null,
        payment_date: values.payment_date ? values.payment_date.format('YYYY-MM-DD') : null,
      };

      if (editingFine) {
        await apiClient.updateFine(editingFine.id, payload);
        message.success('Штраф обновлен');
      } else {
        await apiClient.createFine(payload);
        message.success('Штраф успешно внесен в систему');
      }
      setIsModalOpen(false);
      loadData();
    } catch (err: any) {
      message.error(err.response?.data?.detail || 'Ошибка сохранения');
    } finally {
      setSaving(false);
    }
  };

  const handleDeleteFine = async (id: number) => {
    try {
      await apiClient.deleteFine(id);
      message.success('Штраф удален');
      loadData();
    } catch (err: any) {
      message.error(err.response?.data?.detail || 'Ошибка удаления');
    }
  };

  const handleToggleMemo = async (f: Fine) => {
    setTogglingMemoId(f.id);
    try {
      await apiClient.updateFine(f.id, { in_official_memo: !f.in_official_memo });
      message.success(!f.in_official_memo ? 'Включен в служебку СБ' : 'Исключен из служебки СБ');
      loadData();
    } catch (err: any) {
      message.error(err.response?.data?.detail || 'Ошибка обновления отметки СБ');
    } finally {
      setTogglingMemoId(null);
    }
  };

  const columns = [
    {
      title: 'Гос. номер',
      dataIndex: 'plate_number',
      key: 'plate_number',
      width: 120,
      render: (t: string) => <Tag color="blue" icon={<CarOutlined />}>{t}</Tag>,
    },
    {
      title: '№ Постановления / Протокола',
      dataIndex: 'notice_number',
      key: 'notice_number',
      render: (num: string, r: Fine) => (
        <div>
          <Text strong>{num}</Text>
          {r.is_not_our_car && (
            <div><Tag color="volcano" style={{ fontSize: 10 }}>Ошибочный (не наше авто)</Tag></div>
          )}
        </div>
      ),
    },
    {
      title: 'Дата нарушения',
      dataIndex: 'violation_date',
      key: 'violation_date',
      width: 120,
      render: (d: string) => d ? dayjs(d).format('DD.MM.YYYY') : <Text type="secondary">—</Text>,
    },
    {
      title: 'Водитель на дату нарушения',
      key: 'driver',
      width: 220,
      render: (_: any, r: Fine) => (
        <div>
          <Text>{r.driver_name || <Text type="secondary">Не определен</Text>}</Text>
          {r.driver_phone && <div style={{ fontSize: 11, color: '#8c8c8c' }}>{r.driver_phone}</div>}
        </div>
      ),
    },
    {
      title: 'Сумма (₸)',
      dataIndex: 'amount',
      key: 'amount',
      width: 110,
      render: (amt: number) => amt > 0 ? <b>{formatCurrency(amt)}</b> : <Text type="secondary">—</Text>,
    },
    {
      title: 'Движение дат',
      key: 'dates',
      render: (_: any, r: Fine) => (
        <div style={{ fontSize: 11 }}>
          <div>Бухг: {r.accounting_date ? dayjs(r.accounting_date).format('DD.MM.YY') : '—'}</div>
          <div>Оповещен: {r.driver_notified_date ? dayjs(r.driver_notified_date).format('DD.MM.YY') : '—'}</div>
          <div>Оплата: {r.payment_date ? dayjs(r.payment_date).format('DD.MM.YY') : <span style={{ color: '#f5222d' }}>нет</span>}</div>
        </div>
      ),
    },
    {
      title: 'Статус',
      dataIndex: 'status',
      key: 'status',
      width: 140,
      render: (st: string, r: Fine) => {
        const map: Record<string, { label: string; color: string }> = {
          NEW: { label: 'Новый', color: 'orange' },
          NOTIFIED: { label: 'Оповещен', color: 'gold' },
          PAID: { label: 'Оплачен', color: 'green' },
          REFUSED: { label: 'Отказ оплаты', color: 'red' },
          DISPUTED: { label: 'Оспаривается', color: 'purple' },
        };
        const item = map[st] || { label: st, color: 'default' };
        return (
          <Space orientation="vertical" size={2}>
            <Tag color={item.color}>{item.label}</Tag>
            {r.in_official_memo && <Tag color="magenta">В служебке СБ</Tag>}
          </Space>
        );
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
      key: 'actions',
      width: 150,
      render: (_: any, r: Fine) => (
        <Space size="small">
          {hasRole(['admin', 'dispatcher']) && (
            <>
              <Tooltip title="Редактировать">
                <Button size="small" icon={<EditOutlined />} onClick={() => handleOpenModal(r)} />
              </Tooltip>
              <Tooltip
                title={
                  r.status === 'PAID'
                    ? 'Оплаченный штраф не включается в служебку'
                    : r.in_official_memo
                      ? 'Нажмите, чтобы убрать из служебки СБ'
                      : 'Включить в служебку СБ'
                }
              >
                <Button
                  size="small"
                  type={r.in_official_memo ? 'primary' : 'default'}
                  danger={r.in_official_memo}
                  loading={togglingMemoId === r.id}
                  disabled={r.status === 'PAID' && !r.in_official_memo}
                  onClick={() => handleToggleMemo(r)}
                >
                  {r.in_official_memo ? 'В СБ ✓' : '+ СБ'}
                </Button>
              </Tooltip>
            </>
          )}
          {hasRole(['admin']) && (
            <Popconfirm title="Удалить штраф?" onConfirm={() => handleDeleteFine(r.id)} okText="Да" cancelText="Нет">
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
          <Col xs={24} sm={10} md={7}>
            <Input
              placeholder="Поиск по № протокола, авто, водителю..."
              prefix={<SearchOutlined />}
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              onPressEnter={loadData}
              allowClear
            />
          </Col>
          <Col xs={12} sm={6} md={4}>
            <Select
              placeholder="Статус оплаты"
              style={{ width: '100%' }}
              allowClear
              value={selectedStatus}
              onChange={(val) => {
                setSelectedStatus(val);
                if (val) setUnpaidOnly(false);
              }}
            >
              <Option value="NEW">Новый</Option>
              <Option value="NOTIFIED">Оповещен</Option>
              <Option value="PAID">Оплачен</Option>
              <Option value="REFUSED">Отказ оплаты</Option>
              <Option value="DISPUTED">Оспаривается</Option>
            </Select>
          </Col>
          <Col xs={12} sm={8} md={5}>
            <Space size={6}>
              <Text>Только в служебке СБ:</Text>
              <Switch checked={onlyMemo} onChange={setOnlyMemo} />
              <Tooltip title="Фильтр таблицы: показывает только штрафы, отмеченные кнопкой «СБ» — именно они попадут в выгрузку «Служебка в СБ (Excel)»">
                <QuestionCircleOutlined style={{ color: '#8c8c8c', cursor: 'help' }} />
              </Tooltip>
            </Space>
          </Col>
          <Col xs={24} sm={24} md={8} style={{ textAlign: 'right' }}>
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
                    Внести штраф
                  </Button>
                </>
              )}
              <Button
                icon={<DownloadOutlined />}
                loading={exportingAll}
                onClick={handleExportAllFines}
              >
                Выгрузить штрафы (Excel)
              </Button>
              <Button
                icon={<DownloadOutlined />}
                danger
                loading={exportingMemo}
                onClick={handleExportMemo}
              >
                Служебка в СБ ({memoCount})
              </Button>
              {hasRole(['admin', 'dispatcher']) && (
                <Popconfirm
                  title="Очистить список служебной записки?"
                  description="Все штрафы будут сняты из текущей служебки СБ, но останутся в общем реестре."
                  onConfirm={handleClearMemo}
                  okText="Очистить"
                  cancelText="Отмена"
                  disabled={memoCount === 0}
                >
                  <Tooltip title="Снять отметку СБ со всех штрафов перед формированием новой служебки">
                    <Button
                      icon={<ClearOutlined />}
                      loading={clearingMemo}
                      disabled={memoCount === 0}
                    >
                      Очистить список СБ
                    </Button>
                  </Tooltip>
                </Popconfirm>
              )}
            </Space>
          </Col>
        </Row>
      </Card>

      <Card>
        <div style={{ marginBottom: 12, display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
          <Space wrap>
            <Text strong>Всего штрафов в выборке: {fines.length}</Text>
            {unpaidOnly && <Tag color="purple">Фильтр: только неоплаченные</Tag>}
            <Tag color="red">
              Неоплачено: {fines.filter((f) => !f.is_not_our_car && f.status !== 'PAID').length} на сумму{' '}
              {formatCurrency(fines.filter((f) => !f.is_not_our_car && f.status !== 'PAID').reduce((s, f) => s + (f.amount || 0), 0))}
            </Tag>
          </Space>
          <Text type="secondary">При внесении штрафа водитель на дату нарушения определяется автоматически</Text>
        </div>
        <Table
          dataSource={fines}
          columns={columns}
          rowKey="id"
          loading={loading}
          scroll={{ x: 'max-content' }}
          pagination={{ pageSize: 25 }}
        />
      </Card>

      {/* Fine Modal */}
      <Modal
        title={editingFine ? `Редактирование штрафа: ${editingFine.notice_number}` : 'Внесение нового штрафа ПДД'}
        open={isModalOpen}
        onCancel={() => setIsModalOpen(false)}
        onOk={() => form.submit()}
        confirmLoading={saving}
        okText="Сохранить"
        cancelText="Отмена"
        width={680}
      >
        <Form
          form={form}
          layout="vertical"
          onFinish={handleSaveFine}
          onValuesChange={(changed) => {
            if (changed.status === 'PAID') {
              const updates: Record<string, any> = { in_official_memo: false };
              if (!form.getFieldValue('payment_date')) updates.payment_date = dayjs();
              form.setFieldsValue(updates);
            } else if (changed.status === 'NOTIFIED' && !form.getFieldValue('driver_notified_date')) {
              form.setFieldsValue({ driver_notified_date: dayjs() });
            }
          }}
        >
          <Row gutter={16}>
            <Col span={12}>
              <Form.Item name="vehicle_id" label="Автомобиль" rules={[{ required: true, message: 'Выберите автомобиль' }]}>
                <Select showSearch allowClear placeholder="Выберите ТС" optionFilterProp="children">
                  {vehicles.map((v) => (
                    <Option key={v.id} value={v.id}>
                      {v.plate_display} ({v.brand_model})
                    </Option>
                  ))}
                </Select>
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="notice_number" label="№ Протокола / Постановления" rules={[{ required: true, message: 'Введите номер' }]}>
                <Input placeholder="№ 267588231086795" />
              </Form.Item>
            </Col>
          </Row>

          <Row gutter={16}>
            <Col span={12}>
              <Form.Item name="violation_date" label="Дата нарушения">
                <DatePicker format="DD.MM.YYYY" style={{ width: '100%' }} />
              </Form.Item>
            </Col>
            <Col span={12} style={{ display: 'flex', alignItems: 'center', paddingTop: 8 }}>
              <Button icon={<RobotOutlined />} loading={detectingDriver} onClick={handleAutoDetect} type="dashed" style={{ width: '100%' }}>
                Автоопределение водителя
              </Button>
            </Col>
          </Row>

          {detectedDriverInfo && (
            <Alert title={detectedDriverInfo} type="info" showIcon style={{ marginBottom: 16 }} />
          )}

          <Form.Item name="driver_id" label="Ответственный водитель">
            <Select showSearch placeholder="Выберите водителя (или используйте автоопределение)" optionFilterProp="children" allowClear>
              {drivers.map((d) => (
                <Option key={d.id} value={d.id}>
                  {d.full_name} ({d.position}) {d.phone ? `- ${d.phone}` : ''}
                </Option>
              ))}
            </Select>
          </Form.Item>

          <Row gutter={16}>
            <Col span={8}>
              <Form.Item name="amount" label="Сумма штрафа (₸)">
                <Input type="number" placeholder="21625" />
              </Form.Item>
            </Col>
            <Col span={8}>
              <Form.Item name="status" label="Статус">
                <Select>
                  <Option value="NEW">Новый</Option>
                  <Option value="NOTIFIED">Оповещен</Option>
                  <Option value="PAID">Оплачен</Option>
                  <Option value="REFUSED">Отказ оплаты</Option>
                  <Option value="DISPUTED">Оспаривается</Option>
                </Select>
              </Form.Item>
            </Col>
            <Col span={8}>
              <Form.Item name="payment_date" label="Дата оплаты">
                <DatePicker format="DD.MM.YYYY" style={{ width: '100%' }} />
              </Form.Item>
            </Col>
          </Row>

          <Row gutter={16}>
            <Col span={12}>
              <Form.Item name="accounting_date" label="Дата получения от бухгалтерии">
                <DatePicker format="DD.MM.YYYY" style={{ width: '100%' }} />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="driver_notified_date" label="Дата оповещения водителя">
                <DatePicker format="DD.MM.YYYY" style={{ width: '100%' }} />
              </Form.Item>
            </Col>
          </Row>

          <Row gutter={16}>
            <Col span={12}>
              <Form.Item name="in_official_memo" valuePropName="checked">
                <Checkbox>Включить в служебную записку для СБ</Checkbox>
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="is_not_our_car" valuePropName="checked">
                <Checkbox>Ошибочный (не наше авто)</Checkbox>
              </Form.Item>
            </Col>
          </Row>

          <Form.Item name="notes" label="Примечания диспетчера">
            <Input.TextArea rows={2} placeholder="Отказ от оплаты, не выходит в Kaspi, передан чек..." />
          </Form.Item>
        </Form>
      </Modal>

      <ExcelImportModal
        open={isImportOpen}
        entity="fines"
        onClose={() => setIsImportOpen(false)}
        onSuccess={loadData}
      />
    </div>
  );
};
