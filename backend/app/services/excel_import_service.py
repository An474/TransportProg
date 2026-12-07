"""
Universal Excel (.xlsx/.xlsm) inspection, template generation, and import service
across all 7 fleet management entities.
"""
import io
import json
import logging
import re
from calendar import monthrange
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from sqlalchemy.orm import Session, joinedload

from app.api.deps import record_audit
from app.models.models import (
    Company,
    Department,
    Driver,
    DriverAssignment,
    Fine,
    FuelLog,
    MaintenanceRecord,
    User,
    Vehicle,
    Waybill,
)
from app.services.initial_data import format_plate_display

logger = logging.getLogger(__name__)

MAX_IMPORT_BYTES = 20 * 1024 * 1024  # 20 MB
MAX_IMPORT_COLS = 40
MAX_IMPORT_ROWS = 5000
EMPTY_STREAK_LIMIT = 30
MAX_PREVIEW_ROWS = 100

CYR_TO_LAT = str.maketrans("АВЕКМНОРСТУХ", "ABEKMHOPCTYX")

PLACEHOLDER_STRINGS = {
    "",
    "***",
    "---",
    "--",
    "-",
    "нет",
    "н/д",
    "?",
    "???",
    "nan",
    "none",
    "null",
    "#n/a",
    "#н/д",
    "#value!",
    "#знач!",
    "#ref!",
    "#ссылка!",
}

DRIVER_STOP_WORDS = {
    "ремонт",
    "свобод",
    "свободна",
    "свободен",
    "шымкент",
    "акт",
    "списан",
    "списание",
    "ключ",
    "ключи",
    "авария",
    "аварийный",
    "база",
    "емцова",
    "уволен",
    "уволился",
    "нет",
    "продан",
    "передан",
    "стоянка",
    "дтп",
    "эвакуатор",
    "кузов",
    "резерв",
    "бригада",
    "офис",
    "склад",
    "путев",
    "на",
    "до",
    "без",
    "автобаза",
    "иссык",
    "каскелен",
    "капчагай",
    "северный",
    "восток",
    "запад",
    "волс",
    "оис",
    "лкс",
    "развозка",
    "автобус",
    "сдал",
    "не сдал",
    "поломка",
    "ожидает",
    "запчаст",
    "сто",
    "хабаров",
}

MONTH_NAME_MAP = {
    "янв": 1,
    "январ": 1,
    "фев": 2,
    "феврал": 2,
    "мар": 3,
    "март": 3,
    "апр": 4,
    "апрел": 4,
    "май": 5,
    "мая": 5,
    "июн": 6,
    "июня": 6,
    "июля": 7,
    "июл": 7,
    "авг": 8,
    "август": 8,
    "сен": 9,
    "сент": 9,
    "сентябр": 9,
    "окт": 10,
    "октябр": 10,
    "ноя": 11,
    "нояб": 11,
    "ноябр": 11,
    "дек": 12,
    "декабр": 12,
}


def clean_cell(val: Any) -> Optional[str]:
    """Converts Excel cell value to cleaned string or None for placeholders."""
    if val is None:
        return None
    if isinstance(val, (datetime, date)):
        return val.isoformat()
    s = str(val).replace("\xa0", " ")
    s = re.sub(r"\s+", " ", s).strip()
    if not s or s.lower() in PLACEHOLDER_STRINGS:
        return None
    # Reject strings made purely of asterisks/dashes/questions
    if re.fullmatch(r"[\*\-\?\s\.]+", s):
        return None
    return s


def normalize_plate_key(raw: Any) -> str:
    """
    Normalizes KZ license plates aggressively: strips spaces/punctuation,
    uppercases, transliterates Cyrillic lookalikes to Latin, and extracts
    a KZ plate token (e.g. 'DFSK 027 GP 02' -> '027GP02', '067GI02 АКПП' -> '067GI02').
    """
    txt = clean_cell(raw)
    if not txt:
        return ""
    lat_upper = txt.upper().translate(CYR_TO_LAT)
    compact = re.sub(r"[\s\-\/\.]+", "", lat_upper)

    # Exact or embedded standard KZ plate: 3 digits + 2-3 letters + 2 digits
    m = re.search(r"(\d{3}[A-Z]{2,3}\d{2})", compact)
    if m:
        return m.group(1)

    # Separated format inside noisy string like "DFSK 027 GP 02" or "061 ЕО 02"
    m_sep = re.search(r"(\d{3})\s*([A-Z]{2,3})\s*(\d{2})", lat_upper)
    if m_sep:
        return f"{m_sep.group(1)}{m_sep.group(2)}{m_sep.group(3)}"

    # Fallback: clean non-alphanumeric if it looks plate-like (<= 15 chars, contains both digits and letters)
    alnum = re.sub(r"[^A-Z0-9]", "", lat_upper)
    if 4 <= len(alnum) <= 15 and any(c.isdigit() for c in alnum) and any(c.isalpha() for c in alnum):
        return alnum
    return ""


def parse_excel_date(val: Any) -> Optional[date]:
    """Parses datetime/date, Excel serial numbers, ISO, and DD.MM.YY/YYYY inside noisy strings."""
    if val is None:
        return None
    if isinstance(val, datetime):
        d = val.date()
        return d if 2000 <= d.year <= 2045 else None
    if isinstance(val, date):
        return val if 2000 <= val.year <= 2045 else None
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        n = int(val)
        if 36526 <= n <= 55000:  # ~2000..2050
            return date(1899, 12, 30) + timedelta(days=n)
        return None

    s = clean_cell(val)
    if not s:
        return None

    # ISO YYYY-MM-DD (optionally with time 'T00:00:00' or ' 00:00:00')
    m_iso = re.search(r"(?<!\d)(20\d{2})[-./](\d{1,2})[-./](\d{1,2})(?!\d)", s)
    if m_iso:
        try:
            return date(int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3)))
        except ValueError:
            pass

    # DD.MM.YYYY or DD.MM.YY (pick first valid date)
    for m_dmy in re.finditer(r"\b(\d{1,2})[./](\d{1,2})[./](\d{2,4})\b", s):
        day, month, year = int(m_dmy.group(1)), int(m_dmy.group(2)), int(m_dmy.group(3))
        if year < 100:
            year += 2000
        if 2000 <= year <= 2045:
            try:
                return date(year, month, day)
            except ValueError:
                continue

    # Numeric Excel serial as string
    if re.fullmatch(r"\d{5}(?:\.0+)?", s):
        n = int(float(s))
        if 36526 <= n <= 55000:
            return date(1899, 12, 30) + timedelta(days=n)
    return None


def parse_bool_flag(val: Any) -> Optional[bool]:
    """Parses boolean flags including date/executor notes like '30.06.26 Улан' -> True."""
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return bool(val)
    if isinstance(val, (datetime, date)):
        return True
    s = clean_cell(val)
    if not s:
        return None
    low = s.lower()
    if low in {"да", "yes", "true", "1", "+", "есть", "установлен", "установлена", "ок", "ok", "✓", "v"}:
        return True
    if low in {"нет", "no", "false", "0", "-", "не установлен", "отсутствует"}:
        return False
    # Date or installer comment in GPS/Branding sheets means installed/done
    if parse_excel_date(s) is not None or any(w in low for w in ("улан", "установ", "бренди", "трекер")):
        return True
    return None


def parse_int_number(val: Any) -> Optional[int]:
    """Extracts an integer from numbers or strings like '19276 км' / '68 735км'. Returns None for pure prose."""
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return int(round(val))
    s = clean_cell(val)
    if not s:
        return None
    # Strip known unit suffixes
    s_unit = re.sub(r"(?:км|km|л|l|шт|дн|дней|мес|тг)\b\.?", "", s, flags=re.IGNORECASE).strip()
    s_compact = s_unit.replace(" ", "").replace("\xa0", "").replace(",", ".")
    if re.fullmatch(r"-?\d+(?:\.\d+)?", s_compact):
        try:
            return int(round(float(s_compact)))
        except ValueError:
            return None
    return None


def parse_float_number(val: Any) -> Optional[float]:
    """Extracts a float from numbers or strings like '12,5 л'."""
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return float(val)
    s = clean_cell(val)
    if not s:
        return None
    s_unit = re.sub(r"(?:км|km|л/100км|л|l|тг|tenge|kzt)\b\.?", "", s, flags=re.IGNORECASE).strip()
    s_compact = s_unit.replace(" ", "").replace("\xa0", "").replace(",", ".")
    if re.fullmatch(r"-?\d+(?:\.\d+)?", s_compact):
        try:
            return float(s_compact)
        except ValueError:
            return None
    return None


def normalize_phone(raw: Any) -> Optional[str]:
    """Extracts a KZ phone number normalized to 8XXXXXXXXXX when possible."""
    s = clean_cell(raw)
    if not s:
        return None
    m = re.search(r"(?:\+?7|8)[\s\-\(\)]*(\d{3})[\s\-\(\)]*(\d{3})[\s\-]*(\d{2})[\s\-]*(\d{2})", s)
    if m:
        return f"8{m.group(1)}{m.group(2)}{m.group(3)}{m.group(4)}"
    digits = re.sub(r"\D", "", s)
    if len(digits) == 11 and digits[0] in ("7", "8"):
        return "8" + digits[1:]
    if len(digits) == 10 and digits.startswith("7"):
        return "8" + digits
    return None


def _is_plausible_driver_name(candidate: str) -> bool:
    """Guards against creating fake Driver records from maintenance/location prose."""
    if not candidate:
        return False
    low = candidate.lower().strip()
    if any(ch.isdigit() for ch in low):
        return False
    words = [w.strip(".,:;()\"'«»") for w in re.split(r"\s+", low) if w.strip(".,:;()\"'«»")]
    if not words:
        return False
    # Reject if any token matches known non-driver stop words
    for w in words:
        if w in DRIVER_STOP_WORDS:
            return False
        for sw in ("ремонт", "свобод", "списан", "эвакуат", "бензонасос", "карбюр", "пробег", "аварий", "емцова"):
            if sw in w:
                return False
    alpha_words = [w for w in words if len(w) >= 2 and re.fullmatch(r"[а-яёәғқңөұүһіa-z\-]+", w)]
    if len(alpha_words) < 2 and not (len(alpha_words) == 1 and len(alpha_words[0]) >= 5):
        return False
    return True


def strip_role_prefix(name: str) -> str:
    """Removes job-title prefixes found in Excel driver lists like 'Техник ОИС ФИО'."""
    cleaned = clean_cell(name) or ""
    patterns = [
        r"^(?:Техник|Бригадир|Инсталлятор|Водитель|Сварщик|Монтажник)\s+(?:ОИС|ЛКС|ВОЛС|ЮЗ|ЮВ|основной|сменный|Бригада\s*\d*)\s+",
        r"^(?:Водитель\s+основной|Водитель\s+сменный|Бригада\s*\d+)\s+",
    ]
    for pat in patterns:
        cleaned = re.sub(pat, "", cleaned, flags=re.IGNORECASE).strip()
    return cleaned


def parse_driver_cell(raw: Any, default_year: Optional[int] = None) -> Dict[str, Any]:
    """
    Parses mixed driver/waybill cell like:
    '(01-31.05.26 Бисембай Аманжол 87022166699 не сдал)'
    or '(4-31.05.26 Стыбаев...) (18-31.05.26 Сембаев...)'
    """
    if default_year is None:
        default_year = date.today().year
    s = clean_cell(raw)
    if not s:
        return {
            "driver_name": None,
            "phone": None,
            "issue_date": None,
            "valid_until": None,
            "period_month": None,
            "extra_notes": None,
        }

    # If multiple parenthesized segments exist, take first segment for primary driver and keep all in extra_notes
    segments = re.findall(r"\(([^)]+)\)", s)
    primary_seg = segments[0] if segments else s
    extra_notes = s if len(segments) > 1 else None

    phone = normalize_phone(primary_seg)
    issue_date = None
    valid_until = None
    period_month = None

    # Date range DD-DD.MM.YY or DD.MM.YY-DD.MM.YY
    m_range = re.search(
        r"(\d{1,2})\s*[-–]\s*(\d{1,2})[./](\d{1,2})[./](\d{2,4})",
        primary_seg,
    )
    if m_range:
        d1, d2, mo, yr = int(m_range.group(1)), int(m_range.group(2)), int(m_range.group(3)), int(m_range.group(4))
        if yr < 100:
            yr += 2000
        if 1 <= mo <= 12 and 2020 <= yr <= 2040:
            max_d = monthrange(yr, mo)[1]
            d1_c = min(max(d1, 1), max_d)
            d2_c = min(max(d2, 1), max_d)
            issue_date = date(yr, mo, d1_c)
            valid_until = date(yr, mo, d2_c)
            period_month = f"{yr:04d}-{mo:02d}"
    else:
        single_d = parse_excel_date(primary_seg)
        if single_d:
            issue_date = single_d
            period_month = f"{single_d.year:04d}-{single_d.month:02d}"

    # Strip dates, phones, tails and noise phrases found in real monthly journals
    name_work = primary_seg
    name_work = re.sub(r"\d{1,2}\s*[-–]\s*\d{1,2}[./]\d{1,2}[./]\d{2,4}", " ", name_work)
    name_work = re.sub(r"\b\d{1,2}[./]\d{1,2}[./]\d{2,4}\b", " ", name_work)
    name_work = re.sub(r"(?:\+?7|8)[\s\-\(\)]*\d{3}[\s\-\(\)]*\d{3}[\s\-]*\d{2}[\s\-]*\d{2}", " ", name_work)
    name_work = re.sub(r"\b\d{6,12}\b", " ", name_work)
    name_work = re.sub(
        r"\b(?:не\s+сдал|сдал|сдает|принял\s+авто|притнял\s+авто|в\s+отпуске|болен|путевой\+?марш\w*|директор\s+\w+|по\s+поручению|пробег.*|ремонт.*|ключ.*)\b",
        " ",
        name_work,
        flags=re.IGNORECASE,
    )
    name_work = re.sub(r"\bавто\b.*", " ", name_work, flags=re.IGNORECASE)
    name_work = re.sub(r"\?+", " ", name_work)
    name_work = re.sub(r"[\(\)\[\],;:/]+", " ", name_work)
    name_work = re.sub(r"^[\s\-–]+|[\s\-–]+$", "", name_work)
    name_work = strip_role_prefix(re.sub(r"\s+", " ", name_work).strip())
    name_work = re.sub(r"^[\s\-–]+|[\s\-–]+$", "", name_work).strip()

    driver_name = name_work if _is_plausible_driver_name(name_work) else None
    if driver_name is None and not extra_notes:
        extra_notes = s
    elif extra_notes is None and primary_seg != s:
        extra_notes = s

    return {
        "driver_name": driver_name,
        "phone": phone,
        "issue_date": issue_date,
        "valid_until": valid_until,
        "period_month": period_month,
        "extra_notes": extra_notes,
    }


