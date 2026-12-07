import React, { useEffect, useState, useCallback } from 'react';
import {
  Card,
  Button,
  Table,
  Typography,
  Space,
  message,
  Alert,
  Tag,
  Input,
  Switch,
  Modal,
  Collapse,
  Tabs,
  Select,
  Upload,
  Statistic,
  Row,
  Col,
  Spin,
  Divider
} from 'antd';
import {
  CloudDownloadOutlined,
  PlusOutlined,
  DatabaseOutlined,
  CheckCircleOutlined,
  CloudUploadOutlined,
  SyncOutlined,
  GithubOutlined,
  CopyOutlined,
  SafetyCertificateOutlined,
  InfoCircleOutlined,
  DownloadOutlined,
  RollbackOutlined,
  InboxOutlined,
  FolderOpenOutlined,
  HistoryOutlined,
  ClockCircleOutlined,
  LockOutlined
} from '@ant-design/icons';
import { apiClient } from '../api/client';

const { Title, Text, Paragraph } = Typography;
const { Dragger } = Upload;
const { Option } = Select;

const GOOGLE_APPS_SCRIPT_TEMPLATE = `// ============================================================
// Google Apps Script для приема резервных копий Транспортного отдела
// ============================================================

function doPost(e) {
  try {
    var data = JSON.parse(e.postData.contents);
    var filename = data.filename || ("backup_" + Utilities.formatDate(new Date(), "GMT+5", "yyyy-MM-dd_HH-mm-ss") + ".zip");
    var base64Content = data.content;
    
    if (!base64Content) {
      return ContentService.createTextOutput(JSON.stringify({
        status: "error", 
        message: "No content provided"
      })).setMimeType(ContentService.MimeType.JSON);
    }
    
    // Декодируем файл из base64
    var decoded = Utilities.base64Decode(base64Content);
    var blob = Utilities.newBlob(decoded, "application/zip", filename);
    
    // Ищем или создаем папку "Резервные копии Транспорт" на Google Диске
    var folderName = "Резервные копии Транспорт";
    var folders = DriveApp.getFoldersByName(folderName);
    var targetFolder;
    
    if (folders.hasNext()) {
      targetFolder = folders.next();
    } else {
      targetFolder = DriveApp.createFolder(folderName);
    }
    
    // Сохраняем файл на ваш личный Google Диск
    var file = targetFolder.createFile(blob);
    
    // Храним последние 30 копий (старые автоматически отправляются в корзину)
    var allFiles = targetFolder.getFiles();
    var fileList = [];
    while (allFiles.hasNext()) {
      fileList.push(allFiles.next());
    }
    fileList.sort(function(a, b) {
      return b.getDateCreated().getTime() - a.getDateCreated().getTime();
    });
    if (fileList.length > 30) {
      for (var i = 30; i < fileList.length; i++) {
        fileList[i].setTrashed(true);
      }
    }
    
    return ContentService.createTextOutput(JSON.stringify({
      status: "ok",
      fileId: file.getId(),
      fileName: file.getName(),
      fileSize: file.getSize(),
      url: file.getUrl()
    })).setMimeType(ContentService.MimeType.JSON);
    
  } catch (err) {
    return ContentService.createTextOutput(JSON.stringify({
      status: "error",
      message: err.toString()
    })).setMimeType(ContentService.MimeType.JSON);
  }
}`;

