import dayjs from 'dayjs';

export interface EnumMeta {
  label: string;
  color: string;
}

export const VEHICLE_STATUS_META: Record<string, EnumMeta> = {
  ACTIVE: { label: 'На линии', color: 'green' },
  REPAIR: { label: 'На ремонте', color: 'orange' },
  RESERVE: { label: 'В резерве', color: 'blue' },
  WRITE_OFF: { label: 'Списание', color: 'default' },
  SOLD: { label: 'Продан', color: 'purple' },
};

export const DRIVER_STATUS_META: Record<string, EnumMeta> = {
  ACTIVE: { label: 'Работает', color: 'green' },
  VACATION: { label: 'В отпуске', color: 'blue' },
  SICK_LEAVE: { label: 'Больничный', color: 'orange' },
  SUSPENDED: { label: 'Отстранен', color: 'volcano' },
  DISMISSED: { label: 'Уволен', color: 'default' },
};

export const ASSIGNMENT_TYPE_META: Record<string, EnumMeta> = {
  PRIMARY: { label: 'Основной', color: 'green' },
  TEMPORARY: { label: 'Временная замена', color: 'orange' },
  SHIFT: { label: 'Сменный экипаж', color: 'blue' },
};

export const WAYBILL_STATUS_META: Record<string, EnumMeta> = {
  ISSUED: { label: 'На руках', color: 'blue' },
  RETURNED: { label: 'Сдан', color: 'green' },
  OVERDUE: { label: 'Просрочен', color: 'orange' },
  LOST: { label: 'Утерян', color: 'red' },
};

export const FINE_STATUS_META: Record<string, EnumMeta> = {
  NEW: { label: 'Новый (не оповещен)', color: 'orange' },
  NOTIFIED: { label: 'Водитель оповещен', color: 'blue' },
  PAID: { label: 'Оплачен', color: 'green' },
  REFUSED: { label: 'Отказ / Долг (СБ)', color: 'red' },
  DISPUTED: { label: 'Оспаривается', color: 'purple' },
};

export const MAINTENANCE_TYPE_META: Record<string, EnumMeta> = {
  SCHEDULED_TO: { label: 'Плановое ТО', color: 'blue' },
  REPAIR: { label: 'Слесарный ремонт', color: 'orange' },
  BODY_DAMAGE: { label: 'Кузовной дефект', color: 'red' },
  TOW_TRUCK: { label: 'Эвакуатор', color: 'purple' },
  WINDSHIELD: { label: 'Лобовое стекло', color: 'cyan' },
  WHEEL_ALIGNMENT: { label: 'Геометрия колес', color: 'geekblue' },
  OTHER: { label: 'Прочее', color: 'default' },
};

export const MAINTENANCE_STATUS_META: Record<string, EnumMeta> = {
  REQUESTED: { label: 'Заявка', color: 'orange' },
  SCHEDULED: { label: 'Записан', color: 'blue' },
  IN_PROGRESS: { label: 'В ремонте', color: 'purple' },
  COMPLETED: { label: 'Завершено', color: 'green' },
  CANCELLED: { label: 'Отменено', color: 'default' },
};

export const USER_ROLE_LABELS: Record<string, string> = {
  admin: 'Администратор',
  dispatcher: 'Диспетчер',
  viewer: 'Руководитель / СБ',
};

export const AUDIT_ENTITY_META: Record<string, EnumMeta> = {
  VEHICLE: { label: 'Автопарк', color: 'blue' },
  DRIVER: { label: 'Водитель', color: 'green' },
  ASSIGNMENT: { label: 'Пересадка / Закрепление', color: 'cyan' },
  WAYBILL: { label: 'Путевой лист', color: 'purple' },
  FINE: { label: 'Штраф ПДД', color: 'red' },
  MAINTENANCE: { label: 'ТО / Ремонт', color: 'orange' },
  FUEL: { label: 'ГСМ / Топливо', color: 'gold' },
  USER: { label: 'Пользователь', color: 'magenta' },
  COMPANY: { label: 'Компания', color: 'geekblue' },
  DEPARTMENT: { label: 'Подразделение', color: 'lime' },
  BACKUP: { label: 'Резервная копия', color: 'volcano' },
  FILE: { label: 'Файл / Скан', color: 'geekblue' },
  IMPORT_VEHICLES: { label: 'Импорт: Автопарк', color: 'blue' },
  IMPORT_DRIVERS: { label: 'Импорт: Водители', color: 'green' },
  IMPORT_ASSIGNMENTS: { label: 'Импорт: Закрепления', color: 'cyan' },
  IMPORT_WAYbills: { label: 'Импорт: Путевые', color: 'purple' },
  IMPORT_WAYBILLS: { label: 'Импорт: Путевые', color: 'purple' },
  IMPORT_FINES: { label: 'Импорт: Штрафы', color: 'red' },
  IMPORT_MAINTENANCE: { label: 'Импорт: ТО', color: 'orange' },
  IMPORT_FUEL: { label: 'Импорт: ГСМ', color: 'gold' },
};

export const AUDIT_ACTION_META: Record<string, EnumMeta> = {
  CREATE: { label: 'Создание', color: 'green' },
  UPDATE: { label: 'Изменение', color: 'blue' },
  DELETE: { label: 'Удаление', color: 'red' },
  DEACTIVATE: { label: 'Деактивация', color: 'orange' },
  CLEAR_MEMO: { label: 'Очистка служебки СБ', color: 'volcano' },
  RESTORE: { label: 'Восстановление из бэкапа', color: 'purple' },
  UPLOAD: { label: 'Загрузка файла', color: 'cyan' },
  IMPORT: { label: 'Импорт Excel', color: 'geekblue' },
};