def parse_fine_blob(raw: Any) -> Dict[str, Any]:
    """
    Parses combined fine cell like:
    '267588230724583 от 06.04.2026 мега 014GI02'
    'ПРОТОКОЛ № 267500030052240 от 02.04.2026 ...'
    """
    s = clean_cell(raw)
    if not s:
        return {"notice_number": None, "violation_date": None, "plate_hint": ""}

    notice_number = None
    m_num = re.search(r"(?:№|N|#)?\s*(\d{10,22})\b", s)
    if m_num:
        notice_number = m_num.group(1)
    else:
        m_alt = re.search(r"№\s*([A-Za-zА-Яа-я0-9\-/]+)", s)
        if m_alt:
            notice_number = m_alt.group(1)

    violation_date = None
    m_ot = re.search(r"\bот\s+(\d{1,2}[./]\d{1,2}[./]\d{2,4})", s, flags=re.IGNORECASE)
    if m_ot:
        violation_date = parse_excel_date(m_ot.group(1))
    if not violation_date:
        violation_date = parse_excel_date(s)

    plate_hint = normalize_plate_key(s)
    return {
        "notice_number": notice_number,
        "violation_date": violation_date,
        "plate_hint": plate_hint,
    }


def detect_period_from_sheet_name(sheet_name: Optional[str], default_year: Optional[int] = None) -> Optional[str]:
    """Detects YYYY-MM from Russian sheet titles like 'МАЙ', 'Октябрь ', 'Сентябрь'."""
    if default_year is None:
        default_year = date.today().year
    if not sheet_name:
        return None
    low = sheet_name.lower().strip()
    yr = default_year
    m_yr = re.search(r"\b(202\d)\b", low)
    if m_yr:
        yr = int(m_yr.group(1))
    for prefix, month_num in MONTH_NAME_MAP.items():
        if prefix in low:
            return f"{yr:04d}-{month_num:02d}"
    return None


def _norm_header(h: str) -> str:
    return re.sub(r"[\s_\.\-,:;#()\"'«»]+", " ", h.lower()).strip()


def _detect_service_type(text: str) -> str:
    low = text.lower()
    if any(k in low for k in ("эвакуат", "эвакуац")):
        return "TOW_TRUCK"
    if any(k in low for k in ("кузов", "дтп", "помял", "бампер", "крыл", "поврежд", "царап")):
        return "BODY_DAMAGE"
    if any(k in low for k in ("стекл", "лобов")):
        return "WINDSHIELD"
    if any(k in low for k in ("геометр", "развал", "схожд")):
        return "WHEEL_ALIGNMENT"
    if re.search(r"(?:^|\b)(?:то|т\.о\.|масл|фильтр)(?:\b|$)", low):
        return "SCHEDULED_TO"
    return "REPAIR"


# ---------------------------------------------------------------------------
# Entity configurations (fields, aliases, template definition)
# ---------------------------------------------------------------------------

