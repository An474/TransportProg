import React, { useState, useEffect, useCallback } from 'react';
import {
  Modal, Steps, Upload, Button, Space, Select, InputNumber,
  Radio, DatePicker, Checkbox, Collapse, Table, Tag, Alert,
  Result, Typography, Statistic, Row, Col, message, Divider
} from 'antd';
import {
  InboxOutlined, FileExcelOutlined, DownloadOutlined,
  CheckCircleOutlined, WarningOutlined, CloseCircleOutlined,
  SyncOutlined
} from '@ant-design/icons';
import dayjs, { Dayjs } from 'dayjs';
import { apiClient } from '../api/client';

const { Text } = Typography;
const { Dragger } = Upload;
const { Option } = Select;

export type ImportEntity =
  | 'vehicles'
  | 'drivers'
  | 'assignments'
  | 'waybills'
  | 'fines'
  | 'maintenance'
  | 'fuel';

interface ExcelImportModalProps {
  open: boolean;
  entity: ImportEntity;
  onClose: () => void;
  onSuccess: () => void;
}

interface FieldMeta {
  key: string;
  label: string;
  required: boolean;
  description: string;
  example: string;
}

interface HeaderColumn {
  col_index: number;
  col_letter: string;
  title: string;
  sample: string | null;
}

interface PreviewRow {
  row_num: number;
  action: 'create' | 'update' | 'skip' | 'error';
  key: string;
  summary: string;
  errors: string[];
  warnings: string[];
}

interface InspectResponse {
  entity: string;
  label: string;
  sheets: string[];
  selected_sheet: string;
  header_row: number;
  headers: HeaderColumn[];
  mapping: Record<string, number | null>;
  detected_period_month: string | null;
  summary: {
    total_rows: number;
    valid_create: number;
    valid_update: number;
    skipped_empty: number;
    error_rows: number;
    warning_rows: number;
  };
  preview_rows: PreviewRow[];
}

interface CommitResponse {
  entity: string;
  sheet: string;
  created: number;
  updated: number;
  skipped: number;
  errors_count: number;
  created_drivers_count: number;
  error_details: Array<{ row_num: number; key: string; errors: string[] }>;
}

const ENTITY_TITLES: Record<ImportEntity, string> = {
  vehicles: 'Импорт автопарка из Excel',
  drivers: 'Импорт водителей из Excel',
  assignments: 'Импорт закреплений и пересадок из Excel',
  waybills: 'Импорт путевых листов из Excel',
  fines: 'Импорт штрафов ПДД из Excel',
  maintenance: 'Импорт ТО и ремонтов из Excel',
  fuel: 'Импорт ГСМ и пробега из Excel',
};