export const AUDIT_FIELD_LABELS: Record<string, string> = {
  plate: 'Госномер',
  plate_number: 'Госномер',
  plate_display: 'Отображаемый номер',
  brand: 'Марка',
  brand_model: 'Марка и модель',
  fuel_type: 'Тип топлива',
  company_id: 'Компания (ID)',
  department_id: 'Подразделение (ID)',
  vin: 'VIN',
  tech_passport_number: '№ техпаспорта',
  tech_passport_date: 'Дата техпаспорта',
  tech_passport_url: 'Скан техпаспорта',
  insurance_expiry: 'Страховка до',
  insurance_url: 'Скан страховки',
  inspection_expiry: 'Техосмотр до',
  inspection_url: 'Скан техосмотра',
  has_gps: 'GPS трекер',
  has_branding: 'Брендирование',
  current_mileage: 'Текущий пробег',
  status: 'Статус',
  location_notes: 'Локация / Акт',
  name: 'Наименование',
  full_name: 'ФИО',
  phone: 'Телефон',
  position: 'Должность',
  driving_contract_number: '№ договора вождения',
  driving_contract_url: 'Скан договора вождения',
  username: 'Логин',
  role: 'Роль',
  is_active: 'Активен',
  password: 'Пароль',
  number: 'Номер',
  waybill_number: '№ путевого листа',
  period_month: 'Период (месяц)',
  issue_date: 'Дата выдачи',
  valid_until: 'Действителен до',
  start_odometer: 'Нач. одометр',
  end_odometer: 'Кон. одометр',
  total_distance: 'Пробег за период',
  is_lost: 'Утерян',
  weekly_returns: 'Возвраты по неделям',
  notice: '№ постановления',
  notice_number: '№ постановления',
  violation_date: 'Дата нарушения',
  accounting_date: 'Получен от бух.',
  driver_notified_date: 'Оповещен',
  payment_date: 'Дата оплаты',
  amount: 'Сумма (₸)',
  in_official_memo: 'В служебке СБ',
  is_not_our_car: 'Не наше авто',
  cleared_count: 'Снято записей',
  type: 'Тип',
  service_type: 'Вид работ',
  request_date: 'Дата заявки',
  appointment_date: 'Дата записи',
  completion_date: 'Дата завершения',
  mileage_at_service: 'Пробег при ТО',
  contractor: 'Подрядчик / СТО',
  cost: 'Стоимость (₸)',
  document_number: '№ документа / ЕРП',
  description: 'Описание',
  actual_liters: 'Факт (л)',
  consumption_rate: 'Норма (л/100км)',
  distance_traveled: 'Пробег (км)',
  calculated_liters: 'Расчет (л)',
  fuel_card_number: 'Карта ГСМ',
  driver: 'Водитель',
  driver_id: 'Водитель (ID)',
  vehicle_id: 'Автомобиль (ID)',
  reason: 'Причина',
  notes: 'Примечания',
  filename: 'Файл',
  original_name: 'Исходное имя',
  size_bytes: 'Размер (байт)',
  source: 'Источник',
  pre_restore_backup: 'Страховочный бэкап',
  counts: 'Статистика записей',
  restored_uploads: 'Восстановлено сканов',
  sheet: 'Лист Excel',
  created: 'Создано',
  updated: 'Обновлено',
  skipped: 'Пропущено',
  errors_count: 'Ошибок',
  created_drivers: 'Создано водителей',
};

export function getEnumMeta(
  map: Record<string, EnumMeta>,
  value?: string | null,
  fallbackColor = 'default'
): EnumMeta {
  if (!value) return { label: '—', color: fallbackColor };
  return map[value] || { label: value, color: fallbackColor };
}

export function formatDate(value?: string | null, emptyText = '—'): string {
  if (!value) return emptyText;
  const d = dayjs(value);
  return d.isValid() ? d.format('DD.MM.YYYY') : value;
}

export function formatNumber(value?: number | null, fallback = '0'): string {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return fallback;
  return Number(value).toLocaleString('ru-RU');
}

export function formatCurrency(value?: number | null): string {
  return `${formatNumber(value, '0')} ₸`;
}

export function formatDaysRemaining(days?: number | null): string {
  if (days === null || days === undefined) return 'Не указано';
  if (days < 0) return `Просрочен на ${Math.abs(days)} дн.`;
  if (days === 0) return 'Истекает сегодня';
  return `Осталось ${days} дн.`;
}

export function formatAuditValue(val: unknown): string {
  if (val === null || val === undefined || val === 'None' || val === '') return '—';
  if (val === true || val === 'True' || val === 'true') return 'Да';
  if (val === false || val === 'False' || val === 'false') return 'Нет';
  if (val === 'self_changed') return 'изменен владельцем';
  if (val === 'updated') return 'обновлен';
  if (typeof val === 'object') {
    try {
      return Object.entries(val as Record<string, unknown>)
        .map(([k, v]) => `${AUDIT_FIELD_LABELS[k] || k}: ${formatAuditValue(v)}`)
        .join(', ');
    } catch {
      return JSON.stringify(val);
    }
  }
  const s = String(val);
  const combinedMaps: Array<Record<string, EnumMeta>> = [
    VEHICLE_STATUS_META,
    DRIVER_STATUS_META,
    ASSIGNMENT_TYPE_META,
    WAYBILL_STATUS_META,
    FINE_STATUS_META,
    MAINTENANCE_TYPE_META,
    MAINTENANCE_STATUS_META,
  ];
  for (const m of combinedMaps) {
    if (m[s]) return m[s].label;
  }
  if (USER_ROLE_LABELS[s]) return USER_ROLE_LABELS[s];
  if (/^\d{4}-\d{2}-\d{2}$/.test(s)) {
    return formatDate(s);
  }
  return s;
}