ENTITY_CONFIGS: Dict[str, Dict[str, Any]] = {
    "vehicles": {
        "label": "Автопарк",
        "sheet_hints": ["главный справочник", "страховка", "gps", "автопарк", "данные", "vehicles"],
        "fields": [
            {
                "key": "plate_number",
                "label": "Гос. номер",
                "required": True,
                "description": "Госномер авто (пробелы и раскладка исправляются автоматически)",
                "example": "014 GI 02",
                "aliases": ["гос номер", "гос.номер", "гос №", "грнз авто", "грнз", "номер авто", "plate", "plate_number"],
            },
            {
                "key": "brand_model",
                "label": "Марка и модель",
                "required": False,
                "description": "Марка/модель ТС (обязательна при создании нового авто)",
                "example": "DFSK C 35",
                "aliases": ["марка", "марка авто", "марка и модель", "brand", "brand_model", "модель"],
            },
            {
                "key": "fuel_type",
                "label": "Тип топлива (ГСМ)",
                "required": False,
                "description": "АИ-92, АИ-95, ДТ, Газ, Электро",
                "example": "АИ-92",
                "aliases": ["гсм", "топливо", "тип топлива", "fuel", "fuel_type"],
            },
            {
                "key": "company_name",
                "label": "Компания",
                "required": False,
                "description": "Название компании (Meganet, EPB, NLS, ССК)",
                "example": "ТОО «Meganet»",
                "aliases": ["компания", "компания авто", "компания владелец", "компания владелец авто", "владелец", "company"],
            },
            {
                "key": "department_name",
                "label": "Отдел / участок",
                "required": False,
                "description": "Отдел или участок (Юго-Запад, ЮЗ, Иссык и т.д.)",
                "example": "Юго-Запад",
                "aliases": ["отдел", "местонахождение", "отдел местонахождение авто", "участок", "подразделение", "department"],
            },
            {
                "key": "vin",
                "label": "VIN",
                "required": False,
                "description": "VIN номер кузова",
                "example": "MXCCVABD0MK847500",
                "aliases": ["vin", "vin №", "вин"],
            },
            {
                "key": "tech_passport_number",
                "label": "№ техпаспорта",
                "required": False,
                "description": "Номер свидетельства о регистрации ТС",
                "example": "AL0013871",
                "aliases": ["№ техпаспорта", "номер техпаспорта", "техпаспорт", "srts"],
            },
            {
                "key": "tech_passport_date",
                "label": "Дата выдачи техпаспорта",
                "required": False,
                "description": "Формат ДД.ММ.ГГГГ или ГГГГ-ММ-ДД",
                "example": "15.03.2025",
                "aliases": ["дата выдачи техпаспорта", "дата техпаспорта"],
            },
            {
                "key": "color",
                "label": "Цвет",
                "required": False,
                "description": "Цвет кузова",
                "example": "Белый",
                "aliases": ["цвет", "color"],
            },
            {
                "key": "fuel_card_number",
                "label": "№ топливной карты",
                "required": False,
                "description": "Номер карты ГСМ",
                "example": "96378",
                "aliases": ["карта гсм №", "№ карты гсм", "топливная карта", "карта гсм", "fuel_card"],
            },
            {
                "key": "lease_contract",
                "label": "Договор аренды",
                "required": False,
                "description": "Номер/условия договора аренды",
                "example": "Договор №12",
                "aliases": ["договор аренды", "аренда", "lease_contract"],
            },
            {
                "key": "insurance_expiry",
                "label": "Страховка до",
                "required": False,
                "description": "Дата окончания ОГПО (ДД.ММ.ГГГГ)",
                "example": "28.10.2026",
                "aliases": ["страховка до", "огпо до", "срок страховки", "insurance_expiry"],
            },
            {
                "key": "inspection_expiry",
                "label": "Техосмотр до",
                "required": False,
                "description": "Дата окончания техосмотра (ДД.ММ.ГГГГ)",
                "example": "18.11.2026",
                "aliases": ["техосмотр до", "тех осмотр до", "то до", "inspection_expiry"],
            },
            {
                "key": "has_gps",
                "label": "GPS трекер",
                "required": False,
                "description": "Да / Нет или дата установки трекера",
                "example": "Да",
                "aliases": ["установка трекеров gps", "gps трекер", "gps", "трекер", "виалон"],
            },
            {
                "key": "has_branding",
                "label": "Брендирование",
                "required": False,
                "description": "Да / Нет или дата оклейки",
                "example": "Нет",
                "aliases": ["брендирование", "бренд", "has_branding"],
            },
            {
                "key": "status",
                "label": "Статус авто",
                "required": False,
                "description": "ACTIVE (На линии), REPAIR (Ремонт), RESERVE, WRITE_OFF, SOLD",
                "example": "На линии",
                "aliases": ["статус авто", "статус", "состояние", "status"],
            },
            {
                "key": "current_mileage",
                "label": "Текущий пробег",
                "required": False,
                "description": "Пробег в км (целое число)",
                "example": "45200",
                "aliases": ["текущий пробег", "пробег", "одометр", "mileage"],
            },
            {
                "key": "location_notes",
                "label": "Локация / примечание по акту",
                "required": False,
                "description": "Например: Шымкент Акт №2",
                "example": "Алматы, Емцова 11",
                "aliases": ["локация", "location_notes", "акт приема"],
            },
            {
                "key": "notes",
                "label": "Примечание",
                "required": False,
                "description": "Произвольный комментарий",
                "example": "В работе",
                "aliases": ["примечание", "комментарий", "notes"],
            },
        ],
    },
    "drivers": {
        "label": "Водители",
        "sheet_hints": ["водители", "drivers", "данные"],
        "fields": [
            {
                "key": "full_name",
                "label": "ФИО водителя",
                "required": True,
                "description": "Полное ФИО сотрудника",
                "example": "Иванов Иван Иванович",
                "aliases": ["фио", "фио водителя", "водитель", "сотрудник", "full_name"],
            },
            {
                "key": "phone",
                "label": "Телефон",
                "required": False,
                "description": "Мобильный телефон (87XXXXXXXXX)",
                "example": "87011234567",
                "aliases": ["телефон", "тел", "номер телефона", "контакты", "phone"],
            },
            {
                "key": "position",
                "label": "Должность",
                "required": False,
                "description": "Инсталлятор, Водитель, Бригадир и т.д.",
                "example": "Инсталлятор",
                "aliases": ["должность", "позиция", "специальность", "position"],
            },
            {
                "key": "department_name",
                "label": "Отдел",
                "required": False,
                "description": "Отдел / участок",
                "example": "Юго-Восток",
                "aliases": ["отдел", "участок", "подразделение", "department"],
            },
            {
                "key": "status",
                "label": "Статус",
                "required": False,
                "description": "ACTIVE (Активен), VACATION (Отпуск), SICK_LEAVE, DISMISSED",
                "example": "Активен",
                "aliases": ["статус", "состояние", "status"],
            },
            {
                "key": "driving_contract_number",
                "label": "№ договора вождения",
                "required": False,
                "description": "Номер договора на право управления / матответственности",
                "example": "ДВ-2026/15",
                "aliases": ["договор вождения", "№ договора вождения", "номер договора", "договор"],
            },
            {
                "key": "notes",
                "label": "Примечание",
                "required": False,
                "description": "Дополнительные заметки",
                "example": "",
                "aliases": ["примечание", "комментарий", "notes"],
            },
        ],
    },
    "assignments": {
        "label": "Пересадки и закрепления",
        "sheet_hints": ["закреп", "пересад", "участки", "assignments", "данные"],
        "fields": [
            {
                "key": "plate_number",
                "label": "Гос. номер",
                "required": True,
                "description": "Госномер автомобиля (должен быть в Автопарке)",
                "example": "014GI02",
                "aliases": ["гос номер", "гос.номер", "гос №", "грнз", "авто", "plate"],
            },
            {
                "key": "driver_name",
                "label": "Водитель (ФИО)",
                "required": True,
                "description": "ФИО водителя (можно с телефоном и датой)",
                "example": "Бейсенбай Аманжол",
                "aliases": ["фио водителя", "водитель закреп", "водитель закрепленный", "водитель", "фио", "driver"],
            },
            {
                "key": "phone",
                "label": "Телефон водителя",
                "required": False,
                "description": "Используется для поиска или создания нового водителя",
                "example": "87022166699",
                "aliases": ["телефон", "тел", "phone"],
            },
            {
                "key": "start_date",
                "label": "Дата начала",
                "required": False,
                "description": "Дата начала закрепления (по умолчанию сегодня)",
                "example": "01.10.2026",
                "aliases": ["дата начала", "начало", "с даты", "start_date", "дата"],
            },
            {
                "key": "end_date",
                "label": "Дата окончания",
                "required": False,
                "description": "Дата окончания (пусто для бессрочного)",
                "example": "31.10.2026",
                "aliases": ["дата окончания", "окончание", "по дату", "end_date"],
            },
            {
                "key": "assignment_type",
                "label": "Тип закрепления",
                "required": False,
                "description": "PRIMARY (Основной), TEMPORARY (Временная пересадка), SHIFT (Сменный)",
                "example": "PRIMARY",
                "aliases": ["тип", "тип закрепления", "assignment_type"],
            },
            {
                "key": "reason",
                "label": "Причина пересадки",
                "required": False,
                "description": "Например: Плановое закрепление, замена на время ремонта",
                "example": "Плановое закрепление",
                "aliases": ["причина", "основание", "пересадки замены", "запасной пересадки", "reason"],
            },
            {
                "key": "notes",
                "label": "Примечание",
                "required": False,
                "description": "Комментарий",
                "example": "",
                "aliases": ["примечание", "комментарий", "notes"],
            },
        ],
    },
    "waybills": {
        "label": "Путевые листы",
        "sheet_hints": ["октябрь", "сентябрь", "август", "июль", "июнь", "май", "путев", "waybills", "данные"],
        "fields": [
            {
                "key": "plate_number",
                "label": "Гос. номер",
                "required": True,
                "description": "Госномер авто из Автопарка",
                "example": "014GI02",
                "aliases": ["гос номер", "гос.номер", "грнз", "гос №", "plate"],
            },
            {
                "key": "driver_name",
                "label": "Водитель (ФИО / текст)",
                "required": True,
                "description": "ФИО водителя или строка вида '01-31.10.26 Иванов 8701...'",
                "example": "Бейсенбай Аманжол",
                "aliases": ["водитель закрепленный", "водитель закреп", "фио водителя", "водитель", "фио", "driver"],
            },
            {
                "key": "waybill_number",
                "label": "№ путевки",
                "required": False,
                "description": "Номер путевого листа (если пусто — формируется автоматически)",
                "example": "ПЛ-0014",
                "aliases": ["№ путевки", "номер путевки", "путевка №", "waybill_number"],
            },
            {
                "key": "period_month",
                "label": "Период (ГГГГ-ММ)",
                "required": False,
                "description": "Например 2026-10 (или определяется по названию листа/датам)",
                "example": "2026-10",
                "aliases": ["период", "месяц", "period_month"],
            },
            {
                "key": "issue_date",
                "label": "Дата выдачи",
                "required": False,
                "description": "Дата выдачи ПЛ",
                "example": "01.10.2026",
                "aliases": ["дата выдачи", "дата выдачи путевого листа", "выдан", "issue_date"],
            },
            {
                "key": "valid_until",
                "label": "Действителен до",
                "required": False,
                "description": "Дата окончания действия",
                "example": "31.10.2026",
                "aliases": ["действителен до", "срок до", "valid_until"],
            },
            {
                "key": "start_odometer",
                "label": "Нач. одометр (км)",
                "required": False,
                "description": "Пробег при выезде",
                "example": "15000",
                "aliases": ["нач одометр", "начальный пробег", "пробег выезд", "start_odometer"],
            },
            {
                "key": "end_odometer",
                "label": "Кон. одометр (км)",
                "required": False,
                "description": "Пробег при возврате",
                "example": "16500",
                "aliases": ["кон одометр", "конечный пробег", "пробег возврат", "end_odometer"],
            },
            {
                "key": "status",
                "label": "Статус путевки",
                "required": False,
                "description": "ISSUED (Выдан), RETURNED (Сдан), OVERDUE, LOST",
                "example": "Выдан",
                "aliases": ["статус путевки", "статус", "сдача", "status"],
            },
            {
                "key": "notes",
                "label": "Примечание / пересадки",
                "required": False,
                "description": "Комментарий или информация о пересадках",
                "example": "",
                "aliases": ["примечание", "пересадки", "пересадки замены", "запасной пересадки", "notes"],
            },
        ],
    },
    "fines": {
        "label": "Штрафы ПДД",
        "sheet_hints": ["09.06", "26-28", "штраф", "fines", "данные"],
        "fields": [
            {
                "key": "plate_number",
                "label": "Гос. номер",
                "required": True,
                "description": "Госномер автомобиля",
                "example": "014GI02",
                "aliases": ["гос № авто", "гос.№ авто", "гос.номер", "гос номер", "грнз", "plate"],
            },
            {
                "key": "notice_number",
                "label": "№ постановления / дата",
                "required": True,
                "description": "Номер предписания или строка вида '267588230724583 от 06.04.2026'",
                "example": "267588230724583",
                "aliases": ["номер кв штрафа", "№ дата штрафа", "№ штрафа", "номер штрафа", "постановление", "штрафы", "notice_number"],
            },
            {
                "key": "violation_date",
                "label": "Дата нарушения",
                "required": False,
                "description": "Дата совершения нарушения ПДД",
                "example": "06.04.2026",
                "aliases": ["дата штрафа", "дата нарушения", "violation_date"],
            },
            {
                "key": "accounting_date",
                "label": "Получен от бухгалтерии",
                "required": False,
                "description": "Дата поступления из бухгалтерии",
                "example": "09.06.2026",
                "aliases": ["дата получено от бухг", "дата получения от бухг", "от бухг", "accounting_date"],
            },
            {
                "key": "driver_notified_date",
                "label": "Отправлено водителю",
                "required": False,
                "description": "Дата уведомления водителя",
                "example": "10.06.2026",
                "aliases": ["дата отправлено водителю", "отправлено водителю", "driver_notified_date"],
            },
            {
                "key": "payment_date",
                "label": "Дата оплаты",
                "required": False,
                "description": "Дата фактической оплаты (если заполнена — статус PAID)",
                "example": "12.06.2026",
                "aliases": ["оплачено дата", "оплачено", "дата оплаты", "payment_date"],
            },
            {
                "key": "driver_name",
                "label": "Водитель (ФИО)",
                "required": False,
                "description": "Если пусто — подбирается автоматически по авто и дате нарушения",
                "example": "Бейсенбай Аманжол",
                "aliases": ["фио водителя", "водитель", "фио", "driver"],
            },
            {
                "key": "amount",
                "label": "Сумма (тг)",
                "required": False,
                "description": "Сумма штрафа в тенге",
                "example": "18460",
                "aliases": ["сумма", "штраф тг", "amount"],
            },
            {
                "key": "status",
                "label": "Статус",
                "required": False,
                "description": "NEW, NOTIFIED, PAID, REFUSED, DISPUTED",
                "example": "NEW",
                "aliases": ["статус", "status"],
            },
            {
                "key": "notes",
                "label": "Примечание / организация",
                "required": False,
                "description": "Примечание или организация (мега/элит)",
                "example": "ТОО Meganet",
                "aliases": ["примечание", "орг", "организация", "notes"],
            },
        ],
    },
    "maintenance": {
        "label": "ТО и ремонт",
        "sheet_hints": ["9) то", "то,", "рем", "куз поврежд", "кузовные", "maintenance", "данные"],
        "fields": [
            {
                "key": "plate_number",
                "label": "Гос. номер",
                "required": True,
                "description": "Госномер автомобиля",
                "example": "076GI02",
                "aliases": ["гос номер", "гос.номер", "грнз авто", "грнз", "plate"],
            },
            {
                "key": "request_date",
                "label": "Дата заявки / выявления",
                "required": False,
                "description": "Дата обращения или обнаружения неисправности",
                "example": "18.06.2026",
                "aliases": ["дата запроса", "дата заявки", "дата", "request_date"],
            },
            {
                "key": "appointment_date",
                "label": "Дата записи на СТО",
                "required": False,
                "description": "Запланированная дата заезда",
                "example": "20.06.2026",
                "aliases": ["дата запись на прохождение", "дата записи", "запись на сто", "appointment_date"],
            },
            {
                "key": "completion_date",
                "label": "Дата завершения",
                "required": False,
                "description": "Когда работы выполнены",
                "example": "21.06.2026",
                "aliases": ["дата завершения", "дата окончания", "выполнено", "completion_date"],
            },
            {
                "key": "mileage_at_service",
                "label": "Пробег при ТО",
                "required": False,
                "description": "Пробег в км (если текст — уйдет в описание работ)",
                "example": "19276",
                "aliases": ["пробег", "mileage_at_service", "одометр"],
            },
            {
                "key": "service_type",
                "label": "Вид работ",
                "required": False,
                "description": "SCHEDULED_TO, REPAIR, TOW_TRUCK, BODY_DAMAGE, WINDSHIELD, WHEEL_ALIGNMENT",
                "example": "SCHEDULED_TO",
                "aliases": ["вид работ", "тип работ", "service_type", "категория"],
            },
            {
                "key": "contractor",
                "label": "Подрядчик / СТО",
                "required": False,
                "description": "Например: СТО Хабаров, ИП Мухраев",
                "example": "СТО Хабаров",
                "aliases": ["подрядчик", "сто", "исполнитель", "contractor"],
            },
            {
                "key": "cost",
                "label": "Стоимость (тг)",
                "required": False,
                "description": "Стоимость в тенге",
                "example": "45000",
                "aliases": ["стоимость", "сумма", "цена", "cost"],
            },
            {
                "key": "document_number",
                "label": "№ ЕРП / заказ-наряда",
                "required": False,
                "description": "Номер ЕРП или счета",
                "example": "ЕРП №5700",
                "aliases": ["документ", "№ ерп", "номер документа", "заказ наряд", "document_number"],
            },
            {
                "key": "status",
                "label": "Статус",
                "required": False,
                "description": "REQUESTED, SCHEDULED, IN_PROGRESS, COMPLETED, CANCELLED",
                "example": "REQUESTED",
                "aliases": ["статус", "status"],
            },
            {
                "key": "description",
                "label": "Описание работ / повреждения",
                "required": False,
                "description": "Что сломалось или какие работы требуются",
                "example": "Замена масла и фильтров",
                "aliases": ["описание", "работы", "повреждения", "неисправность", "description"],
            },
            {
                "key": "notes",
                "label": "Примечание",
                "required": False,
                "description": "Дополнительные заметки",
                "example": "Родько Михаил",
                "aliases": ["примечание", "комментарий", "notes"],
            },
        ],
    },
    "fuel": {
        "label": "ГСМ и пробег",
        "sheet_hints": ["6) гсм", "гсм и пробег", "гсм", "fuel", "данные"],
        "fields": [
            {
                "key": "plate_number",
                "label": "Гос. номер",
                "required": True,
                "description": "Госномер автомобиля",
                "example": "014GI02",
                "aliases": ["гос номер", "гос.номер", "грнз", "plate"],
            },
            {
                "key": "period_date",
                "label": "Дата периода",
                "required": False,
                "description": "Дата отчета по ГСМ (по умолчанию сегодня)",
                "example": "01.10.2026",
                "aliases": ["дата", "период", "дата периода", "period_date"],
            },
            {
                "key": "consumption_rate",
                "label": "Норма (л/100км)",
                "required": False,
                "description": "Норма расхода топлива",
                "example": "10.5",
                "aliases": ["норма в литр 100км", "норма расхода", "норма", "consumption_rate"],
            },
            {
                "key": "distance_traveled",
                "label": "Пробег (км)",
                "required": False,
                "description": "Пройденный пробег за период",
                "example": "2500",
                "aliases": ["пробег", "пробег км", "distance_traveled"],
            },
            {
                "key": "calculated_liters",
                "label": "Расчет по норме (л)",
                "required": False,
                "description": "Если не указан — вычисляется автоматически",
                "example": "262.5",
                "aliases": ["расчетный расход по норме л", "расчет по норме", "по норме", "calculated_liters"],
            },
            {
                "key": "actual_liters",
                "label": "Факт заправки (л)",
                "required": False,
                "description": "Фактически заправлено литров",
                "example": "270",
                "aliases": ["факт", "факт заправки", "заправлено", "фактический расход", "actual_liters"],
            },
            {
                "key": "fuel_card_number",
                "label": "№ топливной карты",
                "required": False,
                "description": "Номер карты ГСМ",
                "example": "96378",
                "aliases": ["№ карты гсм", "карта гсм", "топливная карта", "fuel_card_number"],
            },
            {
                "key": "driver_name",
                "label": "Водитель (ФИО)",
                "required": False,
                "description": "ФИО водителя (опционально)",
                "example": "Бейсенбай Аманжол",
                "aliases": ["фио водителя", "водитель", "фио", "driver"],
            },
            {
                "key": "notes",
                "label": "Примечание",
                "required": False,
                "description": "Комментарий",
                "example": "",
                "aliases": ["примечание", "комментарий", "notes"],
            },
        ],
    },
}


def get_entity_meta(entity: str) -> Dict[str, Any]:
    cfg = ENTITY_CONFIGS.get(entity)
    if not cfg:
        raise ValueError(f"Неизвестный раздел импорта: {entity}")
    return {
        "entity": entity,
        "label": cfg["label"],
        "fields": [
            {
                "key": f["key"],
                "label": f["label"],
                "required": f["required"],
                "description": f["description"],
                "example": f["example"],
            }
            for f in cfg["fields"]
        ],
    }


def generate_template_workbook(entity: str) -> bytes:
    """Generates a clean 2-sheet .xlsx template (Данные + Инструкция) for the requested entity."""
    cfg = ENTITY_CONFIGS.get(entity)
    if not cfg:
        raise ValueError(f"Неизвестный раздел импорта: {entity}")

    wb = openpyxl.Workbook()
    ws_data = wb.active
    ws_data.title = "Данные"
    ws_info = wb.create_sheet("Инструкция")

    header_font = Font(bold=True, color="FFFFFF", size=11)
    header_fill = PatternFill(start_color="1D4ED8", end_color="1D4ED8", fill_type="solid")
    required_fill = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
    example_fill = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
    thin_border = Border(
        left=Side(style="thin", color="CBD5E1"),
        right=Side(style="thin", color="CBD5E1"),
        top=Side(style="thin", color="CBD5E1"),
        bottom=Side(style="thin", color="CBD5E1"),
    )

    fields = cfg["fields"]
    for col_idx, field in enumerate(fields, 1):
        title = f"{field['label']} *" if field["required"] else field["label"]
        cell_hdr = ws_data.cell(row=1, column=col_idx, value=title)
        cell_hdr.font = header_font
        cell_hdr.fill = required_fill if field["required"] else header_fill
        cell_hdr.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell_hdr.border = thin_border

        cell_ex = ws_data.cell(row=2, column=col_idx, value=field["example"])
        cell_ex.fill = example_fill
        cell_ex.border = thin_border

        width = max(len(title), len(str(field["example"])), 16) + 4
        ws_data.column_dimensions[get_column_letter(col_idx)].width = min(width, 40)

    ws_data.row_dimensions[1].height = 28
    ws_data.freeze_panes = "A2"

    # Instruction sheet
    info_headers = ["Колонка", "Обязательность", "Описание и формат", "Пример"]
    for col_idx, h in enumerate(info_headers, 1):
        c = ws_info.cell(row=1, column=col_idx, value=h)
        c.font = header_font
        c.fill = header_fill
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = thin_border

    for r_idx, field in enumerate(fields, 2):
        row_vals = [
            field["label"],
            "Обязательно" if field["required"] else "Необязательно",
            field["description"],
            field["example"],
        ]
        for c_idx, val in enumerate(row_vals, 1):
            cell = ws_info.cell(row=r_idx, column=c_idx, value=val)
            cell.border = thin_border
            cell.alignment = Alignment(vertical="center", wrap_text=True)

    ws_info.column_dimensions["A"].width = 28
    ws_info.column_dimensions["B"].width = 16
    ws_info.column_dimensions["C"].width = 58
    ws_info.column_dimensions["D"].width = 24
    ws_info.freeze_panes = "A2"

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Reference cache & entity lookup helpers
# ---------------------------------------------------------------------------