export const ExcelImportModal: React.FC<ExcelImportModalProps> = ({
  open,
  entity,
  onClose,
  onSuccess,
}) => {
  const [step, setStep] = useState(0);
  const [fieldsMeta, setFieldsMeta] = useState<FieldMeta[]>([]);
  const [file, setFile] = useState<File | null>(null);
  const [inspecting, setInspecting] = useState(false);
  const [committing, setCommitting] = useState(false);
  const [downloadingTemplate, setDownloadingTemplate] = useState(false);

  const [inspectData, setInspectData] = useState<InspectResponse | null>(null);
  const [selectedSheet, setSelectedSheet] = useState<string | undefined>();
  const [headerRow, setHeaderRow] = useState<number>(1);
  const [mapping, setMapping] = useState<Record<string, number | null>>({});
  const [mode, setMode] = useState<'upsert' | 'create_only'>('upsert');
  const [defaultPeriod, setDefaultPeriod] = useState<Dayjs | null>(null);
  const [createMissingDrivers, setCreateMissingDrivers] = useState(true);
  const [commitResult, setCommitResult] = useState<CommitResponse | null>(null);
  const [collapseKeys, setCollapseKeys] = useState<string[]>([]);

  const resetState = useCallback(() => {
    setStep(0);
    setFile(null);
    setInspectData(null);
    setSelectedSheet(undefined);
    setHeaderRow(1);
    setMapping({});
    setMode('upsert');
    setDefaultPeriod(null);
    setCreateMissingDrivers(true);
    setCommitResult(null);
  }, []);

  useEffect(() => {
    if (open) {
      resetState();
      apiClient
        .getImportMeta(entity)
        .then((res) => setFieldsMeta(res.fields || []))
        .catch(() => setFieldsMeta([]));
    }
  }, [open, entity, resetState]);

  const runInspect = useCallback(
    async (
      targetFile: File,
      opts?: {
        sheetName?: string;
        hdrRow?: number;
        customMapping?: Record<string, number | null>;
        importMode?: 'upsert' | 'create_only';
        periodMonth?: Dayjs | null;
        resetPeriodFromDetected?: boolean;
        autoCreateDrivers?: boolean;
      }
    ) => {
      setInspecting(true);
      try {
        const effPeriod = opts?.resetPeriodFromDetected
          ? undefined
          : (opts?.periodMonth !== undefined ? opts.periodMonth : defaultPeriod)?.format('YYYY-MM');
        const res: InspectResponse = await apiClient.inspectImport(entity, targetFile, {
          sheet_name: opts?.sheetName,
          header_row: opts?.hdrRow,
          mapping_json: opts?.customMapping ? JSON.stringify(opts.customMapping) : undefined,
          mode: opts?.importMode ?? mode,
          default_period_month: effPeriod,
          create_missing_drivers: opts?.autoCreateDrivers ?? createMissingDrivers,
        });
        setInspectData(res);
        setSelectedSheet(res.selected_sheet);
        setHeaderRow(res.header_row);
        setMapping(res.mapping || {});
        if (opts?.resetPeriodFromDetected) {
          setDefaultPeriod(res.detected_period_month ? dayjs(res.detected_period_month + '-01') : null);
        } else if (opts?.periodMonth === undefined && !defaultPeriod && res.detected_period_month) {
          setDefaultPeriod(dayjs(res.detected_period_month + '-01'));
        }
        const hasMissingReq = fieldsMeta.some(
          (f) => f.required && (res.mapping?.[f.key] === null || res.mapping?.[f.key] === undefined)
        );
        if (hasMissingReq) {
          setCollapseKeys(['mapping']);
        }
        setStep(1);
      } catch (err: any) {
        message.error(err.response?.data?.detail || 'Не удалось прочитать файл Excel');
      } finally {
        setInspecting(false);
      }
    },
    [entity, mode, defaultPeriod, createMissingDrivers, fieldsMeta]
  );

  const handleDownloadTemplate = async () => {
    setDownloadingTemplate(true);
    try {
      await apiClient.downloadImportTemplate(entity, `Template_${entity}.xlsx`);
      message.success('Шаблон Excel скачан');
    } catch {
      message.error('Ошибка скачивания шаблона');
    } finally {
      setDownloadingTemplate(false);
    }
  };

  const handleFileChosen = (chosenFile: File) => {
    const ext = chosenFile.name.split('.').pop()?.toLowerCase();
    if (!ext || !['xlsx', 'xlsm'].includes(ext)) {
      message.error('Поддерживаются только файлы Excel (.xlsx, .xlsm)');
      return false;
    }
    setFile(chosenFile);
    setDefaultPeriod(null);
    runInspect(chosenFile, { importMode: mode, autoCreateDrivers: createMissingDrivers });
    return false;
  };

  const handleMappingChange = (fieldKey: string, colIdx: number | null) => {
    if (!file) return;
    const nextMapping = { ...mapping, [fieldKey]: colIdx ?? null };
    setMapping(nextMapping);
    runInspect(file, {
      sheetName: selectedSheet,
      hdrRow: headerRow,
      customMapping: nextMapping,
      importMode: mode,
      periodMonth: defaultPeriod,
      autoCreateDrivers: createMissingDrivers,
    });
  };

  const handleCommit = async () => {
    if (!file) return;
    setCommitting(true);
    try {
      const res: CommitResponse = await apiClient.commitImport(entity, file, {
        sheet_name: selectedSheet,
        header_row: headerRow,
        mapping_json: JSON.stringify(mapping),
        mode,
        default_period_month: defaultPeriod ? defaultPeriod.format('YYYY-MM') : undefined,
        create_missing_drivers: createMissingDrivers,
      });
      setCommitResult(res);
      setStep(2);
      if (res.created > 0 || res.updated > 0) {
        onSuccess();
      }
    } catch (err: any) {
      message.error(err.response?.data?.detail || 'Ошибка при сохранении импорта');
    } finally {
      setCommitting(false);
    }
  };

  const missingRequired = fieldsMeta
    .filter((f) => f.required && (mapping[f.key] === null || mapping[f.key] === undefined))
    .map((f) => f.label);

  const actionTag = (act: PreviewRow['action']) => {
    if (act === 'create') return <Tag color="green">Создать</Tag>;
    if (act === 'update') return <Tag color="blue">Обновить</Tag>;
    if (act === 'error') return <Tag color="red">Ошибка</Tag>;
    return <Tag color="default">Пропуск</Tag>;
  };

  const previewColumns = [
    {
      title: 'Стр.',
      dataIndex: 'row_num',
      width: 65,
      render: (v: number) => <Text type="secondary">#{v}</Text>,
    },
    {
      title: 'Действие',
      dataIndex: 'action',
      width: 105,
      render: (act: PreviewRow['action']) => actionTag(act),
    },
    {
      title: 'Ключ / Запись',
      dataIndex: 'key',
      width: 210,
      render: (v: string) => <Text strong>{v}</Text>,
    },
    {
      title: 'Распознанные данные',
      dataIndex: 'summary',
      ellipsis: true,
    },
    {
      title: 'Примечания / ошибки',
      width: 260,
      render: (_: any, r: PreviewRow) => (
        <Space orientation="vertical" size={2}>
          {r.errors.map((e, idx) => (
            <Text key={`e-${idx}`} type="danger" style={{ fontSize: 12 }}>
              <CloseCircleOutlined /> {e}
            </Text>
          ))}
          {r.warnings.map((w, idx) => (
            <Text key={`w-${idx}`} type="warning" style={{ fontSize: 12 }}>
              <WarningOutlined /> {w}
            </Text>
          ))}
        </Space>
      ),
    },
  ];

  const canCommit = Boolean(
    inspectData &&
      (inspectData.summary.valid_create > 0 || inspectData.summary.valid_update > 0) &&
      !inspecting
  );

  return (
    <Modal
      title={
        <Space>
          <FileExcelOutlined style={{ color: '#16a34a' }} />
          <span>{ENTITY_TITLES[entity]}</span>
        </Space>
      }
      open={open}
      onCancel={onClose}
      width={980}
      destroyOnHidden
      footer={
        step === 0 ? (
          <Button onClick={onClose}>Закрыть</Button>
        ) : step === 1 ? (
          <Space style={{ width: '100%', justifyContent: 'space-between' }}>
            <Button onClick={() => setStep(0)} disabled={committing}>
              Выбрать другой файл
            </Button>
            <Space>
              <Button onClick={onClose} disabled={committing}>
                Отмена
              </Button>
              <Button
                type="primary"
                loading={committing}
                disabled={!canCommit}
                onClick={handleCommit}
              >
                Импортировать ({(inspectData?.summary.valid_create || 0) + (inspectData?.summary.valid_update || 0)})
              </Button>
            </Space>
          </Space>
        ) : (
          <Button type="primary" onClick={onClose}>
            Готово
          </Button>
        )
      }
    >
      <Steps
        current={step}
        size="small"
        style={{ marginBottom: 20 }}
        items={[
          { title: 'Файл Excel' },
          { title: 'Колонки и предпросмотр' },
          { title: 'Результат' },
        ]}
      />

      {step === 0 && (
        <Space orientation="vertical" size="middle" style={{ width: '100%' }}>
          <Alert
            type="info"
            showIcon
            title="Поддержка как шаблонов, так и ваших рабочих Excel-таблиц"
            description={
              <Space orientation="vertical" size={6} style={{ width: '100%' }}>
                <span>
                  Система автоматически распознаёт листы, строку заголовков, госномера (включая кириллицу/латиницу), даты и телефоны.
                </span>
                <Button
                  icon={<DownloadOutlined />}
                  onClick={handleDownloadTemplate}
                  loading={downloadingTemplate}
                  size="small"
                >
                  Скачать чистый шаблон Excel (.xlsx)
                </Button>
              </Space>
            }
          />

          <Dragger
            accept=".xlsx,.xlsm"
            multiple={false}
            showUploadList={false}
            beforeUpload={handleFileChosen}
            disabled={inspecting}
          >
            <p className="ant-upload-drag-icon">
              {inspecting ? <SyncOutlined spin /> : <InboxOutlined />}
            </p>
            <p className="ant-upload-text">
              {inspecting
                ? 'Анализируем файл Excel...'
                : 'Нажмите или перетащите файл .xlsx / .xlsm в эту область'}
            </p>
            <p className="ant-upload-hint">
              Максимальный размер файла — 20 МБ. Сначала откроется предпросмотр без записи в базу.
            </p>
          </Dragger>
        </Space>
      )}

      {step === 1 && inspectData && (
        <Space orientation="vertical" size="middle" style={{ width: '100%' }}>
          <Row gutter={[12, 12]} align="middle">
            <Col xs={24} sm={8}>
              <Text type="secondary" style={{ fontSize: 12, display: 'block' }}>Лист Excel</Text>
              <Select
                showSearch
                optionFilterProp="children"
                style={{ width: '100%' }}
                value={selectedSheet}
                onChange={(val) => {
                  setSelectedSheet(val);
                  if (file) {
                    runInspect(file, {
                      sheetName: val,
                      importMode: mode,
                      resetPeriodFromDetected: true,
                      autoCreateDrivers: createMissingDrivers,
                    });
                  }
                }}
              >
                {inspectData.sheets.map((s) => (
                  <Option key={s} value={s}>{s}</Option>
                ))}
              </Select>
            </Col>

            <Col xs={12} sm={4}>
              <Text type="secondary" style={{ fontSize: 12, display: 'block' }}>Строка шапки</Text>
              <InputNumber
                min={1}
                max={30}
                style={{ width: '100%' }}
                value={headerRow}
                onChange={(val) => {
                  const r = Number(val) || 1;
                  setHeaderRow(r);
                  if (file) {
                    runInspect(file, {
                      sheetName: selectedSheet,
                      hdrRow: r,
                      importMode: mode,
                      periodMonth: defaultPeriod,
                      autoCreateDrivers: createMissingDrivers,
                    });
                  }
                }}
              />
            </Col>

            <Col xs={12} sm={12}>
              <Text type="secondary" style={{ fontSize: 12, display: 'block' }}>Режим совпадений</Text>
              <Radio.Group
                value={mode}
                onChange={(e) => {
                  const nextMode = e.target.value;
                  setMode(nextMode);
                  if (file) {
                    runInspect(file, {
                      sheetName: selectedSheet,
                      hdrRow: headerRow,
                      customMapping: mapping,
                      importMode: nextMode,
                      periodMonth: defaultPeriod,
                      autoCreateDrivers: createMissingDrivers,
                    });
                  }
                }}
              >
                <Radio.Button value="upsert">Создать и обновить</Radio.Button>
                <Radio.Button value="create_only">Только новые</Radio.Button>
              </Radio.Group>
            </Col>

            {entity === 'waybills' && (
              <Col xs={24} sm={8}>
                <Text type="secondary" style={{ fontSize: 12, display: 'block' }}>Период по умолчанию (месяц)</Text>
                <DatePicker
                  picker="month"
                  format="MM.YYYY"
                  style={{ width: '100%' }}
                  placeholder="Определять из листа"
                  value={defaultPeriod}
                  onChange={(d) => {
                    setDefaultPeriod(d);
                    if (file) {
                      runInspect(file, {
                        sheetName: selectedSheet,
                        hdrRow: headerRow,
                        customMapping: mapping,
                        importMode: mode,
                        periodMonth: d,
                        autoCreateDrivers: createMissingDrivers,
                      });
                    }
                  }}
                />
              </Col>
            )}

            {(entity === 'waybills' || entity === 'assignments') && (
              <Col xs={24} sm={16} style={{ paddingTop: 16 }}>
                <Checkbox
                  checked={createMissingDrivers}
                  onChange={(e) => {
                    const checked = e.target.checked;
                    setCreateMissingDrivers(checked);
                    if (file) {
                      runInspect(file, {
                        sheetName: selectedSheet,
                        hdrRow: headerRow,
                        customMapping: mapping,
                        importMode: mode,
                        periodMonth: defaultPeriod,
                        autoCreateDrivers: checked,
                      });
                    }
                  }}
                >
                  Автоматически создавать новых водителей, если их нет в справочнике
                </Checkbox>
              </Col>
            )}
          </Row>

          {missingRequired.length > 0 && (
            <Alert
              type="warning"
              showIcon
              title={`Не сопоставлены обязательные поля: ${missingRequired.join(', ')}`}
              description="Выберите соответствующие колонки в блоке «Сопоставление колонок» ниже."
            />
          )}

          <Collapse
            activeKey={collapseKeys}
            onChange={(keys) => setCollapseKeys(Array.isArray(keys) ? keys : [String(keys)])}
            items={[
              {
                key: 'mapping',
                label: `Сопоставление колонок (${Object.values(mapping).filter((v) => v !== null).length} из ${fieldsMeta.length})`,
                children: (
                  <Row gutter={[12, 8]}>
                    {fieldsMeta.map((f) => (
                      <Col xs={24} sm={12} md={8} key={f.key}>
                        <div style={{ fontSize: 12, marginBottom: 2 }}>
                          <Text strong={f.required}>
                            {f.label}{f.required ? ' *' : ''}
                          </Text>
                        </div>
                        <Select
                          allowClear
                          showSearch
                          optionFilterProp="children"
                          style={{ width: '100%' }}
                          placeholder="— Не импортировать —"
                          value={mapping[f.key] ?? undefined}
                          onChange={(v) => handleMappingChange(f.key, v ?? null)}
                        >
                          {inspectData.headers.map((h) => (
                            <Option key={h.col_index} value={h.col_index}>
                              [{h.col_letter}] {h.title}{h.sample ? ` (${h.sample.slice(0, 22)})` : ''}
                            </Option>
                          ))}
                        </Select>
                      </Col>
                    ))}
                  </Row>
                ),
              },
            ]}
          />

          <Row gutter={[12, 12]} style={{ background: '#f8fafc', padding: 12, borderRadius: 8 }}>
            <Col xs={12} sm={4}>
              <Statistic title="Всего строк" value={inspectData.summary.total_rows} />
            </Col>
            <Col xs={12} sm={5}>
              <Statistic title="Создать" value={inspectData.summary.valid_create} styles={{ content: { color: '#16a34a' } }} />
            </Col>
            <Col xs={12} sm={5}>
              <Statistic title="Обновить" value={inspectData.summary.valid_update} styles={{ content: { color: '#2563eb' } }} />
            </Col>
            <Col xs={12} sm={5}>
              <Statistic title="Пропуск" value={inspectData.summary.skipped_empty} styles={{ content: { color: '#64748b' } }} />
            </Col>
            <Col xs={12} sm={5}>
              <Statistic title="Ошибки" value={inspectData.summary.error_rows} styles={{ content: { color: '#dc2626' } }} />
            </Col>
          </Row>

          <Table
            size="small"
            rowKey="row_num"
            loading={inspecting}
            dataSource={inspectData.preview_rows}
            columns={previewColumns}
            pagination={{ pageSize: 8, showSizeChanger: false }}
            scroll={{ x: 'max-content', y: 270 }}
          />
        </Space>
      )}

      {step === 2 && commitResult && (
        <Result
          status={commitResult.errors_count > 0 && commitResult.created + commitResult.updated === 0 ? 'warning' : 'success'}
          icon={commitResult.errors_count > 0 && commitResult.created + commitResult.updated === 0 ? <WarningOutlined /> : <CheckCircleOutlined />}
          title={commitResult.errors_count > 0 && commitResult.created + commitResult.updated === 0 ? 'Записи не были импортированы' : 'Импорт выполнен'}
          subTitle={`Лист «${commitResult.sheet}» обработан`}
          extra={
            <Space orientation="vertical" style={{ width: '100%' }}>
              <Row gutter={16} justify="center">
                <Col>
                  <Statistic title="Создано" value={commitResult.created} styles={{ content: { color: '#16a34a' } }} />
                </Col>
                <Col>
                  <Statistic title="Обновлено" value={commitResult.updated} styles={{ content: { color: '#2563eb' } }} />
                </Col>
                <Col>
                  <Statistic title="Пропущено" value={commitResult.skipped} />
                </Col>
                <Col>
                  <Statistic title="Ошибок" value={commitResult.errors_count} styles={{ content: { color: '#dc2626' } }} />
                </Col>
              </Row>

              {commitResult.created_drivers_count > 0 && (
                <Alert
                  type="info"
                  showIcon
                  title={`Автоматически добавлено новых водителей в справочник: ${commitResult.created_drivers_count}`}
                />
              )}

              {commitResult.error_details.length > 0 && (
                <>
                  <Divider style={{ margin: '8px 0' }} />
                  <Table
                    size="small"
                    rowKey="row_num"
                    scroll={{ x: 'max-content' }}
                    pagination={{ pageSize: 5 }}
                    dataSource={commitResult.error_details}
                    columns={[
                      { title: 'Стр.', dataIndex: 'row_num', width: 70 },
                      { title: 'Ключ', dataIndex: 'key', width: 180 },
                      {
                        title: 'Причина',
                        dataIndex: 'errors',
                        render: (errs: string[]) => (
                          <Text type="danger">{errs.join('; ')}</Text>
                        ),
                      },
                    ]}
                  />
                </>
              )}
            </Space>
          }
        />
      )}
    </Modal>
  );
};