export const BackupsPage: React.FC = () => {
  const [backups, setBackups] = useState<any[]>([]);
  const [loading, setLoading] = useState(false);
  const [creating, setCreating] = useState(false);

  // Google Drive Settings
  const [gdriveUrl, setGdriveUrl] = useState('');
  const [gdriveEnabled, setGdriveEnabled] = useState(false);
  const [savingSettings, setSavingSettings] = useState(false);
  const [testingGdrive, setTestingGdrive] = useState(false);
  const [lastGdriveStatus, setLastGdriveStatus] = useState<string | null>(null);

  // GitHub Update State
  const [checkingUpdate, setCheckingUpdate] = useState(false);
  const [updateInfo, setUpdateInfo] = useState<any>(null);
  const [applyingUpdate, setApplyingUpdate] = useState(false);
  const [autoUpdateEnabled, setAutoUpdateEnabled] = useState(false);
  const [autoUpdateHour, setAutoUpdateHour] = useState<number>(3);
  const [savingUpdateSettings, setSavingUpdateSettings] = useState(false);
  const [rollbacks, setRollbacks] = useState<any[]>([]);
  const [updateHistory, setUpdateHistory] = useState<any[]>([]);
  const [rollingBackFile, setRollingBackFile] = useState<string | null>(null);
  const [uploadUpdateFile, setUploadUpdateFile] = useState<File | null>(null);
  const [uploadingUpdate, setUploadingUpdate] = useState(false);
  const [restartingModal, setRestartingModal] = useState(false);
  const [restartTimeoutReached, setRestartTimeoutReached] = useState(false);
  const [restartTargetVersion, setRestartTargetVersion] = useState<string | null>(null);

  // Restore State
  const [backupDir, setBackupDir] = useState<string>('');
  const [restoreModalOpen, setRestoreModalOpen] = useState(false);
  const [restoreTab, setRestoreTab] = useState<'local' | 'upload'>('local');
  const [selectedRestoreFile, setSelectedRestoreFile] = useState<string | undefined>();
  const [uploadRestoreFile, setUploadRestoreFile] = useState<File | null>(null);
  const [restoring, setRestoring] = useState(false);

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const [data, settings, updSettings, rbData] = await Promise.all([
        apiClient.getBackups(),
        apiClient.getBackupSettings(),
        apiClient.getUpdateSettings().catch(() => null),
        apiClient.getRollbacks().catch(() => null),
      ]);
      setBackups(data);

      setGdriveUrl(settings.google_drive_webhook_url || '');
      setGdriveEnabled(Boolean(settings.google_drive_enabled));
      if (settings.backup_dir) {
        setBackupDir(settings.backup_dir);
      }
      if (settings.last_google_drive_status) {
        setLastGdriveStatus(`${settings.last_google_drive_backup || ''}: ${settings.last_google_drive_status}`);
      }
      if (updSettings) {
        setAutoUpdateEnabled(Boolean(updSettings.auto_update_enabled));
        setAutoUpdateHour(Number(updSettings.auto_update_hour ?? 3));
        if (Array.isArray(updSettings.history)) {
          setUpdateHistory(updSettings.history);
        }
      }
      if (rbData) {
        setRollbacks(rbData.rollbacks || []);
        if (Array.isArray(rbData.history)) {
          setUpdateHistory(rbData.history);
        }
      }
    } catch {
      message.error('Ошибка загрузки данных');
    } finally {
      setLoading(false);
    }
  }, []);

  const checkForUpdatesQuietly = useCallback(async () => {
    try {
      const res = await apiClient.checkUpdates(false);
      setUpdateInfo(res);
    } catch {
      // Quiet fail on auto-check
    }
  }, []);

  useEffect(() => {
    loadData();
    checkForUpdatesQuietly();
  }, [loadData, checkForUpdatesQuietly]);

  const waitForRestartAndReload = async (targetVersion?: string | null) => {
    setRestartTargetVersion(targetVersion || null);
    setRestartTimeoutReached(false);
    setRestartingModal(true);

    // Give current process ~2s to finish response & exit via SIGTERM before polling systemd restart
    await new Promise((resolve) => setTimeout(resolve, 2200));

    for (let attempt = 0; attempt < 30; attempt++) {
      try {
        const health = await apiClient.getHealth();
        if (health?.status === 'ok') {
          message.success(
            targetVersion
              ? `Сервер перезапущен и работает на версии v${health.version || targetVersion}`
              : 'Сервер успешно перезапущен!'
          );
          setRestartingModal(false);
          window.location.reload();
          return;
        }
      } catch {
        // Server still restarting; wait and retry
      }
      await new Promise((resolve) => setTimeout(resolve, 1500));
    }

    setRestartTimeoutReached(true);
  };

  const handlePostApplyResult = async (res: any) => {
    await loadData();
    if (res?.restarting) {
      await waitForRestartAndReload(res.to_version);
      return;
    }

    Modal.success({
      title: 'Файлы программы обновлены',
      width: 520,
      okText: 'Перезагрузить страницу',
      onOk: () => window.location.reload(),
      content: (
        <Space orientation="vertical" size="small" style={{ width: '100%', marginTop: 8 }}>
          <Text>
            {res?.message || 'Обновление применено.'}
          </Text>
          {res?.to_version && (
            <Text>
              Установлена версия: <Tag color="blue">v{res.to_version}</Tag>
            </Text>
          )}
          {res?.backup_created && (
            <Text type="secondary" style={{ fontSize: 12 }}>
              Резервная копия БД: {res.backup_created}
            </Text>
          )}
          {res?.rollback_snapshot && (
            <Text type="secondary" style={{ fontSize: 12 }}>
              Снимок для отката: {res.rollback_snapshot}
            </Text>
          )}
          <Alert
            type="info"
            showIcon
            title="В локальном режиме (без systemd/Docker) перезапустите сервер вручную для применения бэкенда."
          />
        </Space>
      ),
    });
  };

  const handleManualCheckUpdates = async () => {
    setCheckingUpdate(true);
    try {
      const res = await apiClient.checkUpdates(true);
      setUpdateInfo(res);
      if (res.error) {
        message.warning(res.error);
      } else if (res.has_update) {
        message.info(`Доступна новая версия: v${res.latest_version}`);
      } else {
        message.success('У вас установлена самая актуальная версия программы!');
      }
    } catch {
      message.error('Не удалось связаться с GitHub для проверки обновлений');
    } finally {
      setCheckingUpdate(false);
    }
  };

  const handleApplyUpdate = () => {
    Modal.confirm({
      title: 'Подтверждение обновления программы',
      icon: <SafetyCertificateOutlined style={{ color: '#52c41a' }} />,
      width: 560,
      content: (
        <Space orientation="vertical" size="small" style={{ width: '100%' }}>
          <Paragraph style={{ marginBottom: 4 }}>
            Система скачает релиз <b>v{updateInfo?.latest_version}</b> из репозитория{' '}
            <code>{updateInfo?.github_repo || 'An474/TransportProg'}</code>.
          </Paragraph>
          <Paragraph type="success" style={{ marginBottom: 0 }}>
            <b>Гарантии безопасности:</b>
            <br />• Проверка контрольной суммы SHA-256 и синтаксиса Python перед установкой;
            <br />• Автоматический бэкап БД в <code>Backups/</code> и снимок текущей версии для отката;
            <br />• При работе на сервере (systemd / Docker) сервис перезапустится автоматически.
          </Paragraph>
        </Space>
      ),
      okText: 'Обновить сейчас',
      cancelText: 'Отмена',
      onOk: async () => {
        setApplyingUpdate(true);
        try {
          const res = await apiClient.applyUpdate({ download_url: updateInfo?.download_url });
          await handlePostApplyResult(res);
        } catch (e: any) {
          message.error(e.response?.data?.detail || 'Ошибка при обновлении программы');
        } finally {
          setApplyingUpdate(false);
        }
      },
    });
  };

  const handleUploadUpdate = () => {
    if (!uploadUpdateFile) return;
    Modal.confirm({
      title: 'Установить обновление из локального файла?',
      icon: <SafetyCertificateOutlined style={{ color: '#1677ff' }} />,
      content: (
        <Space orientation="vertical" size="small">
          <Text>
            Файл: <Text strong>{uploadUpdateFile.name}</Text> (
            {Math.round(uploadUpdateFile.size / 1024)} КБ)
          </Text>
          <Text type="secondary">
            Перед установкой будет создан бэкап БД и снимок текущей версии для отката.
          </Text>
        </Space>
      ),
      okText: 'Установить',
      cancelText: 'Отмена',
      onOk: async () => {
        setUploadingUpdate(true);
        try {
          const res = await apiClient.uploadUpdateZip(uploadUpdateFile);
          setUploadUpdateFile(null);
          await handlePostApplyResult(res);
        } catch (e: any) {
          message.error(e.response?.data?.detail || 'Ошибка установки обновления из файла');
        } finally {
          setUploadingUpdate(false);
        }
      },
    });
  };

  const handleRollback = (record: any) => {
    Modal.confirm({
      title: `Откатить код к версии v${record.version}?`,
      icon: <RollbackOutlined style={{ color: '#fa8c16' }} />,
      content: (
        <Text>
          Будут восстановлены файлы приложения и фронтенда из снимка <Text code>{record.filename}</Text>.
          База данных сохранится без изменений (дополнительно создастся бэкап БД).
        </Text>
      ),
      okText: 'Откатить версию',
      okButtonProps: { danger: true },
      cancelText: 'Отмена',
      onOk: async () => {
        setRollingBackFile(record.filename);
        try {
          const res = await apiClient.rollbackVersion(record.filename);
          await handlePostApplyResult(res);
        } catch (e: any) {
          message.error(e.response?.data?.detail || 'Не удалось выполнить откат версии');
        } finally {
          setRollingBackFile(null);
        }
      },
    });
  };

  const handleSaveUpdateSettings = async () => {
    setSavingUpdateSettings(true);
    try {
      await apiClient.saveUpdateSettings({
        auto_update_enabled: autoUpdateEnabled,
        auto_update_hour: autoUpdateHour,
      });
      message.success('Настройки автообновления сохранены');
    } catch (e: any) {
      message.error(e.response?.data?.detail || 'Не удалось сохранить настройки автообновления');
    } finally {
      setSavingUpdateSettings(false);
    }
  };

  const handleCreateBackup = async () => {
    setCreating(true);
    try {
      const res = await apiClient.createBackup();
      message.success(res.message || 'Резервная копия успешно создана!');
      if (res.google_drive?.status === 'ok') {
        message.success('Копия также успешно отправлена на ваш Google Диск!');
      }
      loadData();
    } catch (e: any) {
      message.error(e.response?.data?.detail || 'Ошибка создания резервной копии');
    } finally {
      setCreating(false);
    }
  };

  const handleSaveGdriveSettings = async (): Promise<boolean> => {
    setSavingSettings(true);
    try {
      await apiClient.saveBackupSettings({
        google_drive_webhook_url: gdriveUrl.trim(),
        google_drive_enabled: gdriveEnabled
      });
      message.success('Настройки Google Диска сохранены');
      return true;
    } catch (e: any) {
      message.error(e.response?.data?.detail || 'Не удалось сохранить настройки');
      return false;
    } finally {
      setSavingSettings(false);
    }
  };

  const handleTestGoogleDrive = async () => {
    if (!gdriveUrl) {
      message.warning('Сначала укажите URL Webhook Google Apps Script');
      return;
    }
    setTestingGdrive(true);
    try {
      const savedOk = await handleSaveGdriveSettings();
      if (!savedOk) return;
      const res = await apiClient.testGoogleDrive();
      message.success(res.message);
      loadData();
    } catch (e: any) {
      message.error(e.response?.data?.detail || 'Ошибка отправки на Google Диск');
    } finally {
      setTestingGdrive(false);
    }
  };

  const openRestoreModal = (presetFilename?: string) => {
    setRestoreTab('local');
    setUploadRestoreFile(null);
    setSelectedRestoreFile(presetFilename || backups[0]?.filename);
    setRestoreModalOpen(true);
  };

  const handleConfirmRestore = async () => {
    if (restoreTab === 'local' && !selectedRestoreFile) {
      message.warning('Выберите файл резервной копии из списка');
      return;
    }
    if (restoreTab === 'upload' && !uploadRestoreFile) {
      message.warning('Выберите файл .zip или .db для загрузки');
      return;
    }

    setRestoring(true);
    try {
      const res =
        restoreTab === 'local'
          ? await apiClient.restoreBackup(selectedRestoreFile!)
          : await apiClient.restoreBackupUpload(uploadRestoreFile!);

      setRestoreModalOpen(false);
      await loadData();

      Modal.success({
        title: 'Данные успешно восстановлены!',
        width: 560,
        okText: 'Перезагрузить программу',
        onOk: () => window.location.reload(),
        content: (
          <Space orientation="vertical" style={{ width: '100%', marginTop: 8 }}>
            <Text>
              Источник: <Text strong>{res.restored_from}</Text>
            </Text>
            {res.pre_restore_backup && (
              <Alert
                type="info"
                showIcon
                title={`Создана страховочная копия текущего состояния: ${res.pre_restore_backup}`}
              />
            )}
            {res.counts && (
              <Row gutter={[12, 8]} style={{ background: '#f8fafc', padding: 10, borderRadius: 8 }}>
                <Col span={8}><Statistic title="Авто" value={res.counts.vehicles} /></Col>
                <Col span={8}><Statistic title="Водители" value={res.counts.drivers} /></Col>
                <Col span={8}><Statistic title="Путевые" value={res.counts.waybills} /></Col>
                <Col span={8}><Statistic title="Штрафы" value={res.counts.fines} /></Col>
                <Col span={8}><Statistic title="ТО / ремонт" value={res.counts.maintenance} /></Col>
                <Col span={8}><Statistic title="ГСМ" value={res.counts.fuel} /></Col>
              </Row>
            )}
            <Text type="secondary" style={{ fontSize: 12 }}>
              Нажмите «Перезагрузить программу», чтобы обновить все открытые разделы.
            </Text>
          </Space>
        ),
      });
    } catch (e: any) {
      message.error(e.response?.data?.detail || 'Не удалось восстановить данные из резервной копии');
    } finally {
      setRestoring(false);
    }
  };

  const copyScriptToClipboard = async () => {
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(GOOGLE_APPS_SCRIPT_TEMPLATE);
      } else {
        const ta = document.createElement('textarea');
        ta.value = GOOGLE_APPS_SCRIPT_TEMPLATE;
        ta.style.position = 'fixed';
        ta.style.opacity = '0';
        document.body.appendChild(ta);
        ta.select();
        document.execCommand('copy');
        document.body.removeChild(ta);
      }
      message.success('Код скрипта скопирован в буфер обмена!');
    } catch {
      message.error('Не удалось скопировать код в буфер обмена');
    }
  };

  const handleDownloadBackup = async (filename: string) => {
    try {
      await apiClient.downloadFile(`/backup/download/${encodeURIComponent(filename)}`, filename);
    } catch {
      message.error('Ошибка при скачивании архива резервной копии');
    }
  };

  const columns = [
    {
      title: 'Имя архивного файла',
      dataIndex: 'filename',
      key: 'filename',
      render: (name: string) => (
        <Space>
          <DatabaseOutlined style={{ color: '#1677ff' }} />
          <Text strong>{name}</Text>
        </Space>
      ),
    },
    {
      title: 'Размер',
      dataIndex: 'size_kb',
      key: 'size_kb',
      render: (size: number) => <Tag color="blue">{size} КБ</Tag>,
    },
    {
      title: 'Дата и время создания',
      dataIndex: 'created_at',
      key: 'created_at',
      render: (d: string) => d,
    },
    {
      title: 'Статус архива',
      key: 'status',
      render: () => <Tag color="success" icon={<CheckCircleOutlined />}>Локально сохранен</Tag>,
    },
    {
      title: 'Действия',
      key: 'actions',
      render: (_: any, record: any) => (
        <Space size="small">
          <Button
            size="small"
            icon={<RollbackOutlined />}
            onClick={() => openRestoreModal(record.filename)}
          >
            Восстановить
          </Button>
          <Button
            size="small"
            icon={<DownloadOutlined />}
            onClick={() => handleDownloadBackup(record.filename)}
          >
            Скачать
          </Button>
        </Space>
      ),
    },
  ];

  return (
    <div style={{ maxWidth: 1200, margin: '0 auto' }}>
      {/* 1. Header Card */}
      <Card style={{ marginBottom: 16 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
          <div>
            <Title level={4} style={{ margin: 0 }}>Резервное копирование и Обновление системы</Title>
            <Text type="secondary">Гарантия сохранности данных автопарка и обновление программы в 1 клик</Text>
          </div>
          <Space wrap>
            <Button
              icon={<RollbackOutlined />}
              size="large"
              onClick={() => openRestoreModal()}
            >
              Восстановить данные
            </Button>
            <Button
              type="primary"
              icon={<PlusOutlined />}
              loading={creating}
              onClick={handleCreateBackup}
              size="large"
            >
              Создать резервную копию сейчас
            </Button>
          </Space>
        </div>
      </Card>

      {/* 2. GitHub 1-Click Update Card */}
      <Card
        style={{ marginBottom: 16, borderColor: updateInfo?.has_update ? '#52c41a' : '#d9d9d9' }}
        title={
          <Space wrap>
            <GithubOutlined style={{ fontSize: 20 }} />
            <span>Обновление программы и откат версий</span>
            <Tag color="cyan">Репозиторий: {updateInfo?.github_repo || 'An474/TransportProg'}</Tag>
            {updateInfo?.github_token_configured ? (
              <Tag icon={<LockOutlined />} color="purple">Приватный (токен)</Tag>
            ) : (
              <Tag color="default">Публичный доступ</Tag>
            )}
            {updateInfo?.can_auto_restart ? (
              <Tag color="success">Автоперезапуск активен</Tag>
            ) : (
              <Tag color="warning">Локальный режим (ручной рестарт)</Tag>
            )}
          </Space>
        }
        extra={
          <Button
            icon={<SyncOutlined spin={checkingUpdate} />}
            onClick={handleManualCheckUpdates}
            loading={checkingUpdate}
          >
            Проверить обновления
          </Button>
        }
      >
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
          <div>
            <Space orientation="vertical" size={4}>
              <Space wrap>
                <Text>Текущая версия:</Text>
                <Tag color="blue" style={{ fontSize: 13, fontWeight: 600 }}>v{updateInfo?.current_version || '1.0.0'}</Tag>
                {updateInfo?.latest_version && (
                  <>
                    <Text>Версия на GitHub:</Text>
                    <Tag color={updateInfo?.has_update ? 'success' : 'default'} style={{ fontSize: 13, fontWeight: 600 }}>
                      v{updateInfo?.latest_version}
                    </Tag>
                  </>
                )}
                {updateInfo?.sha256_available && (
                  <Tag icon={<SafetyCertificateOutlined />} color="green">SHA-256</Tag>
                )}
              </Space>
              <Text type="secondary">
                {updateInfo?.has_update
                  ? 'Доступно свежее обновление с исправлениями и новыми возможностями.'
                  : 'У вас установлена последняя доступная версия программы.'}
                {updateInfo?.last_checked_at ? ` • Проверено: ${updateInfo.last_checked_at}` : ''}
              </Text>
            </Space>
          </div>

          {updateInfo?.has_update && (
            <Button
              type="primary"
              size="large"
              style={{ background: '#52c41a', borderColor: '#52c41a', height: 44, fontWeight: 600 }}
              icon={<CloudDownloadOutlined />}
              loading={applyingUpdate}
              onClick={handleApplyUpdate}
            >
              Обновить до v{updateInfo?.latest_version}
            </Button>
          )}
        </div>

        {updateInfo?.error && (
          <Alert
            title="Ошибка проверки обновлений"
            description={updateInfo.error}
            type="warning"
            showIcon
            style={{ marginTop: 12 }}
          />
        )}

        {updateInfo?.has_update && updateInfo?.release_notes && (
          <Alert
            title={`Что нового в версии v${updateInfo?.latest_version}:`}
            description={<div style={{ whiteSpace: 'pre-wrap' }}>{updateInfo?.release_notes}</div>}
            type="info"
            showIcon
            style={{ marginTop: 12 }}
          />
        )}

        <Divider style={{ margin: '16px 0 8px' }} />

        <Tabs
          size="small"
          items={[
            {
              key: 'auto',
              label: (
                <Space size={4}>
                  <ClockCircleOutlined />
                  <span>Автообновление</span>
                </Space>
              ),
              children: (
                <Space wrap size="middle" style={{ paddingTop: 4 }}>
                  <Space>
                    <Switch
                      checked={autoUpdateEnabled}
                      onChange={setAutoUpdateEnabled}
                    />
                    <Text>Проверять и устанавливать обновления автоматически ночью</Text>
                  </Space>
                  <Space>
                    <Text type="secondary">Время запуска:</Text>
                    <Select
                      value={autoUpdateHour}
                      onChange={setAutoUpdateHour}
                      disabled={!autoUpdateEnabled}
                      style={{ width: 110 }}
                      options={Array.from({ length: 24 }, (_, h) => ({
                        value: h,
                        label: `${String(h).padStart(2, '0')}:15`,
                      }))}
                    />
                  </Space>
                  <Button
                    type="primary"
                    ghost
                    loading={savingUpdateSettings}
                    onClick={handleSaveUpdateSettings}
                  >
                    Сохранить
                  </Button>
                </Space>
              ),
            },
            {
              key: 'offline',
              label: (
                <Space size={4}>
                  <InboxOutlined />
                  <span>Загрузить update.zip (оффлайн)</span>
                </Space>
              ),
              children: (
                <Space orientation="vertical" size="small" style={{ width: '100%', paddingTop: 4 }}>
                  <Dragger
                    accept=".zip"
                    multiple={false}
                    showUploadList={false}
                    beforeUpload={(f) => {
                      if (!f.name.toLowerCase().endsWith('.zip')) {
                        message.error('Поддерживается только архив update.zip (.zip)');
                        return false;
                      }
                      setUploadUpdateFile(f);
                      return false;
                    }}
                  >
                    <p className="ant-upload-drag-icon">
                      <InboxOutlined />
                    </p>
                    <p className="ant-upload-text">
                      {uploadUpdateFile
                        ? `Выбран пакет: ${uploadUpdateFile.name} (${Math.round(uploadUpdateFile.size / 1024)} КБ)`
                        : 'Перетащите сюда файл update.zip, если у сервера нет доступа к GitHub'}
                    </p>
                  </Dragger>
                  <Button
                    type="primary"
                    icon={<CloudUploadOutlined />}
                    disabled={!uploadUpdateFile}
                    loading={uploadingUpdate}
                    onClick={handleUploadUpdate}
                  >
                    Установить обновление из файла
                  </Button>
                </Space>
              ),
            },
            {
              key: 'rollback',
              label: (
                <Space size={4}>
                  <HistoryOutlined />
                  <span>Откат и история ({rollbacks.length})</span>
                </Space>
              ),
              children: (
                <Space orientation="vertical" size="middle" style={{ width: '100%', paddingTop: 4 }}>
                  <div>
                    <Text strong style={{ display: 'block', marginBottom: 8 }}>
                      Снимки кода для отката (хранятся последние 3 версии)
                    </Text>
                    <Table
                      size="small"
                      pagination={false}
                      rowKey="filename"
                      dataSource={rollbacks}
                      locale={{ emptyText: 'Снимки появятся автоматически после первого обновления' }}
                      columns={[
                        {
                          title: 'Версия',
                          dataIndex: 'version',
                          render: (v: string) => <Tag color="blue">v{v}</Tag>,
                        },
                        { title: 'Файл снимка', dataIndex: 'filename' },
                        {
                          title: 'Размер',
                          dataIndex: 'size_kb',
                          render: (s: number) => `${s} КБ`,
                        },
                        { title: 'Создан', dataIndex: 'created_at' },
                        {
                          title: 'Действие',
                          key: 'action',
                          render: (_: any, rec: any) => (
                            <Button
                              size="small"
                              danger
                              icon={<RollbackOutlined />}
                              loading={rollingBackFile === rec.filename}
                              onClick={() => handleRollback(rec)}
                            >
                              Откатить
                            </Button>
                          ),
                        },
                      ]}
                    />
                  </div>
                  {updateHistory.length > 0 && (
                    <div>
                      <Text strong style={{ display: 'block', marginBottom: 8 }}>
                        Журнал обновлений
                      </Text>
                      <Table
                        size="small"
                        pagination={{ pageSize: 5 }}
                        rowKey={(r) => `${r.timestamp}-${r.action}-${r.to_version}`}
                        dataSource={updateHistory}
                        columns={[
                          { title: 'Дата', dataIndex: 'timestamp' },
                          {
                            title: 'Операция',
                            dataIndex: 'action',
                            render: (a: string) =>
                              a === 'rollback' ? (
                                <Tag color="orange">Откат</Tag>
                              ) : a === 'auto_update' ? (
                                <Tag color="purple">Автообновление</Tag>
                              ) : a === 'manual_upload_update' ? (
                                <Tag color="cyan">Из файла .zip</Tag>
                              ) : (
                                <Tag color="green">Обновление</Tag>
                              ),
                          },
                          {
                            title: 'Версия',
                            render: (_: any, r: any) => `v${r.from_version} → v${r.to_version}`,
                          },
                          { title: 'Кем', dataIndex: 'actor' },
                          {
                            title: 'SHA-256',
                            dataIndex: 'sha256_verified',
                            render: (ok: boolean) => (ok ? <Tag color="success">OK</Tag> : <Tag>—</Tag>),
                          },
                        ]}
                      />
                    </div>
                  )}
                </Space>
              ),
            },
          ]}
        />
      </Card>

      {/* 3. Google Drive Integration Card */}
      <Card
        style={{ marginBottom: 16 }}
        title={
          <Space wrap>
            <CloudUploadOutlined style={{ fontSize: 20, color: '#1677ff' }} />
            <span>Выгрузка резервных копий на ваш личный Google Диск</span>
            {gdriveEnabled && gdriveUrl ? (
              <Tag color="success">Активно</Tag>
            ) : (
              <Tag color="default">Отключено</Tag>
            )}
          </Space>
        }
      >
        <Paragraph type="secondary">
          Система может автоматически отправлять каждый созданный бэкап в отдельную папку <b>«Резервные копии Транспорт»</b> на ваш личный Google Диск. Дополнительная настройка на рабочем компьютере не требуется.
        </Paragraph>

        <div style={{ marginBottom: 16 }}>
          <Space align="center" style={{ marginBottom: 12 }}>
            <Switch
              checked={gdriveEnabled}
              onChange={(checked) => setGdriveEnabled(checked)}
            />
            <Text strong>Включить автоматическую отправку на Google Диск</Text>
          </Space>

          <div style={{ display: 'flex', gap: 8, marginTop: 8, flexWrap: 'wrap' }}>
            <Input
              placeholder="https://script.google.com/macros/s/AKfycb.../exec"
              value={gdriveUrl}
              onChange={(e) => setGdriveUrl(e.target.value)}
              prefix={<CloudUploadOutlined />}
              style={{ flex: '1 1 280px' }}
            />
            <Button
              onClick={handleSaveGdriveSettings}
              loading={savingSettings}
            >
              Сохранить URL
            </Button>
            <Button
              type="primary"
              onClick={handleTestGoogleDrive}
              loading={testingGdrive}
              disabled={!gdriveUrl}
            >
              Проверить отправку на Google Диск
            </Button>
          </div>
        </div>

        {lastGdriveStatus && (
          <Alert
            title="Статус последней выгрузки на Google Диск"
            description={lastGdriveStatus}
            type={lastGdriveStatus.includes('Успешно') ? 'success' : lastGdriveStatus.includes('Ошибка') ? 'error' : 'info'}
            showIcon
            style={{ marginBottom: 16 }}
          />
        )}

        {/* Instructions Accordion */}
        <Collapse
          items={[
            {
              key: 'instructions',
              label: (
                <Space>
                  <InfoCircleOutlined style={{ color: '#1677ff' }} />
                  <Text strong>Инструкция: как подключить свой Google Диск за 2 минуты (бесплатно)</Text>
                </Space>
              ),
              children: (
                <div>
                  <ol style={{ paddingLeft: 20, lineHeight: 1.8 }}>
                    <li>
                      Откройте в браузере сайт <b><a href="https://script.google.com/home/start" target="_blank" rel="noreferrer">script.google.com</a></b> (под своим личным Google-аккаунтом).
                    </li>
                    <li>
                      Нажмите кнопку <b>«Новый проект»</b> (синяя кнопка слева вверху).
                    </li>
                    <li>
                      Сотрите всё в редакторе и вставьте готовый код (нажмите кнопку ниже):
                      <div style={{ margin: '8px 0' }}>
                        <Button
                          icon={<CopyOutlined />}
                          onClick={copyScriptToClipboard}
                          size="small"
                        >
                          Скопировать код Google Apps Script
                        </Button>
                      </div>
                    </li>
                    <li>
                      В правом верхнем углу нажмите синюю кнопку <b>«Начать развертывание»</b> (Deploy) → <b>«Новое развертывание»</b> (New deployment).
                    </li>
                    <li>
                      Нажмите на иконку шестеренки слева от «Выберите тип» → выберите <b>«Веб-приложение»</b> (Web app).
                    </li>
                    <li>
                      В настройках укажите:
                      <ul>
                        <li><b>Запуск от имени:</b> <i>«Я (ваш_email@gmail.com)»</i></li>
                        <li><b>У кого есть доступ:</b> <i>«Все» (Anyone)</i></li>
                      </ul>
                    </li>
                    <li>
                      Нажмите <b>«Развернуть»</b>, разрешите доступ к Google Диску и <b>скопируйте полученный URL веб-приложения</b> (заканчивается на <code>/exec</code>).
                    </li>
                    <li>
                      Вставьте скопированный URL в поле выше и нажмите <b>«Проверить отправку на Google Диск»</b>. В вашем Google Диске моментально появится папка <i>«Резервные копии Транспорт»</i> со свежим бэкапом!
                    </li>
                  </ol>
                </div>
              )
            }
          ]}
        />
      </Card>

      {/* 4. Local Backups List */}
      <Card
        title={
          <Space wrap>
            <DatabaseOutlined style={{ color: '#1677ff' }} />
            <span>Локальные резервные копии в папке Backups ({backups.length})</span>
            {backupDir && (
              <Tag icon={<FolderOpenOutlined />} color="default" style={{ fontWeight: 400 }}>
                {backupDir}
              </Tag>
            )}
          </Space>
        }
      >
        <Table
          columns={columns}
          dataSource={backups}
          rowKey="filename"
          loading={loading}
          scroll={{ x: 'max-content' }}
          pagination={{ pageSize: 8, showSizeChanger: true }}
        />
      </Card>

      {/* Restore Modal */}
      <Modal
        title={
          <Space>
            <RollbackOutlined style={{ color: '#fa8c16' }} />
            <span>Восстановление данных из резервной копии</span>
          </Space>
        }
        open={restoreModalOpen}
        onCancel={() => !restoring && setRestoreModalOpen(false)}
        width={640}
        okText="Восстановить данные"
        okButtonProps={{
          danger: true,
          loading: restoring,
          disabled:
            (restoreTab === 'local' && !selectedRestoreFile) ||
            (restoreTab === 'upload' && !uploadRestoreFile),
        }}
        cancelText="Отмена"
        onOk={handleConfirmRestore}
      >
        <Space orientation="vertical" size="middle" style={{ width: '100%' }}>
          <Alert
            type="warning"
            showIcon
            title="Текущие данные будут заменены состоянием из выбранного бэкапа"
            description="Перед началом восстановления система автоматически сохранит страховочную копию текущего состояния (pre_restore_*) в папку Backups."
          />

          <Tabs
            activeKey={restoreTab}
            onChange={(k) => setRestoreTab(k as 'local' | 'upload')}
            items={[
              {
                key: 'local',
                label: `Из папки Backups (${backups.length})`,
                children: (
                  <Space orientation="vertical" style={{ width: '100%' }}>
                    <Text type="secondary">Выберите резервную копию:</Text>
                    <Select
                      style={{ width: '100%' }}
                      placeholder="Выберите файл бэкапа"
                      value={selectedRestoreFile}
                      onChange={setSelectedRestoreFile}
                      showSearch
                      optionFilterProp="children"
                    >
                      {backups.map((b) => (
                        <Option key={b.filename} value={b.filename}>
                          {b.filename} — {b.created_at} ({b.size_kb} КБ)
                        </Option>
                      ))}
                    </Select>
                  </Space>
                ),
              },
              {
                key: 'upload',
                label: 'Загрузить файл (.zip / .db)',
                children: (
                  <Space orientation="vertical" style={{ width: '100%' }}>
                    <Dragger
                      accept=".zip,.db"
                      multiple={false}
                      showUploadList={false}
                      beforeUpload={(f) => {
                        const lower = f.name.toLowerCase();
                        if (!lower.endsWith('.zip') && !lower.endsWith('.db')) {
                          message.error('Поддерживаются только файлы .zip или .db');
                          return false;
                        }
                        setUploadRestoreFile(f);
                        return false;
                      }}
                    >
                      <p className="ant-upload-drag-icon">
                        <InboxOutlined />
                      </p>
                      <p className="ant-upload-text">
                        {uploadRestoreFile
                          ? `Выбран файл: ${uploadRestoreFile.name} (${Math.round(uploadRestoreFile.size / 1024)} КБ)`
                          : 'Нажмите или перетащите файл бэкапа (.zip или .db)'}
                      </p>
                      <p className="ant-upload-hint">
                        Например, архив, скачанный с Google Диска или скопированный вручную
                      </p>
                    </Dragger>
                  </Space>
                ),
              },
            ]}
          />
        </Space>
      </Modal>

      {/* Auto-Restart Polling Modal */}
      <Modal
        title="Перезапуск сервера после обновления"
        open={restartingModal}
        closable={restartTimeoutReached}
        mask={{ closable: false }}
        footer={
          restartTimeoutReached
            ? [
                <Button key="reload" type="primary" onClick={() => window.location.reload()}>
                  Обновить страницу вручную
                </Button>,
              ]
            : null
        }
        onCancel={() => setRestartingModal(false)}
      >
        {restartTimeoutReached ? (
          <Alert
            type="warning"
            showIcon
            title="Сервер перезапускается дольше обычного"
            description="Подождите ещё несколько секунд и нажмите «Обновить страницу вручную», либо проверьте статус сервиса на сервере."
          />
        ) : (
          <div style={{ textAlign: 'center', padding: '16px 8px' }}>
            <Spin size="large" />
            <Paragraph style={{ marginTop: 16, marginBottom: 4 }}>
              <Text strong>
                {restartTargetVersion
                  ? `Применяется версия v${restartTargetVersion}...`
                  : 'Сервер перезапускается...'}
              </Text>
            </Paragraph>
            <Text type="secondary">
              Страница обновится автоматически сразу после восстановления связи с сервером.
            </Text>
          </div>
        )}
      </Modal>
    </div>
  );
};