class ReferenceCache:
    """In-memory normalized lookup cache built per inspect/commit call."""

    def __init__(self, db: Session):
        self.db = db
        self.vehicles_by_key: Dict[str, Vehicle] = {}
        for v in db.query(Vehicle).options(joinedload(Vehicle.company), joinedload(Vehicle.department)).all():
            k = normalize_plate_key(v.plate_number)
            if k:
                self.vehicles_by_key[k] = v

        self.companies_by_norm: Dict[str, Company] = {}
        self.all_companies: List[Company] = db.query(Company).all()
        for c in self.all_companies:
            self.companies_by_norm[c.name.lower()] = c
            if c.code:
                self.companies_by_norm[c.code.lower()] = c

        self.departments_by_norm: Dict[str, Department] = {}
        self.all_departments: List[Department] = db.query(Department).all()
        for d in self.all_departments:
            self.departments_by_norm[d.name.lower()] = d

        self.drivers_by_full: Dict[str, Driver] = {}
        self.drivers_by_phone10: Dict[str, Driver] = {}
        self.drivers_by_first2: Dict[str, List[Driver]] = {}
        self.drivers_by_surname_init: Dict[str, List[Driver]] = {}
        self.all_drivers: List[Driver] = db.query(Driver).all()
        for drv in self.all_drivers:
            self._index_driver(drv)

        # Preload existing keys for fast duplicate checks
        self.fines_by_notice_digits: Dict[str, Fine] = {}
        self.fines_by_notice_raw: Dict[str, Fine] = {}
        for fn in db.query(Fine).all():
            raw_k = fn.notice_number.strip().lower()
            self.fines_by_notice_raw[raw_k] = fn
            digits = re.sub(r"\D", "", fn.notice_number)
            if len(digits) >= 8:
                self.fines_by_notice_digits[digits] = fn

        self.assignments = db.query(DriverAssignment).all()
        self.waybills = db.query(Waybill).all()
        self.maintenance_records = db.query(MaintenanceRecord).all()
        self.fuel_logs = db.query(FuelLog).all()

    def _driver_norm_variants(self, name: str) -> List[str]:
        s = strip_role_prefix(name).lower()
        s = re.sub(r"[^a-zа-яёәғқңөұүһі\s\-]", " ", s)
        s = re.sub(r"\s+", " ", s).strip()
        if not s:
            return []
        variants = [s]
        # Handle common Kaz/Rus spelling variants found in Excel sheets
        alt = s.replace("бисембай", "бейсенбай").replace("қ", "к").replace("ғ", "г").replace("ұ", "у").replace("ү", "у").replace("ә", "а").replace("ө", "о").replace("ң", "н").replace("һ", "х").replace("і", "и")
        if alt != s:
            variants.append(alt)
        return variants

    def _index_driver(self, drv: Driver) -> None:
        for var in self._driver_norm_variants(drv.full_name):
            self.drivers_by_full[var] = drv
            parts = var.split()
            if len(parts) >= 2:
                key2 = f"{parts[0]} {parts[1]}"
                self.drivers_by_first2.setdefault(key2, []).append(drv)
                # Also index reversed pair in case Excel has Имя Фамилия
                rev2 = f"{parts[1]} {parts[0]}"
                self.drivers_by_first2.setdefault(rev2, []).append(drv)
                init_key = f"{parts[0]} {parts[1][0]}"
                if drv not in self.drivers_by_surname_init.setdefault(init_key, []):
                    self.drivers_by_surname_init[init_key].append(drv)
        ph = normalize_phone(drv.phone)
        if ph and len(ph) >= 10:
            self.drivers_by_phone10[ph[-10:]] = drv

    def register_new_driver(self, drv: Driver) -> None:
        self.all_drivers.append(drv)
        self._index_driver(drv)

    def resolve_company(self, raw: Optional[str]) -> Optional[Company]:
        s = clean_cell(raw)
        if not s:
            return None
        low = s.lower()
        if low in self.companies_by_norm:
            return self.companies_by_norm[low]
        syn_map = [
            ("meganet", "Meganet"),
            ("мега", "Meganet"),
            ("epb", "EPB"),
            ("elite", "EPB"),
            ("элит", "EPB"),
            ("nls", "NLS"),
            ("нлс", "NLS"),
            ("cck", "CCK"),
            ("сск", "CCK"),
            ("связьсервис", "CCK"),
        ]
        # Notice EPB(Meganet) / Meganet (EPB) -> prefer EPB if EPB explicitly mentioned alongside, else Meganet
        if "epb" in low or "элит" in low:
            for c in self.all_companies:
                if (c.code or "").lower() == "epb" or "elite" in c.name.lower():
                    return c
        for token, code in syn_map:
            if token in low:
                c = self.companies_by_norm.get(code.lower())
                if c:
                    return c
        return None

    def resolve_department(self, raw: Optional[str]) -> Optional[Department]:
        s = clean_cell(raw)
        if not s:
            return None
        low = s.lower()
        if low in self.departments_by_norm:
            return self.departments_by_norm[low]

        alias_rules = [
            (("юз", "юго-запад", "юго запад"), "Юго-Запад"),
            (("юв", "юго-восток", "юго восток"), "Юго-Восток"),
            (("сев", "северный"), "Северный"),
            (("каск", "каскелен"), "Каскелен"),
            (("иссык",), "Иссык"),
            (("капч", "капчагай", "конаев"), "Капчагай"),
            (("волс", "развит"), "ВОЛС (Отдел развития)"),
            (("лкс", "линейно"), "ЛКС (Линейно-кабельные сети)"),
            (("оис", "инженерн"), "ОИС (Инженерные системы)"),
            (("оор", "отэ", "аварийн"), "Аварийно-оперативное реагирование (ОТЭ/ООР)"),
            (("шымк", "чимк"), "Шымкент (Филиал)"),
            (("закуп", "снабж"), "Закуп и Снабжение"),
            (("сб", "безопасн"), "Служба безопасности (СБ)"),
            (("автобаз", "емцова"), "Автобаза (Емцова 11)"),
        ]
        for tokens, target_name in alias_rules:
            if any(t == low or (len(t) >= 3 and t in low) for t in tokens):
                d = self.departments_by_norm.get(target_name.lower())
                if d:
                    return d
        for d in self.all_departments:
            if low in d.name.lower():
                return d
        return None

    def resolve_driver(self, name: Optional[str], phone: Optional[str] = None) -> Optional[Driver]:
        ph = normalize_phone(phone)
        if ph and len(ph) >= 10:
            found_ph = self.drivers_by_phone10.get(ph[-10:])
            if found_ph:
                return found_ph
        if not name:
            return None
        for var in self._driver_norm_variants(name):
            if var in self.drivers_by_full:
                return self.drivers_by_full[var]
            parts = var.split()
            if len(parts) >= 2:
                key2 = f"{parts[0]} {parts[1]}"
                candidates = self.drivers_by_first2.get(key2, [])
                if len(candidates) == 1:
                    return candidates[0]
                if len(candidates) > 1:
                    return candidates[0]
                if len(parts[1]) == 1:
                    init_key = f"{parts[0]} {parts[1]}"
                    init_cands = self.drivers_by_surname_init.get(init_key, [])
                    if len(init_cands) == 1:
                        return init_cands[0]
        return None

    def auto_detect_driver_for_vehicle(self, vehicle_id: int, target_date: Optional[date]) -> Optional[Driver]:
        if target_date:
            # 1. Temporary/Shift covering target_date
            for a in sorted(self.assignments, key=lambda x: (x.start_date, x.id), reverse=True):
                if (
                    a.vehicle_id == vehicle_id
                    and a.assignment_type in ("TEMPORARY", "SHIFT")
                    and a.start_date <= target_date
                    and (a.end_date is None or a.end_date >= target_date)
                ):
                    return next((d for d in self.all_drivers if d.id == a.driver_id), None)
            # 2. Waybill covering target_date
            for w in sorted(self.waybills, key=lambda x: (x.issue_date, x.id), reverse=True):
                if (
                    w.vehicle_id == vehicle_id
                    and w.issue_date <= target_date
                    and (w.valid_until is None or w.valid_until >= target_date)
                ):
                    return next((d for d in self.all_drivers if d.id == w.driver_id), None)
        # 3. Active PRIMARY assignment
        for a in sorted(self.assignments, key=lambda x: (x.is_active, x.start_date, x.id), reverse=True):
            if a.vehicle_id == vehicle_id and a.is_active:
                return next((d for d in self.all_drivers if d.id == a.driver_id), None)
        return None


# ---------------------------------------------------------------------------
# Excel workbook reader, sheet picker, header detection & column mapper
# ---------------------------------------------------------------------------

def _score_header_row(row_vals: Tuple[Any, ...], entity: str) -> int:
    cfg = ENTITY_CONFIGS[entity]
    alias_set = set()
    for f in cfg["fields"]:
        alias_set.add(_norm_header(f["label"]))
        for a in f["aliases"]:
            alias_set.add(_norm_header(a))

    score = 0
    seen_texts = 0
    for cell in row_vals[:MAX_IMPORT_COLS]:
        c = clean_cell(cell)
        if not c or len(c) > 60:
            continue
        norm = _norm_header(c)
        if not norm or norm.isdigit():
            continue
        seen_texts += 1
        if norm in alias_set:
            score += 5
        elif any(a in norm for a in alias_set if len(a) >= 4):
            score += 2
    # Bonus for typical header tokens
    row_text = " ".join(_norm_header(str(x)) for x in row_vals[:MAX_IMPORT_COLS] if x is not None)
    if "гос" in row_text and "номер" in row_text:
        score += 4
    if seen_texts >= 3 and score > 0:
        score += 1
    return score


def detect_header_row(ws: Any, entity: str) -> int:
    best_row = 1
    best_score = -1
    for r_idx, row in enumerate(ws.iter_rows(min_row=1, max_row=20, max_col=MAX_IMPORT_COLS, values_only=True), 1):
        sc = _score_header_row(row, entity)
        if sc > best_score:
            best_score = sc
            best_row = r_idx
    return best_row


def pick_best_sheet(wb: openpyxl.Workbook, entity: str) -> str:
    cfg = ENTITY_CONFIGS[entity]
    best_name = wb.sheetnames[0]
    best_score = -999
    for sh_name in wb.sheetnames:
        ws = wb[sh_name]
        # Skip empty sheets quickly
        has_any = False
        best_hdr_sc = 0
        for r_idx, row in enumerate(ws.iter_rows(min_row=1, max_row=20, max_col=MAX_IMPORT_COLS, values_only=True), 1):
            if any(clean_cell(v) is not None for v in row):
                has_any = True
            sc = _score_header_row(row, entity)
            if sc > best_hdr_sc:
                best_hdr_sc = sc
        if not has_any:
            continue
        total = best_hdr_sc
        low_sh = sh_name.lower()
        for hint in cfg.get("sheet_hints", []):
            if hint in low_sh:
                total += 10
                break
        if total > best_score:
            best_score = total
            best_name = sh_name
    return best_name


def auto_map_columns(headers: List[Dict[str, Any]], entity: str) -> Dict[str, Optional[int]]:
    """
    Greedily maps each entity field key to the best matching header column index.
    Never assigns the same column index to two different fields.
    """
    cfg = ENTITY_CONFIGS[entity]
    mapping: Dict[str, Optional[int]] = {f["key"]: None for f in cfg["fields"]}
    used_cols = set()

    norm_headers = [(h["col_index"], _norm_header(h["title"])) for h in headers]

    # Pass 1: exact alias matches
    for field in cfg["fields"]:
        field_norms = [_norm_header(field["label"])] + [_norm_header(a) for a in field["aliases"]]
        for col_idx, h_norm in norm_headers:
            if col_idx in used_cols or not h_norm:
                continue
            if h_norm in field_norms:
                mapping[field["key"]] = col_idx
                used_cols.add(col_idx)
                break

    # Pass 2: substring matches
    for field in cfg["fields"]:
        if mapping[field["key"]] is not None:
            continue
        field_norms = [_norm_header(field["label"])] + [_norm_header(a) for a in field["aliases"]]
        best_col = None
        best_len = 0
        for col_idx, h_norm in norm_headers:
            if col_idx in used_cols or not h_norm:
                continue
            for alias in field_norms:
                if len(alias) >= 3 and (alias in h_norm or h_norm in alias):
                    if len(alias) > best_len:
                        best_len = len(alias)
                        best_col = col_idx
        if best_col is not None:
            mapping[field["key"]] = best_col
            used_cols.add(best_col)

    return mapping


def _read_sheet_table(
    file_bytes: bytes,
    entity: str,
    sheet_name: Optional[str],
    header_row: Optional[int],
) -> Dict[str, Any]:
    """Reads workbook safely with empty-row streak cutoff and builds headers + raw rows."""
    wb = openpyxl.load_workbook(io.BytesIO(file_bytes), read_only=True, data_only=True)
    try:
        sheets = list(wb.sheetnames)
        if not sheets:
            raise ValueError("Файл Excel не содержит листов")
        selected_sheet = sheet_name if sheet_name and sheet_name in sheets else pick_best_sheet(wb, entity)
        ws = wb[selected_sheet]

        hdr_row_num = header_row if header_row and header_row >= 1 else detect_header_row(ws, entity)

        raw_header_tuple: Tuple[Any, ...] = ()
        data_rows: List[Tuple[int, Tuple[Any, ...]]] = []
        empty_streak = 0

        for r_idx, row in enumerate(
            ws.iter_rows(min_row=1, max_row=hdr_row_num + MAX_IMPORT_ROWS, max_col=MAX_IMPORT_COLS, values_only=True),
            1,
        ):
            if r_idx < hdr_row_num:
                continue
            if r_idx == hdr_row_num:
                raw_header_tuple = row
                continue

            if any(clean_cell(v) is not None for v in row):
                empty_streak = 0
                data_rows.append((r_idx, row))
                if len(data_rows) >= MAX_IMPORT_ROWS:
                    break
            else:
                empty_streak += 1
                if empty_streak >= EMPTY_STREAK_LIMIT:
                    break

        # Determine effective number of columns
        max_col_used = len(raw_header_tuple)
        for _, r_vals in data_rows[:20]:
            for idx in range(len(r_vals), 0, -1):
                if clean_cell(r_vals[idx - 1]) is not None:
                    max_col_used = max(max_col_used, idx)
                    break
        max_col_used = min(max(max_col_used, 1), MAX_IMPORT_COLS)

        headers: List[Dict[str, Any]] = []
        for col_0 in range(max_col_used):
            hdr_val = clean_cell(raw_header_tuple[col_0]) if col_0 < len(raw_header_tuple) else None
            # Strip trailing required marker '*' if from our own template
            if hdr_val:
                hdr_val_clean = re.sub(r"\s*\*$", "", hdr_val).strip()
            else:
                hdr_val_clean = f"Колонка {get_column_letter(col_0 + 1)}"

            sample_val = None
            for _, r_vals in data_rows[:15]:
                if col_0 < len(r_vals):
                    cv = clean_cell(r_vals[col_0])
                    if cv is not None:
                        sample_val = cv[:60]
                        break

            headers.append({
                "col_index": col_0,
                "col_letter": get_column_letter(col_0 + 1),
                "title": hdr_val_clean,
                "sample": sample_val,
            })

        return {
            "sheets": sheets,
            "selected_sheet": selected_sheet,
            "header_row": hdr_row_num,
            "headers": headers,
            "data_rows": data_rows,
        }
    finally:
        wb.close()


# ---------------------------------------------------------------------------
# Status mappers
# ---------------------------------------------------------------------------

def _map_vehicle_status(raw: Optional[str]) -> Optional[str]:
    if not raw:
        return None
    low = raw.lower().strip()
    if low in {"active", "на линии", "активен", "в работе", "работает"}:
        return "ACTIVE"
    if low in {"repair", "ремонт", "на ремонте", "сто"} or "ремонт" in low:
        return "REPAIR"
    if low in {"write_off", "списание", "списан"} or "списан" in low:
        return "WRITE_OFF"
    if low in {"reserve", "резерв", "свободен", "свободна"}:
        return "RESERVE"
    if low in {"sold", "продан", "продана"}:
        return "SOLD"
    return None


def _map_driver_status(raw: Optional[str]) -> Optional[str]:
    if not raw:
        return None
    low = raw.lower().strip()
    if low in {"active", "активен", "работает"}:
        return "ACTIVE"
    if low in {"vacation", "отпуск"} or "отпуск" in low:
        return "VACATION"
    if low in {"sick_leave", "больничный"} or "больнич" in low:
        return "SICK_LEAVE"
    if low in {"dismissed", "уволен", "уволился"} or "увол" in low:
        return "DISMISSED"
    if low in {"suspended", "отстранен"} or "отстран" in low:
        return "SUSPENDED"
    return None


def _map_waybill_status(raw: Optional[str]) -> Optional[str]:
    if not raw:
        return None
    low = raw.lower().strip()
    if low in {"returned", "сдан", "закрыт", "ок", "да"} or ("сдал" in low and "не" not in low):
        return "RETURNED"
    if low in {"lost", "утерян", "утеря"}:
        return "LOST"
    if low in {"overdue", "просрочен", "не сдан"} or "не сдал" in low:
        return "OVERDUE"
    if low in {"issued", "выдан"}:
        return "ISSUED"
    return None


def _map_assignment_type(raw: Optional[str]) -> str:
    if not raw:
        return "PRIMARY"
    low = raw.lower().strip()
    if "времен" in low or "замен" in low or "пересад" in low or low == "temporary":
        return "TEMPORARY"
    if "смен" in low or low == "shift":
        return "SHIFT"
    return "PRIMARY"


def _map_fine_status(raw: Optional[str]) -> Optional[str]:
    if not raw:
        return None
    low = raw.lower().strip()
    # Check refusal/dispute/negative phrases BEFORE generic 'оплат' substring!
    if any(k in low for k in ("отказ", "не призна")):
        return "REFUSED"
    if any(k in low for k in ("не опла", "неопла", "не гаш")):
        return "NEW"
    if low in {"disputed", "оспорен", "спорный"} or "оспор" in low:
        return "DISPUTED"
    if low in {"notified", "оповещен", "отправлено"}:
        return "NOTIFIED"
    if low in {"paid", "оплачен", "оплачено"} or "оплат" in low or "оплач" in low:
        return "PAID"
    if low in {"new", "новый"}:
        return "NEW"
    return None


def _map_maint_status(raw: Optional[str]) -> Optional[str]:
    if not raw:
        return None
    low = raw.lower().strip()
    if low in {"completed", "завершен", "выполнено", "готов"} or "выполн" in low:
        return "COMPLETED"
    if low in {"in_progress", "в работе", "ремонт"}:
        return "IN_PROGRESS"
    if low in {"scheduled", "записан", "запись"}:
        return "SCHEDULED"
    if low in {"cancelled", "отменен", "не нужен"} or "отмен" in low:
        return "CANCELLED"
    if low in {"requested", "заявка"}:
        return "REQUESTED"
    return None


def _map_maint_type(raw: Optional[str]) -> Optional[str]:
    if not raw:
        return None
    up = raw.strip().upper()
    if up in {"SCHEDULED_TO", "BODY_DAMAGE", "TOW_TRUCK", "WINDSHIELD", "WHEEL_ALIGNMENT", "REPAIR"}:
        return up
    return _detect_service_type(raw)


# ---------------------------------------------------------------------------
# Row parser & evaluator for all 7 entities
# ---------------------------------------------------------------------------

def _get_mapped(row: Tuple[Any, ...], mapping: Dict[str, Optional[int]], key: str) -> Any:
    idx = mapping.get(key)
    if idx is None or idx < 0 or idx >= len(row):
        return None
    return row[idx]


def _evaluate_rows(
    entity: str,
    rows: List[Tuple[int, Tuple[Any, ...]]],
    mapping: Dict[str, Optional[int]],
    cache: ReferenceCache,
    selected_sheet: str,
    mode: str,
    default_period_month: Optional[str],
    create_missing_drivers: bool,
) -> List[Dict[str, Any]]:
    evaluated: List[Dict[str, Any]] = []
    sheet_period = detect_period_from_sheet_name(selected_sheet)

    # Track duplicates within the same spreadsheet
    seen_vehicle_keys = set()
    seen_fine_keys = set()

    for row_num, row in rows:
        errors: List[str] = []
        warnings: List[str] = []
        action = "skip"
        summary_key = ""
        parsed: Dict[str, Any] = {}

        if entity == "vehicles":
            raw_plate = _get_mapped(row, mapping, "plate_number")
            plate_key = normalize_plate_key(raw_plate)
            brand = clean_cell(_get_mapped(row, mapping, "brand_model"))
            if not plate_key:
                # Skip summary/empty lines without plate
                if not any(clean_cell(x) for x in row):
                    action = "skip"
                else:
                    action = "skip"
                    warnings.append("Нет госномера")
                evaluated.append({
                    "row_num": row_num,
                    "action": action,
                    "key": clean_cell(raw_plate) or f"Строка {row_num}",
                    "summary": "Пропущена (без госномера)",
                    "errors": errors,
                    "warnings": warnings,
                    "parsed": parsed,
                })
                continue

            if plate_key in seen_vehicle_keys:
                warnings.append("Дубликат госномера в файле")
            seen_vehicle_keys.add(plate_key)

            existing_v = cache.vehicles_by_key.get(plate_key)
            fuel_type = clean_cell(_get_mapped(row, mapping, "fuel_type"))
            comp = cache.resolve_company(_get_mapped(row, mapping, "company_name"))
            dept = cache.resolve_department(_get_mapped(row, mapping, "department_name"))
            vin = clean_cell(_get_mapped(row, mapping, "vin"))
            tp_num = clean_cell(_get_mapped(row, mapping, "tech_passport_number"))
            tp_date = parse_excel_date(_get_mapped(row, mapping, "tech_passport_date"))
            color = clean_cell(_get_mapped(row, mapping, "color"))
            fuel_card = clean_cell(_get_mapped(row, mapping, "fuel_card_number"))
            lease = clean_cell(_get_mapped(row, mapping, "lease_contract"))
            ins_exp = parse_excel_date(_get_mapped(row, mapping, "insurance_expiry"))
            insp_exp = parse_excel_date(_get_mapped(row, mapping, "inspection_expiry"))
            has_gps = parse_bool_flag(_get_mapped(row, mapping, "has_gps"))
            has_branding = parse_bool_flag(_get_mapped(row, mapping, "has_branding"))
            status_val = _map_vehicle_status(clean_cell(_get_mapped(row, mapping, "status")))
            mileage = parse_int_number(_get_mapped(row, mapping, "current_mileage"))
            loc_notes = clean_cell(_get_mapped(row, mapping, "location_notes"))
            notes = clean_cell(_get_mapped(row, mapping, "notes"))

            parsed = {
                "plate_number": plate_key,
                "plate_display": format_plate_display(plate_key),
                "brand_model": brand,
                "fuel_type": fuel_type,
                "company_id": comp.id if comp else None,
                "company_label": comp.name if comp else None,
                "department_id": dept.id if dept else None,
                "department_label": dept.name if dept else None,
                "vin": vin,
                "tech_passport_number": tp_num,
                "tech_passport_date": tp_date,
                "color": color,
                "fuel_card_number": fuel_card,
                "lease_contract": lease,
                "insurance_expiry": ins_exp,
                "inspection_expiry": insp_exp,
                "has_gps": has_gps,
                "has_branding": has_branding,
                "status": status_val,
                "current_mileage": mileage,
                "location_notes": loc_notes,
                "notes": notes,
            }

            if existing_v:
                action = "skip" if mode == "create_only" else "update"
                if action == "skip":
                    warnings.append("Авто уже в базе (режим только новые)")
            else:
                if not brand:
                    action = "error"
                    errors.append("Для нового авто требуется марка/модель")
                else:
                    action = "create"

            summary_key = parsed["plate_display"]
            summary_txt = f"{brand or (existing_v.brand_model if existing_v else '')}"
            if comp:
                summary_txt += f" · {comp.code or comp.name}"
            if has_gps:
                summary_txt += " · GPS"
            if has_branding:
                summary_txt += " · Бренд"

            evaluated.append({
                "row_num": row_num,
                "action": action,
                "key": summary_key,
                "summary": summary_txt.strip(" ·"),
                "errors": errors,
                "warnings": warnings,
                "parsed": parsed,
                "existing_id": existing_v.id if existing_v else None,
            })

        elif entity == "drivers":
            raw_fio = clean_cell(_get_mapped(row, mapping, "full_name"))
            if not raw_fio:
                action = "skip"
                warnings.append("Пустое ФИО")
                evaluated.append({
                    "row_num": row_num,
                    "action": action,
                    "key": f"Строка {row_num}",
                    "summary": "Пропущена",
                    "errors": errors,
                    "warnings": warnings,
                    "parsed": {},
                })
                continue

            fio_clean = strip_role_prefix(raw_fio)
            if not _is_plausible_driver_name(fio_clean):
                action = "skip"
                warnings.append(f"Не похоже на ФИО: {raw_fio[:35]}")
                evaluated.append({
                    "row_num": row_num,
                    "action": action,
                    "key": raw_fio[:35],
                    "summary": "Пропущена (служебная заметка)",
                    "errors": errors,
                    "warnings": warnings,
                    "parsed": {},
                })
                continue

            phone = normalize_phone(_get_mapped(row, mapping, "phone"))
            position = clean_cell(_get_mapped(row, mapping, "position"))
            dept = cache.resolve_department(_get_mapped(row, mapping, "department_name"))
            status_val = _map_driver_status(clean_cell(_get_mapped(row, mapping, "status")))
            contract = clean_cell(_get_mapped(row, mapping, "driving_contract_number"))
            notes = clean_cell(_get_mapped(row, mapping, "notes"))

            existing_d = cache.resolve_driver(fio_clean, phone)
            parsed = {
                "full_name": fio_clean,
                "phone": phone,
                "position": position or "Водитель",
                "department_id": dept.id if dept else None,
                "department_label": dept.name if dept else None,
                "status": status_val,
                "driving_contract_number": contract,
                "notes": notes,
            }
            if existing_d:
                action = "skip" if mode == "create_only" else "update"
                if action == "skip":
                    warnings.append("Водитель уже в базе")
            else:
                action = "create"

            evaluated.append({
                "row_num": row_num,
                "action": action,
                "key": fio_clean,
                "summary": f"{phone or 'без тел.'} · {dept.name if dept else (position or 'Водитель')}",
                "errors": errors,
                "warnings": warnings,
                "parsed": parsed,
                "existing_id": existing_d.id if existing_d else None,
            })

        elif entity == "assignments":
            plate_key = normalize_plate_key(_get_mapped(row, mapping, "plate_number"))
            drv_info = parse_driver_cell(_get_mapped(row, mapping, "driver_name"))
            phone = normalize_phone(_get_mapped(row, mapping, "phone")) or drv_info["phone"]
            if not plate_key:
                evaluated.append({
                    "row_num": row_num,
                    "action": "skip",
                    "key": f"Строка {row_num}",
                    "summary": "Нет госномера",
                    "errors": [],
                    "warnings": ["Нет госномера"],
                    "parsed": {},
                })
                continue

            vehicle = cache.vehicles_by_key.get(plate_key)
            if not vehicle:
                evaluated.append({
                    "row_num": row_num,
                    "action": "error",
                    "key": plate_key,
                    "summary": "Авто не найдено в Автопарке",
                    "errors": [f"Авто {plate_key} не найдено в базе"],
                    "warnings": [],
                    "parsed": {},
                })
                continue

            drv_name = drv_info["driver_name"]
            if not drv_name:
                evaluated.append({
                    "row_num": row_num,
                    "action": "skip",
                    "key": vehicle.plate_display,
                    "summary": "Водитель не указан",
                    "errors": [],
                    "warnings": ["Водитель не распознан"],
                    "parsed": {},
                })
                continue

            existing_d = cache.resolve_driver(drv_name, phone)
            if not existing_d and not create_missing_drivers:
                evaluated.append({
                    "row_num": row_num,
                    "action": "error",
                    "key": vehicle.plate_display,
                    "summary": f"Водитель «{drv_name}» не найден",
                    "errors": [f"Водитель «{drv_name}» не найден в базе"],
                    "warnings": [],
                    "parsed": {},
                })
                continue
            if not existing_d:
                warnings.append(f"Будет создан водитель: {drv_name}")

            start_d = parse_excel_date(_get_mapped(row, mapping, "start_date")) or drv_info["issue_date"] or date.today()
            end_d = parse_excel_date(_get_mapped(row, mapping, "end_date")) or drv_info["valid_until"]
            a_type = _map_assignment_type(clean_cell(_get_mapped(row, mapping, "assignment_type")))
            reason = clean_cell(_get_mapped(row, mapping, "reason"))
            notes = clean_cell(_get_mapped(row, mapping, "notes")) or drv_info["extra_notes"]

            existing_a = None
            if existing_d:
                for a in cache.assignments:
                    if (
                        a.vehicle_id == vehicle.id
                        and a.driver_id == existing_d.id
                        and a.start_date == start_d
                        and a.assignment_type == a_type
                    ):
                        existing_a = a
                        break

            parsed = {
                "vehicle_id": vehicle.id,
                "plate_display": vehicle.plate_display,
                "driver_id": existing_d.id if existing_d else None,
                "driver_name": existing_d.full_name if existing_d else drv_name,
                "phone": phone,
                "department_id": vehicle.department_id,
                "start_date": start_d,
                "end_date": end_d,
                "assignment_type": a_type,
                "reason": reason,
                "notes": notes,
            }
            if existing_a:
                action = "skip" if mode == "create_only" else "update"
                if action == "skip":
                    warnings.append("Закрепление уже существует")
            else:
                action = "create"

            evaluated.append({
                "row_num": row_num,
                "action": action,
                "key": f"{vehicle.plate_display} → {parsed['driver_name']}",
                "summary": f"{start_d.strftime('%d.%m.%Y')} · {a_type}",
                "errors": errors,
                "warnings": warnings,
                "parsed": parsed,
                "existing_id": existing_a.id if existing_a else None,
            })

        elif entity == "waybills":
            plate_key = normalize_plate_key(_get_mapped(row, mapping, "plate_number"))
            if not plate_key:
                evaluated.append({
                    "row_num": row_num,
                    "action": "skip",
                    "key": f"Строка {row_num}",
                    "summary": "Нет госномера",
                    "errors": [],
                    "warnings": [],
                    "parsed": {},
                })
                continue

            vehicle = cache.vehicles_by_key.get(plate_key)
            if not vehicle:
                evaluated.append({
                    "row_num": row_num,
                    "action": "error",
                    "key": plate_key,
                    "summary": "Авто не найдено",
                    "errors": [f"Авто {plate_key} не найдено в Автопарке"],
                    "warnings": [],
                    "parsed": {},
                })
                continue

            drv_info = parse_driver_cell(_get_mapped(row, mapping, "driver_name"))
            if not drv_info["driver_name"]:
                evaluated.append({
                    "row_num": row_num,
                    "action": "skip",
                    "key": vehicle.plate_display,
                    "summary": drv_info["extra_notes"][:45] if drv_info["extra_notes"] else "Водитель не указан",
                    "errors": [],
                    "warnings": ["Водитель не указан / служебная заметка"],
                    "parsed": {},
                })
                continue

            existing_d = cache.resolve_driver(drv_info["driver_name"], drv_info["phone"])
            if not existing_d and not create_missing_drivers:
                evaluated.append({
                    "row_num": row_num,
                    "action": "error",
                    "key": vehicle.plate_display,
                    "summary": f"Водитель «{drv_info['driver_name']}» не найден",
                    "errors": [f"Водитель «{drv_info['driver_name']}» не найден"],
                    "warnings": [],
                    "parsed": {},
                })
                continue
            if not existing_d:
                warnings.append(f"Будет создан водитель: {drv_info['driver_name']}")

            raw_period = clean_cell(_get_mapped(row, mapping, "period_month"))
            period_m = None
            if raw_period and re.match(r"^20\d{2}-\d{2}$", raw_period):
                period_m = raw_period
            elif raw_period:
                period_m = detect_period_from_sheet_name(raw_period)

            issue_d = parse_excel_date(_get_mapped(row, mapping, "issue_date")) or drv_info["issue_date"]
            valid_d = parse_excel_date(_get_mapped(row, mapping, "valid_until")) or drv_info["valid_until"]

            period_m = (
                period_m
                or drv_info["period_month"]
                or (default_period_month if default_period_month else None)
                or sheet_period
                or (issue_d.strftime("%Y-%m") if issue_d else date.today().strftime("%Y-%m"))
            )

            if not issue_d:
                try:
                    yr, mo = map(int, period_m.split("-"))
                    issue_d = date(yr, mo, 1)
                except Exception:
                    issue_d = date.today()
            if not valid_d:
                try:
                    yr, mo = map(int, period_m.split("-"))
                    valid_d = date(yr, mo, monthrange(yr, mo)[1])
                except Exception:
                    valid_d = None

            raw_wb_num = clean_cell(_get_mapped(row, mapping, "waybill_number"))
            wb_num = raw_wb_num if raw_wb_num else f"ПЛ-{period_m}-{plate_key}"

            start_odo = parse_int_number(_get_mapped(row, mapping, "start_odometer")) or 0
            end_odo = parse_int_number(_get_mapped(row, mapping, "end_odometer")) or 0
            raw_status = clean_cell(_get_mapped(row, mapping, "status"))
            wb_status = _map_waybill_status(raw_status) or _map_waybill_status(clean_cell(_get_mapped(row, mapping, "driver_name"))) or "ISSUED"
            notes_parts = [clean_cell(_get_mapped(row, mapping, "notes")), drv_info["extra_notes"]]
            notes = " | ".join(p for p in notes_parts if p) or None

            existing_w = None
            for w in cache.waybills:
                if w.vehicle_id == vehicle.id and w.period_month == period_m and (
                    w.waybill_number == wb_num or (existing_d and w.driver_id == existing_d.id)
                ):
                    existing_w = w
                    break

            parsed = {
                "waybill_number": wb_num,
                "vehicle_id": vehicle.id,
                "plate_display": vehicle.plate_display,
                "driver_id": existing_d.id if existing_d else None,
                "driver_name": existing_d.full_name if existing_d else drv_info["driver_name"],
                "phone": drv_info["phone"],
                "department_id": vehicle.department_id,
                "period_month": period_m,
                "issue_date": issue_d,
                "valid_until": valid_d,
                "start_odometer": start_odo,
                "end_odometer": end_odo,
                "status": wb_status,
                "notes": notes,
            }

            if existing_w:
                action = "skip" if mode == "create_only" else "update"
                if action == "skip":
                    warnings.append("Путевой за этот период уже есть")
            else:
                action = "create"

            evaluated.append({
                "row_num": row_num,
                "action": action,
                "key": f"{vehicle.plate_display} · {period_m}",
                "summary": f"№ {wb_num} · {parsed['driver_name']}",
                "errors": errors,
                "warnings": warnings,
                "parsed": parsed,
                "existing_id": existing_w.id if existing_w else None,
            })

        elif entity == "fines":
            blob = parse_fine_blob(_get_mapped(row, mapping, "notice_number"))
            plate_key = normalize_plate_key(_get_mapped(row, mapping, "plate_number")) or blob["plate_hint"]
            notice_num = blob["notice_number"] or clean_cell(_get_mapped(row, mapping, "notice_number"))

            if not plate_key and not notice_num:
                evaluated.append({
                    "row_num": row_num,
                    "action": "skip",
                    "key": f"Строка {row_num}",
                    "summary": "Пустая строка",
                    "errors": [],
                    "warnings": [],
                    "parsed": {},
                })
                continue

            if not notice_num:
                evaluated.append({
                    "row_num": row_num,
                    "action": "error",
                    "key": plate_key or f"Строка {row_num}",
                    "summary": "Нет номера постановления",
                    "errors": ["Не найден номер постановления/протокола"],
                    "warnings": [],
                    "parsed": {},
                })
                continue

            vehicle = cache.vehicles_by_key.get(plate_key) if plate_key else None
            if not vehicle:
                evaluated.append({
                    "row_num": row_num,
                    "action": "error",
                    "key": plate_key or notice_num,
                    "summary": "Авто не найдено",
                    "errors": [f"Авто «{plate_key or 'не указано'}» не найдено в Автопарке"],
                    "warnings": [],
                    "parsed": {},
                })
                continue

            notice_digits = re.sub(r"\D", "", notice_num)
            dup_key = notice_digits if len(notice_digits) >= 8 else notice_num.lower()
            if dup_key in seen_fine_keys:
                warnings.append("Дубликат постановления в файле")
            seen_fine_keys.add(dup_key)

            violation_d = parse_excel_date(_get_mapped(row, mapping, "violation_date")) or blob["violation_date"]
            accounting_d = parse_excel_date(_get_mapped(row, mapping, "accounting_date"))
            raw_notified = clean_cell(_get_mapped(row, mapping, "driver_notified_date"))
            notified_d = parse_excel_date(raw_notified)
            raw_payment = clean_cell(_get_mapped(row, mapping, "payment_date"))
            payment_d = parse_excel_date(raw_payment)
            amount_val = parse_float_number(_get_mapped(row, mapping, "amount")) or 0.0
            status_val = _map_fine_status(clean_cell(_get_mapped(row, mapping, "status")))

            if not status_val:
                if payment_d or (raw_notified and "оплат" in raw_notified.lower()) or (raw_payment and "опла" in raw_payment.lower()):
                    status_val = "PAID"
                elif notified_d:
                    status_val = "NOTIFIED"
                else:
                    status_val = "NEW"

            raw_drv = clean_cell(_get_mapped(row, mapping, "driver_name"))
            driver = cache.resolve_driver(raw_drv) if raw_drv else None
            if not driver:
                driver = cache.auto_detect_driver_for_vehicle(vehicle.id, violation_d)

            notes_val = clean_cell(_get_mapped(row, mapping, "notes"))
            existing_f = (
                cache.fines_by_notice_digits.get(notice_digits)
                if len(notice_digits) >= 8
                else cache.fines_by_notice_raw.get(notice_num.strip().lower())
            )

            parsed = {
                "vehicle_id": vehicle.id,
                "plate_display": vehicle.plate_display,
                "driver_id": driver.id if driver else None,
                "driver_name": driver.full_name if driver else None,
                "notice_number": notice_num,
                "violation_date": violation_d,
                "accounting_date": accounting_d,
                "driver_notified_date": notified_d,
                "payment_date": payment_d,
                "amount": amount_val,
                "status": status_val,
                "in_official_memo": False if status_val == "PAID" else None,
                "notes": notes_val,
            }

            if existing_f:
                action = "skip" if mode == "create_only" else "update"
                if action == "skip":
                    warnings.append("Штраф уже есть в базе")
            else:
                action = "create"

            evaluated.append({
                "row_num": row_num,
                "action": action,
                "key": f"{vehicle.plate_display} · {notice_num}",
                "summary": f"{violation_d.strftime('%d.%m.%Y') if violation_d else 'без даты'} · {status_val}" + (f" · {driver.full_name}" if driver else ""),
                "errors": errors,
                "warnings": warnings,
                "parsed": parsed,
                "existing_id": existing_f.id if existing_f else None,
            })

        elif entity == "maintenance":
            plate_key = normalize_plate_key(_get_mapped(row, mapping, "plate_number"))
            if not plate_key:
                evaluated.append({
                    "row_num": row_num,
                    "action": "skip",
                    "key": f"Строка {row_num}",
                    "summary": "Нет госномера",
                    "errors": [],
                    "warnings": [],
                    "parsed": {},
                })
                continue

            vehicle = cache.vehicles_by_key.get(plate_key)
            if not vehicle:
                evaluated.append({
                    "row_num": row_num,
                    "action": "error",
                    "key": plate_key,
                    "summary": "Авто не найдено",
                    "errors": [f"Авто {plate_key} не найдено в Автопарке"],
                    "warnings": [],
                    "parsed": {},
                })
                continue

            raw_req = clean_cell(_get_mapped(row, mapping, "request_date"))
            req_d = parse_excel_date(raw_req)
            raw_appt = clean_cell(_get_mapped(row, mapping, "appointment_date"))
            appt_d = parse_excel_date(raw_appt)
            comp_d = parse_excel_date(_get_mapped(row, mapping, "completion_date"))
            raw_mile = clean_cell(_get_mapped(row, mapping, "mileage_at_service"))
            mileage_val = parse_int_number(_get_mapped(row, mapping, "mileage_at_service"))
            desc_val = clean_cell(_get_mapped(row, mapping, "description"))
            notes_val = clean_cell(_get_mapped(row, mapping, "notes"))
            doc_val = clean_cell(_get_mapped(row, mapping, "document_number"))
            contractor_val = clean_cell(_get_mapped(row, mapping, "contractor"))
            cost_val = parse_float_number(_get_mapped(row, mapping, "cost")) or 0.0

            # In sheet 9 ("ТО, рем, эвакуат геомет"), empty fleet rows only have plate/brand/company
            if not any([req_d, appt_d, comp_d, mileage_val is not None, raw_mile, desc_val, notes_val, doc_val, contractor_val]):
                evaluated.append({
                    "row_num": row_num,
                    "action": "skip",
                    "key": vehicle.plate_display,
                    "summary": "Нет данных по ТО/ремонту",
                    "errors": [],
                    "warnings": [],
                    "parsed": {},
                })
                continue

            # Build rich description from non-numeric mileage/request/appointment text if present
            desc_parts: List[str] = []
            if desc_val:
                desc_parts.append(desc_val)
            if raw_mile and mileage_val is None:
                desc_parts.append(raw_mile)
            if raw_req and not req_d:
                desc_parts.append(raw_req)
            elif raw_req and req_d and len(raw_req) > 14 and not re.fullmatch(r"20\d{2}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}:\d{2})?", raw_req):
                tail = re.sub(r"^\d{1,2}[./]\d{1,2}[./]\d{2,4}\s*", "", raw_req).strip()
                if tail and tail not in desc_parts:
                    desc_parts.append(tail)
            if raw_appt and not appt_d:
                desc_parts.append(raw_appt)
            elif raw_appt and appt_d and len(raw_appt) > 14 and not re.fullmatch(r"20\d{2}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}:\d{2})?", raw_appt):
                desc_parts.append(raw_appt)
            combined_desc = "; ".join(dict.fromkeys(p for p in desc_parts if p)) or None

            full_text_blob = " ".join(x for x in [combined_desc, notes_val, doc_val] if x)

            if not doc_val and full_text_blob:
                m_erp = re.search(r"(ЕРП\s*№?\s*\d+(?:\s*от\s*\d{2}\.\d{2}\.\d{2,4})?)", full_text_blob, flags=re.IGNORECASE)
                if m_erp:
                    doc_val = m_erp.group(1)
            if not contractor_val and full_text_blob:
                if "хабаров" in full_text_blob.lower():
                    contractor_val = "СТО Хабаров"
                elif "емцова" in full_text_blob.lower():
                    contractor_val = "База Емцова 11"

            raw_type = clean_cell(_get_mapped(row, mapping, "service_type"))
            s_type = _map_maint_type(raw_type) or _detect_service_type(full_text_blob)
            m_status = _map_maint_status(clean_cell(_get_mapped(row, mapping, "status")))
            if not m_status:
                if comp_d:
                    m_status = "COMPLETED"
                elif appt_d:
                    m_status = "SCHEDULED"
                else:
                    m_status = "REQUESTED"

            final_req_d = req_d or appt_d or comp_d or date.today()
            if not req_d and not appt_d and not comp_d and (
                (notes_val and "обслуживаем сами" in notes_val.lower())
                or (combined_desc and "обслуживаем сами" in combined_desc.lower())
            ):
                evaluated.append({
                    "row_num": row_num,
                    "action": "skip",
                    "key": vehicle.plate_display,
                    "summary": "Общая заметка (обслуживаем сами)",
                    "errors": [],
                    "warnings": ["Пропущена общая заметка без даты заявки"],
                    "parsed": {},
                })
                continue

            # Deduplicate against existing records
            existing_m = None
            doc_digits = re.sub(r"\D", "", doc_val.split("от")[0]) if doc_val else ""
            for m in cache.maintenance_records:
                if m.vehicle_id != vehicle.id:
                    continue
                if len(doc_digits) >= 3 and m.document_number:
                    m_digits = re.sub(r"\D", "", m.document_number.split("от")[0])
                    if doc_digits == m_digits:
                        existing_m = m
                        break
                if m.request_date == final_req_d and (
                    m.service_type == s_type
                    or (combined_desc and m.description and combined_desc[:18].lower() in m.description.lower())
                ):
                    existing_m = m
                    break

            parsed = {
                "vehicle_id": vehicle.id,
                "plate_display": vehicle.plate_display,
                "request_date": final_req_d,
                "appointment_date": appt_d,
                "completion_date": comp_d,
                "mileage_at_service": max(mileage_val or 0, 0),
                "service_type": s_type,
                "contractor": contractor_val,
                "cost": max(cost_val, 0.0),
                "document_number": doc_val,
                "status": m_status,
                "description": combined_desc,
                "notes": notes_val,
            }

            if existing_m:
                action = "skip" if mode == "create_only" else "update"
                if action == "skip":
                    warnings.append("Запись ТО уже есть")
            else:
                action = "create"

            evaluated.append({
                "row_num": row_num,
                "action": action,
                "key": f"{vehicle.plate_display} · {final_req_d.strftime('%d.%m.%Y')}",
                "summary": f"{s_type} · {(combined_desc or notes_val or '')[:45]}",
                "errors": errors,
                "warnings": warnings,
                "parsed": parsed,
                "existing_id": existing_m.id if existing_m else None,
            })

        elif entity == "fuel":
            plate_key = normalize_plate_key(_get_mapped(row, mapping, "plate_number"))
            if not plate_key:
                evaluated.append({
                    "row_num": row_num,
                    "action": "skip",
                    "key": f"Строка {row_num}",
                    "summary": "Нет госномера",
                    "errors": [],
                    "warnings": [],
                    "parsed": {},
                })
                continue

            vehicle = cache.vehicles_by_key.get(plate_key)
            if not vehicle:
                evaluated.append({
                    "row_num": row_num,
                    "action": "error",
                    "key": plate_key,
                    "summary": "Авто не найдено",
                    "errors": [f"Авто {plate_key} не найдено в Автопарке"],
                    "warnings": [],
                    "parsed": {},
                })
                continue

            rate = parse_float_number(_get_mapped(row, mapping, "consumption_rate"))
            dist = parse_int_number(_get_mapped(row, mapping, "distance_traveled"))
            calc_l = parse_float_number(_get_mapped(row, mapping, "calculated_liters"))
            actual_l = parse_float_number(_get_mapped(row, mapping, "actual_liters"))
            card = clean_cell(_get_mapped(row, mapping, "fuel_card_number"))
            notes_val = clean_cell(_get_mapped(row, mapping, "notes"))
            period_d = parse_excel_date(_get_mapped(row, mapping, "period_date")) or date.today()
            drv_name = clean_cell(_get_mapped(row, mapping, "driver_name"))
            driver = cache.resolve_driver(drv_name) if drv_name else None

            if rate is None and dist is None and actual_l is None and calc_l is None:
                evaluated.append({
                    "row_num": row_num,
                    "action": "skip",
                    "key": vehicle.plate_display,
                    "summary": "Нет числовых данных ГСМ",
                    "errors": [],
                    "warnings": [],
                    "parsed": {},
                })
                continue

            rate_f = max(rate or 0.0, 0.0)
            dist_i = max(dist or 0, 0)
            actual_f = max(actual_l or 0.0, 0.0)
            calc_f = max(calc_l, 0.0) if calc_l is not None else (round((dist_i * rate_f) / 100.0, 2) if rate_f > 0 and dist_i > 0 else 0.0)
            dev_f = round(actual_f - calc_f, 2)

            existing_fl = None
            for fl in cache.fuel_logs:
                if (
                    fl.vehicle_id == vehicle.id
                    and fl.period_date == period_d
                    and abs((fl.actual_liters or 0.0) - actual_f) < 0.01
                    and (fl.distance_traveled or 0) == dist_i
                ):
                    existing_fl = fl
                    break

            parsed = {
                "vehicle_id": vehicle.id,
                "plate_display": vehicle.plate_display,
                "driver_id": driver.id if driver else None,
                "period_date": period_d,
                "consumption_rate": rate_f,
                "distance_traveled": dist_i,
                "calculated_liters": calc_f,
                "actual_liters": actual_f,
                "deviation_liters": dev_f,
                "fuel_card_number": card or vehicle.fuel_card_number,
                "notes": notes_val,
            }

            if existing_fl:
                action = "skip" if mode == "create_only" else "update"
                if action == "skip":
                    warnings.append("Запись ГСМ уже есть")
            else:
                action = "create"

            evaluated.append({
                "row_num": row_num,
                "action": action,
                "key": f"{vehicle.plate_display} · {period_d.strftime('%d.%m.%Y')}",
                "summary": f"Пробег {dist_i} км · Факт {actual_f} л (норма {calc_f} л)",
                "errors": errors,
                "warnings": warnings,
                "parsed": parsed,
                "existing_id": existing_fl.id if existing_fl else None,
            })

    return evaluated


# ---------------------------------------------------------------------------
# Public inspect & commit functions
# ---------------------------------------------------------------------------

def _serialize_parsed_for_preview(parsed: Dict[str, Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for k, v in parsed.items():
        if isinstance(v, (date, datetime)):
            out[k] = v.isoformat()
        else:
            out[k] = v
    return out


def inspect_excel_import(
    db: Session,
    entity: str,
    file_bytes: bytes,
    sheet_name: Optional[str] = None,
    header_row: Optional[int] = None,
    mapping_override: Optional[Dict[str, Optional[int]]] = None,
    mode: str = "upsert",
    default_period_month: Optional[str] = None,
    create_missing_drivers: bool = True,
) -> Dict[str, Any]:
    if entity not in ENTITY_CONFIGS:
        raise ValueError(f"Неизвестный раздел импорта: {entity}")
    if len(file_bytes) > MAX_IMPORT_BYTES:
        raise ValueError("Размер файла превышает 20 МБ")

    table_info = _read_sheet_table(file_bytes, entity, sheet_name, header_row)
    auto_mapping = auto_map_columns(table_info["headers"], entity)
    if mapping_override:
        for k, v in mapping_override.items():
            if k in auto_mapping:
                auto_mapping[k] = v

    cache = ReferenceCache(db)
    evaluated = _evaluate_rows(
        entity=entity,
        rows=table_info["data_rows"],
        mapping=auto_mapping,
        cache=cache,
        selected_sheet=table_info["selected_sheet"],
        mode=mode,
        default_period_month=default_period_month,
        create_missing_drivers=create_missing_drivers,
    )

    valid_create = sum(1 for r in evaluated if r["action"] == "create")
    valid_update = sum(1 for r in evaluated if r["action"] == "update")
    skipped_empty = sum(1 for r in evaluated if r["action"] == "skip")
    error_rows = sum(1 for r in evaluated if r["action"] == "error")
    warning_rows = sum(1 for r in evaluated if r["warnings"])

    # Show error rows first if any, plus top rows up to MAX_PREVIEW_ROWS
    err_items = [r for r in evaluated if r["action"] == "error"]
    non_err_items = [r for r in evaluated if r["action"] != "error"]
    preview_raw = (err_items + non_err_items)[:MAX_PREVIEW_ROWS]
    preview_raw.sort(key=lambda x: x["row_num"])

    preview_rows = [
        {
            "row_num": r["row_num"],
            "action": r["action"],
            "key": r["key"],
            "summary": r["summary"],
            "errors": r["errors"],
            "warnings": r["warnings"],
            "parsed": _serialize_parsed_for_preview(r["parsed"]),
        }
        for r in preview_raw
    ]

    return {
        "entity": entity,
        "label": ENTITY_CONFIGS[entity]["label"],
        "sheets": table_info["sheets"],
        "selected_sheet": table_info["selected_sheet"],
        "header_row": table_info["header_row"],
        "headers": table_info["headers"],
        "mapping": auto_mapping,
        "detected_period_month": detect_period_from_sheet_name(table_info["selected_sheet"]),
        "summary": {
            "total_rows": len(evaluated),
            "valid_create": valid_create,
            "valid_update": valid_update,
            "skipped_empty": skipped_empty,
            "error_rows": error_rows,
            "warning_rows": warning_rows,
        },
        "preview_rows": preview_rows,
    }


def _get_or_create_driver(
    db: Session,
    cache: ReferenceCache,
    name: str,
    phone: Optional[str],
    department_id: Optional[int],
    counter: Dict[str, int],
) -> Driver:
    existing = cache.resolve_driver(name, phone)
    if existing:
        if phone and not existing.phone:
            existing.phone = phone
        if department_id and not existing.department_id:
            existing.department_id = department_id
        return existing

    drv = Driver(
        full_name=name,
        phone=phone,
        position="Водитель",
        department_id=department_id,
        status="ACTIVE",
    )
    db.add(drv)
    db.flush()
    cache.register_new_driver(drv)
    counter["drivers"] += 1
    return drv


def commit_excel_import(
    db: Session,
    current_user: Optional[User],
    entity: str,
    file_bytes: bytes,
    sheet_name: Optional[str] = None,
    header_row: Optional[int] = None,
    mapping_override: Optional[Dict[str, Optional[int]]] = None,
    mode: str = "upsert",
    default_period_month: Optional[str] = None,
    create_missing_drivers: bool = True,
    source_filename: Optional[str] = None,
) -> Dict[str, Any]:
    if entity not in ENTITY_CONFIGS:
        raise ValueError(f"Неизвестный раздел импорта: {entity}")
    if len(file_bytes) > MAX_IMPORT_BYTES:
        raise ValueError("Размер файла превышает 20 МБ")

    table_info = _read_sheet_table(file_bytes, entity, sheet_name, header_row)
    auto_mapping = auto_map_columns(table_info["headers"], entity)
    if mapping_override:
        for k, v in mapping_override.items():
            if k in auto_mapping:
                auto_mapping[k] = v

    cache = ReferenceCache(db)
    evaluated = _evaluate_rows(
        entity=entity,
        rows=table_info["data_rows"],
        mapping=auto_mapping,
        cache=cache,
        selected_sheet=table_info["selected_sheet"],
        mode=mode,
        default_period_month=default_period_month,
        create_missing_drivers=create_missing_drivers,
    )

    created = 0
    updated = 0
    skipped = 0
    error_details: List[Dict[str, Any]] = []
    created_drivers_counter = {"drivers": 0}

    for item in evaluated:
        act = item["action"]
        if act == "skip":
            skipped += 1
            continue
        if act == "error":
            error_details.append({"row_num": item["row_num"], "key": item["key"], "errors": item["errors"]})
            continue

        p = item["parsed"]

        if entity == "vehicles":
            if act == "create" and p["plate_number"] in cache.vehicles_by_key:
                act = "skip" if mode == "create_only" else "update"
                item["existing_id"] = cache.vehicles_by_key[p["plate_number"]].id
            if act == "update" and item.get("existing_id"):
                v = cache.vehicles_by_key.get(p["plate_number"])
                if v:
                    update_fields = (
                        "brand_model", "fuel_type", "vin", "tech_passport_number",
                        "tech_passport_date", "color", "fuel_card_number", "lease_contract",
                        "insurance_expiry", "inspection_expiry", "has_gps", "has_branding",
                        "status", "location_notes", "notes",
                    )
                    for fk in update_fields:
                        val = p.get(fk)
                        if val is not None:
                            setattr(v, fk, val)
                    if p.get("current_mileage") is not None and p["current_mileage"] > (v.current_mileage or 0):
                        v.current_mileage = p["current_mileage"]
                    if p.get("company_id") is not None:
                        v.company_id = p["company_id"]
                    if p.get("department_id") is not None:
                        v.department_id = p["department_id"]
                    updated += 1
            elif act == "create":
                if not p.get("brand_model"):
                    skipped += 1
                    continue
                v = Vehicle(
                    plate_number=p["plate_number"],
                    plate_display=p["plate_display"],
                    brand_model=p["brand_model"],
                    fuel_type=p.get("fuel_type") or "АИ-92",
                    company_id=p.get("company_id"),
                    department_id=p.get("department_id"),
                    vin=p.get("vin"),
                    tech_passport_number=p.get("tech_passport_number"),
                    tech_passport_date=p.get("tech_passport_date"),
                    color=p.get("color"),
                    fuel_card_number=p.get("fuel_card_number"),
                    lease_contract=p.get("lease_contract"),
                    insurance_expiry=p.get("insurance_expiry"),
                    inspection_expiry=p.get("inspection_expiry"),
                    has_gps=bool(p.get("has_gps")) if p.get("has_gps") is not None else False,
                    has_branding=bool(p.get("has_branding")) if p.get("has_branding") is not None else False,
                    status=p.get("status") or "ACTIVE",
                    current_mileage=p.get("current_mileage") or 0,
                    location_notes=p.get("location_notes"),
                    notes=p.get("notes"),
                )
                db.add(v)
                db.flush()
                cache.vehicles_by_key[p["plate_number"]] = v
                created += 1

        elif entity == "drivers":
            if act == "update" and item.get("existing_id"):
                drv = next((d for d in cache.all_drivers if d.id == item["existing_id"]), None)
                if drv:
                    for fk in ("phone", "position", "department_id", "status", "driving_contract_number", "notes"):
                        val = p.get(fk)
                        if val is not None:
                            setattr(drv, fk, val)
                    updated += 1
            elif act == "create":
                drv = Driver(
                    full_name=p["full_name"],
                    phone=p.get("phone"),
                    position=p.get("position") or "Водитель",
                    department_id=p.get("department_id"),
                    status=p.get("status") or "ACTIVE",
                    driving_contract_number=p.get("driving_contract_number"),
                    notes=p.get("notes"),
                )
                db.add(drv)
                db.flush()
                cache.register_new_driver(drv)
                created += 1

        elif entity == "assignments":
            drv_id = p.get("driver_id")
            if not drv_id:
                drv = _get_or_create_driver(
                    db, cache, p["driver_name"], p.get("phone"), p.get("department_id"), created_drivers_counter
                )
                drv_id = drv.id

            if act == "update" and item.get("existing_id"):
                a = next((x for x in cache.assignments if x.id == item["existing_id"]), None)
                if a:
                    if p.get("end_date") is not None:
                        a.end_date = p["end_date"]
                    if p.get("reason") is not None:
                        a.reason = p["reason"]
                    if p.get("notes") is not None:
                        a.notes = p["notes"]
                    updated += 1
            elif act == "create":
                if p["assignment_type"] == "PRIMARY":
                    for prev in cache.assignments:
                        if prev.vehicle_id == p["vehicle_id"] and prev.is_active:
                            prev.is_active = False
                            if not prev.end_date:
                                prev.end_date = p["start_date"]
                a = DriverAssignment(
                    vehicle_id=p["vehicle_id"],
                    driver_id=drv_id,
                    start_date=p["start_date"],
                    end_date=p.get("end_date"),
                    assignment_type=p["assignment_type"],
                    reason=p.get("reason"),
                    is_active=True,
                    notes=p.get("notes"),
                )
                db.add(a)
                db.flush()
                cache.assignments.append(a)
                created += 1

        elif entity == "waybills":
            drv_id = p.get("driver_id")
            if not drv_id:
                drv = _get_or_create_driver(
                    db, cache, p["driver_name"], p.get("phone"), p.get("department_id"), created_drivers_counter
                )
                drv_id = drv.id

            vehicle = cache.vehicles_by_key.get(normalize_plate_key(p["plate_display"]))
            start_odo = p.get("start_odometer") or 0
            end_odo = p.get("end_odometer") or 0
            total_dist = (end_odo - start_odo) if end_odo > start_odo else 0

            if act == "update" and item.get("existing_id"):
                wb_obj = next((x for x in cache.waybills if x.id == item["existing_id"]), None)
                if wb_obj:
                    wb_obj.driver_id = drv_id
                    if p.get("issue_date"):
                        wb_obj.issue_date = p["issue_date"]
                    if p.get("valid_until"):
                        wb_obj.valid_until = p["valid_until"]
                    if end_odo > 0:
                        wb_obj.end_odometer = end_odo
                        wb_obj.total_distance = max(end_odo - wb_obj.start_odometer, 0)
                    if p.get("status"):
                        wb_obj.status = p["status"]
                    if p.get("notes"):
                        wb_obj.notes = p["notes"]
                    updated += 1
            elif act == "create":
                wb_obj = Waybill(
                    waybill_number=p["waybill_number"],
                    vehicle_id=p["vehicle_id"],
                    driver_id=drv_id,
                    period_month=p["period_month"],
                    issue_date=p["issue_date"],
                    valid_until=p.get("valid_until"),
                    start_odometer=start_odo,
                    end_odometer=end_odo,
                    total_distance=total_dist,
                    status=p.get("status") or "ISSUED",
                    notes=p.get("notes"),
                )
                db.add(wb_obj)
                db.flush()
                cache.waybills.append(wb_obj)
                created += 1

            if vehicle and end_odo > (vehicle.current_mileage or 0):
                vehicle.current_mileage = end_odo

        elif entity == "fines":
            digits_chk = re.sub(r"\D", "", p["notice_number"])
            dup_fn = (
                cache.fines_by_notice_digits.get(digits_chk)
                if len(digits_chk) >= 8
                else cache.fines_by_notice_raw.get(p["notice_number"].strip().lower())
            )
            if act == "create" and dup_fn:
                act = "skip" if mode == "create_only" else "update"
                item["existing_id"] = dup_fn.id
            if act == "skip":
                skipped += 1
                continue
            if act == "update" and item.get("existing_id"):
                fn = next(
                    (f for f in list(cache.fines_by_notice_raw.values()) if f.id == item["existing_id"]),
                    None,
                )
                if fn:
                    for fk in ("driver_id", "violation_date", "accounting_date", "driver_notified_date", "payment_date", "notes"):
                        val = p.get(fk)
                        if val is not None:
                            setattr(fn, fk, val)
                    if p.get("amount"):
                        fn.amount = p["amount"]
                    if p.get("status"):
                        fn.status = p["status"]
                        if fn.status == "PAID":
                            fn.in_official_memo = False
                    updated += 1
            elif act == "create":
                fn = Fine(
                    vehicle_id=p["vehicle_id"],
                    driver_id=p.get("driver_id"),
                    notice_number=p["notice_number"],
                    violation_date=p.get("violation_date"),
                    accounting_date=p.get("accounting_date"),
                    driver_notified_date=p.get("driver_notified_date"),
                    payment_date=p.get("payment_date"),
                    amount=p.get("amount") or 0.0,
                    status=p.get("status") or "NEW",
                    in_official_memo=False,
                    notes=p.get("notes"),
                )
                db.add(fn)
                db.flush()
                cache.fines_by_notice_raw[fn.notice_number.strip().lower()] = fn
                digits = re.sub(r"\D", "", fn.notice_number)
                if len(digits) >= 8:
                    cache.fines_by_notice_digits[digits] = fn
                created += 1

        elif entity == "maintenance":
            vehicle = cache.vehicles_by_key.get(normalize_plate_key(p["plate_display"]))
            if act == "update" and item.get("existing_id"):
                m = next((x for x in cache.maintenance_records if x.id == item["existing_id"]), None)
                if m:
                    for fk in ("appointment_date", "completion_date", "contractor", "document_number", "description", "notes"):
                        val = p.get(fk)
                        if val is not None:
                            setattr(m, fk, val)
                    if p.get("mileage_at_service"):
                        m.mileage_at_service = p["mileage_at_service"]
                    if p.get("cost"):
                        m.cost = p["cost"]
                    if p.get("status"):
                        m.status = p["status"]
                    updated += 1
                    if vehicle and m.status == "IN_PROGRESS" and vehicle.status == "ACTIVE":
                        vehicle.status = "REPAIR"
            elif act == "create":
                m = MaintenanceRecord(
                    vehicle_id=p["vehicle_id"],
                    request_date=p["request_date"],
                    appointment_date=p.get("appointment_date"),
                    completion_date=p.get("completion_date"),
                    mileage_at_service=p.get("mileage_at_service") or 0,
                    service_type=p["service_type"],
                    contractor=p.get("contractor"),
                    cost=p.get("cost") or 0.0,
                    document_number=p.get("document_number"),
                    status=p.get("status") or "REQUESTED",
                    description=p.get("description"),
                    notes=p.get("notes"),
                )
                db.add(m)
                db.flush()
                cache.maintenance_records.append(m)
                created += 1
                if vehicle and m.status == "IN_PROGRESS" and vehicle.status == "ACTIVE":
                    vehicle.status = "REPAIR"

            if vehicle and p.get("mileage_at_service", 0) > (vehicle.current_mileage or 0):
                vehicle.current_mileage = p["mileage_at_service"]

        elif entity == "fuel":
            if act == "update" and item.get("existing_id"):
                fl = next((x for x in cache.fuel_logs if x.id == item["existing_id"]), None)
                if fl:
                    for fk in ("driver_id", "consumption_rate", "distance_traveled", "calculated_liters", "actual_liters", "deviation_liters", "fuel_card_number", "notes"):
                        val = p.get(fk)
                        if val is not None:
                            setattr(fl, fk, val)
                    updated += 1
            elif act == "create":
                fl = FuelLog(
                    vehicle_id=p["vehicle_id"],
                    driver_id=p.get("driver_id"),
                    period_date=p["period_date"],
                    consumption_rate=p["consumption_rate"],
                    distance_traveled=p["distance_traveled"],
                    calculated_liters=p["calculated_liters"],
                    actual_liters=p["actual_liters"],
                    deviation_liters=p["deviation_liters"],
                    fuel_card_number=p.get("fuel_card_number"),
                    notes=p.get("notes"),
                )
                db.add(fl)
                db.flush()
                cache.fuel_logs.append(fl)
                created += 1

    db.commit()

    if current_user:
        record_audit(
            db,
            current_user,
            f"IMPORT_{entity.upper()}",
            None,
            "IMPORT",
            {
                "filename": source_filename,
                "sheet": table_info["selected_sheet"],
                "created": created,
                "updated": updated,
                "skipped": skipped,
                "errors_count": len(error_details),
                "created_drivers": created_drivers_counter["drivers"],
            },
        )

    return {
        "entity": entity,
        "sheet": table_info["selected_sheet"],
        "created": created,
        "updated": updated,
        "skipped": skipped,
        "errors_count": len(error_details),
        "created_drivers_count": created_drivers_counter["drivers"],
        "error_details": error_details[:50],
    }
