import io
from datetime import date
from typing import Optional
from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import or_
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

from app.core.database import get_db
from app.models.models import Vehicle, Driver, Fine, Waybill, DriverAssignment, MaintenanceRecord, User
from app.schemas.schemas import DashboardStats
from app.services.initial_data import normalize_plate
from app.api.deps import get_current_user

router = APIRouter(prefix="/reports", tags=["Отчеты и Аналитика"])


def _sanitize_excel_cell(val):
    """Neutralizes spreadsheet formula injection in exported text values."""
    if isinstance(val, str) and val and val[0] in ("=", "+", "-", "@"):
        return "'" + val
    return val


@router.get("/dashboard", response_model=DashboardStats)
def get_dashboard_stats(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    today = date.today()

    vehicle_rows = db.query(
        Vehicle.status,
        Vehicle.insurance_expiry,
        Vehicle.inspection_expiry
    ).all()

    total_vehicles = len(vehicle_rows)
    active_vehicles = 0
    repair_vehicles = 0
    reserve_vehicles = 0
    ins_expired = 0
    ins_warning = 0
    insp_expired = 0
    insp_warning = 0

    for status_val, ins_exp, insp_exp in vehicle_rows:
        if status_val == "ACTIVE":
            active_vehicles += 1
        elif status_val == "REPAIR":
            repair_vehicles += 1
        elif status_val == "RESERVE":
            reserve_vehicles += 1

        if ins_exp:
            days = (ins_exp - today).days
            if days < 0:
                ins_expired += 1
            elif days <= 30:
                ins_warning += 1

        if insp_exp:
            days = (insp_exp - today).days
            if days < 0:
                insp_expired += 1
            elif days <= 30:
                insp_warning += 1

    total_fines = db.query(Fine).filter(Fine.is_not_our_car == False).count()
    unpaid_fines = db.query(Fine).filter(
        Fine.is_not_our_car == False,
        Fine.status.in_(["NEW", "NOTIFIED", "REFUSED", "DISPUTED"]),
    ).count()

    active_drivers = db.query(Driver).filter(Driver.status == "ACTIVE").count()
    active_waybills = db.query(Waybill).filter(Waybill.status == "ISSUED", Waybill.is_lost == False).count()

    return {
        "total_vehicles": total_vehicles,
        "active_vehicles": active_vehicles,
        "repair_vehicles": repair_vehicles,
        "reserve_vehicles": reserve_vehicles,
        "insurance_expired": ins_expired,
        "insurance_warning": ins_warning,
        "inspection_expired": insp_expired,
        "inspection_warning": insp_warning,
        "total_fines": total_fines,
        "unpaid_fines": unpaid_fines,
        "active_drivers": active_drivers,
        "active_waybills": active_waybills
    }


@router.get("/export/vehicles")
def export_vehicles_excel(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    today = date.today()
    vehicles = (
        db.query(Vehicle)
        .options(joinedload(Vehicle.company), joinedload(Vehicle.department))
        .order_by(Vehicle.plate_number)
        .all()
    )
    active_assigns = (
        db.query(DriverAssignment)
        .options(joinedload(DriverAssignment.driver))
        .filter(DriverAssignment.is_active == True)
        .order_by(DriverAssignment.id.desc())
        .all()
    )
    driver_by_vehicle: dict[int, str] = {}
    for a in active_assigns:
        if a.vehicle_id not in driver_by_vehicle and a.driver:
            driver_by_vehicle[a.vehicle_id] = a.driver.full_name

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Реестр автопарка"

    # Header styling
    header_fill = PatternFill(start_color="1F4E79", end_color="1F4E79", fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    fill_expired = PatternFill(start_color="FFC7CE", end_color="FFC7CE", fill_type="solid")
    fill_warning = PatternFill(start_color="FFEB9C", end_color="FFEB9C", fill_type="solid")
    fill_ok = PatternFill(start_color="C6EFCE", end_color="C6EFCE", fill_type="solid")
    thin_border = Border(
        left=Side(style='thin', color='D3D3D3'),
        right=Side(style='thin', color='D3D3D3'),
        top=Side(style='thin', color='D3D3D3'),
        bottom=Side(style='thin', color='D3D3D3')
    )

    headers = [
        "№", "Гос. номер", "Марка/Модель", "Компания", "Подразделение", "Текущий водитель", "ГСМ",
        "Страховка до", "Техосмотр до", "Статус", "Пробег (км)", "Карта ГСМ", "VIN",
        "Скан техпаспорта", "Скан страховки", "Скан техосмотра", "Примечания"
    ]
    ws.append(headers)

    for col_num in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_num)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")

    row_num = 2
    for idx, v in enumerate(vehicles, 1):
        ws.append([
            idx,
            _sanitize_excel_cell(v.plate_display),
            _sanitize_excel_cell(v.brand_model),
            _sanitize_excel_cell(v.company.name if v.company else ""),
            _sanitize_excel_cell(v.department.name if v.department else ""),
            _sanitize_excel_cell(driver_by_vehicle.get(v.id, "")),
            _sanitize_excel_cell(v.fuel_type),
            v.insurance_expiry.strftime("%d.%m.%Y") if v.insurance_expiry else "",
            v.inspection_expiry.strftime("%d.%m.%Y") if v.inspection_expiry else "",
            _sanitize_excel_cell(v.status),
            v.current_mileage,
            _sanitize_excel_cell(v.fuel_card_number or ""),
            _sanitize_excel_cell(v.vin or ""),
            _sanitize_excel_cell(v.tech_passport_url or ""),
            _sanitize_excel_cell(v.insurance_url or ""),
            _sanitize_excel_cell(v.inspection_url or ""),
            _sanitize_excel_cell(v.notes or "")
        ])

        # Traffic-light fill on insurance (col 8) and inspection (col 9)
        if v.insurance_expiry:
            d_ins = (v.insurance_expiry - today).days
            ws.cell(row=row_num, column=8).fill = fill_expired if d_ins < 0 else (fill_warning if d_ins <= 30 else fill_ok)
        if v.inspection_expiry:
            d_insp = (v.inspection_expiry - today).days
            ws.cell(row=row_num, column=9).fill = fill_expired if d_insp < 0 else (fill_warning if d_insp <= 30 else fill_ok)

        # Border
        for col_idx in range(1, len(headers) + 1):
            ws.cell(row=row_num, column=col_idx).border = thin_border

        row_num += 1

    # Auto-adjust column widths
    for col in ws.columns:
        max_len = max(len(str(cell.value or '')) for cell in col)
        col_letter = col[0].column_letter
        ws.column_dimensions[col_letter].width = min(max(max_len + 3, 12), 50)

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)

    filename = f"Vehicles_Registry_{today.strftime('%Y%m%d')}.xlsx"
    return Response(
        content=output.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )


@router.get("/export/memo")
@router.get("/export/memo-security")
def export_memo_excel(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Exports the official debt/fine memo to Security Service."""
    fines = (
        db.query(Fine)
        .options(
            joinedload(Fine.vehicle).joinedload(Vehicle.company),
            joinedload(Fine.vehicle).joinedload(Vehicle.department),
            joinedload(Fine.driver),
        )
        .filter(Fine.in_official_memo == True, Fine.status != "PAID", Fine.is_not_our_car == False)
        .order_by(Fine.violation_date.desc(), Fine.id.desc())
        .all()
    )

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Служебная записка"

    # Title
    ws["A1"] = "СЛУЖЕБНАЯ ЗАПИСКА"
    ws["A1"].font = Font(name="Calibri", size=14, bold=True)
    ws["A2"] = "В службу безопасности и руководству компании"
    ws["A3"] = f"Дата формирования: {date.today().strftime('%d.%m.%Y')}"
    ws["A5"] = "В ходе проверки установлено наличие задолженности по административным штрафам по транспортным средствам, указанным в приложении."

    headers = ["№", "Компания авто", "Гос. номер", "№ Уведомления/Штрафа", "ФИО водителя", "Подразделение", "Сумма (тг)", "Статус / Примечание"]
    ws.append([])
    ws.append(headers)

    header_row = 7
    header_fill = PatternFill(start_color="C00000", end_color="C00000", fill_type="solid")
    thin_border = Border(
        left=Side(style='thin', color='D3D3D3'),
        right=Side(style='thin', color='D3D3D3'),
        top=Side(style='thin', color='D3D3D3'),
        bottom=Side(style='thin', color='D3D3D3')
    )
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=header_row, column=col_idx)
        cell.fill = header_fill
        cell.font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
        cell.alignment = Alignment(horizontal="center", vertical="center")

    curr_row = 8
    for idx, f in enumerate(fines, 1):
        ws.append([
            idx,
            _sanitize_excel_cell(f.vehicle.company.name if f.vehicle and f.vehicle.company else ""),
            _sanitize_excel_cell(f.vehicle.plate_display if f.vehicle else ""),
            _sanitize_excel_cell(f.notice_number),
            _sanitize_excel_cell(f.driver.full_name if f.driver else "Не определен"),
            _sanitize_excel_cell(f.vehicle.department.name if f.vehicle and f.vehicle.department else ""),
            f.amount,
            _sanitize_excel_cell(f.notes or "Отказ от оплаты в добровольном порядке")
        ])
        for col_idx in range(1, len(headers) + 1):
            ws.cell(row=curr_row, column=col_idx).border = thin_border
        curr_row += 1

    ws.cell(row=curr_row + 2, column=1, value="Указанные сотрудники были проинформированы о необходимости погашения имеющейся задолженности.")
    ws.cell(row=curr_row + 3, column=1, value="Прошу рассмотреть данный вопрос и принять соответствующие меры в рамках действующих процедур.")

    last_table_row = max(curr_row - 1, header_row)
    for col_idx in range(1, len(headers) + 1):
        col_letter = openpyxl.utils.get_column_letter(col_idx)
        if col_idx == 1:
            ws.column_dimensions[col_letter].width = 6
            continue
        max_len = max(
            len(str(ws.cell(row=r, column=col_idx).value or ""))
            for r in range(header_row, last_table_row + 1)
        )
        ws.column_dimensions[col_letter].width = min(max(max_len + 3, 14), 50)

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)

    filename = f"Sluzhebnaya_Zapiska_{date.today().strftime('%Y%m%d')}.xlsx"
    return Response(
        content=output.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )


@router.get("/export/fines")
def export_fines_excel(
    query: Optional[str] = None,
    status: Optional[str] = None,
    in_official_memo: Optional[bool] = None,
    is_not_our_car: Optional[bool] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Exports all (or filtered) fines registry to Excel."""
    q = (
        db.query(Fine)
        .options(
            joinedload(Fine.vehicle).joinedload(Vehicle.company),
            joinedload(Fine.vehicle).joinedload(Vehicle.department),
            joinedload(Fine.driver),
        )
        .outerjoin(Vehicle)
    )
    if query:
        norm_q = normalize_plate(query)
        clauses = [
            Fine.notice_number.ilike(f"%{query}%"),
            Driver.full_name.ilike(f"%{query}%"),
            Fine.notes.ilike(f"%{query}%"),
        ]
        if norm_q:
            clauses.append(Vehicle.plate_number.ilike(f"%{norm_q}%"))
        q = q.outerjoin(Driver).filter(or_(*clauses))
    if status:
        q = q.filter(Fine.status == status)
    if in_official_memo is not None:
        q = q.filter(Fine.in_official_memo == in_official_memo)
    if is_not_our_car is not None:
        q = q.filter(Fine.is_not_our_car == is_not_our_car)

    fines = q.order_by(Fine.accounting_date.desc(), Fine.id.desc()).all()

    status_labels = {
        "NEW": "Новый",
        "NOTIFIED": "Оповещен",
        "PAID": "Оплачен",
        "REFUSED": "Отказ оплаты",
        "DISPUTED": "Оспаривается",
    }

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Штрафы ПДД"

    header_fill = PatternFill(start_color="1F4E79", end_color="1F4E79", fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    fill_paid = PatternFill(start_color="C6EFCE", end_color="C6EFCE", fill_type="solid")
    fill_refused = PatternFill(start_color="FFC7CE", end_color="FFC7CE", fill_type="solid")
    fill_warn = PatternFill(start_color="FFEB9C", end_color="FFEB9C", fill_type="solid")
    thin_border = Border(
        left=Side(style='thin', color='D3D3D3'),
        right=Side(style='thin', color='D3D3D3'),
        top=Side(style='thin', color='D3D3D3'),
        bottom=Side(style='thin', color='D3D3D3'),
    )

    headers = [
        "№", "Гос. номер", "Компания", "Подразделение", "№ Постановления / Протокола",
        "Дата нарушения", "ФИО водителя", "Телефон водителя", "Сумма (тг)",
        "Дата от бухгалтерии", "Дата оповещения", "Дата оплаты",
        "Статус", "В служебке СБ", "Не наше авто", "Примечания"
    ]
    ws.append(headers)
    for col_num in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_num)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")

    row_num = 2
    for idx, f in enumerate(fines, 1):
        ws.append([
            idx,
            _sanitize_excel_cell(f.vehicle.plate_display if f.vehicle else ""),
            _sanitize_excel_cell(f.vehicle.company.name if f.vehicle and f.vehicle.company else ""),
            _sanitize_excel_cell(f.vehicle.department.name if f.vehicle and f.vehicle.department else ""),
            _sanitize_excel_cell(f.notice_number),
            f.violation_date.strftime("%d.%m.%Y") if f.violation_date else "",
            _sanitize_excel_cell(f.driver.full_name if f.driver else "Не определен"),
            _sanitize_excel_cell(f.driver.phone if f.driver and f.driver.phone else ""),
            f.amount,
            f.accounting_date.strftime("%d.%m.%Y") if f.accounting_date else "",
            f.driver_notified_date.strftime("%d.%m.%Y") if f.driver_notified_date else "",
            f.payment_date.strftime("%d.%m.%Y") if f.payment_date else "",
            _sanitize_excel_cell(status_labels.get(f.status, f.status)),
            "Да" if f.in_official_memo else "Нет",
            "Да" if f.is_not_our_car else "Нет",
            _sanitize_excel_cell(f.notes or ""),
        ])

        st_cell = ws.cell(row=row_num, column=13)
        if f.status == "PAID":
            st_cell.fill = fill_paid
        elif f.status == "REFUSED":
            st_cell.fill = fill_refused
        elif f.status in ("NEW", "NOTIFIED"):
            st_cell.fill = fill_warn

        for col_idx in range(1, len(headers) + 1):
            ws.cell(row=row_num, column=col_idx).border = thin_border
        row_num += 1

    for col in ws.columns:
        max_len = max(len(str(cell.value or "")) for cell in col)
        col_letter = col[0].column_letter
        ws.column_dimensions[col_letter].width = min(max(max_len + 3, 12), 50)

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)

    filename = f"Fines_Registry_{date.today().strftime('%Y%m%d')}.xlsx"
    return Response(
        content=output.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@router.get("/export/maintenance")
def export_maintenance_excel(
    query: Optional[str] = None,
    service_type: Optional[str] = None,
    status: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Exports maintenance, repair, and towing records to Excel."""
    q = (
        db.query(MaintenanceRecord)
        .options(joinedload(MaintenanceRecord.vehicle), joinedload(MaintenanceRecord.driver))
        .join(Vehicle)
    )
    if query:
        norm_q = normalize_plate(query)
        clauses = [
            MaintenanceRecord.description.ilike(f"%{query}%"),
            MaintenanceRecord.contractor.ilike(f"%{query}%"),
            MaintenanceRecord.document_number.ilike(f"%{query}%"),
        ]
        if norm_q:
            clauses.append(Vehicle.plate_number.ilike(f"%{norm_q}%"))
        q = q.filter(or_(*clauses))
    if service_type:
        q = q.filter(MaintenanceRecord.service_type == service_type)
    if status:
        q = q.filter(MaintenanceRecord.status == status)

    records = q.order_by(MaintenanceRecord.request_date.desc(), MaintenanceRecord.id.desc()).all()

    type_labels = {
        "SCHEDULED_TO": "Плановое ТО",
        "BODY_DAMAGE": "Кузовной дефект",
        "TOW_TRUCK": "Эвакуатор",
        "WINDSHIELD": "Лобовое стекло",
        "WHEEL_ALIGNMENT": "Геометрия колес",
        "REPAIR": "Слесарный ремонт",
        "OTHER": "Прочее",
    }
    status_labels = {
        "REQUESTED": "Заявка",
        "SCHEDULED": "Записан",
        "IN_PROGRESS": "В ремонте",
        "COMPLETED": "Завершено",
        "CANCELLED": "Отменено",
    }

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "ТО и Ремонты"

    header_fill = PatternFill(start_color="1F4E79", end_color="1F4E79", fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    thin_border = Border(
        left=Side(style='thin', color='D3D3D3'),
        right=Side(style='thin', color='D3D3D3'),
        top=Side(style='thin', color='D3D3D3'),
        bottom=Side(style='thin', color='D3D3D3'),
    )

    headers = [
        "№", "Гос. номер", "Марка / Модель", "Вид работ", "Описание / Причина",
        "Дата заявки", "Дата записи", "Дата завершения", "Пробег (км)",
        "Подрядчик / СТО", "№ документа (ЕРП/Акт)", "Стоимость (тг)", "Статус", "Примечания"
    ]
    ws.append(headers)
    for col_num in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_num)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")

    row_num = 2
    for idx, m in enumerate(records, 1):
        ws.append([
            idx,
            _sanitize_excel_cell(m.vehicle.plate_display if m.vehicle else ""),
            _sanitize_excel_cell(m.vehicle.brand_model if m.vehicle else ""),
            _sanitize_excel_cell(type_labels.get(m.service_type, m.service_type)),
            _sanitize_excel_cell(m.description or ""),
            m.request_date.strftime("%d.%m.%Y") if m.request_date else "",
            m.appointment_date.strftime("%d.%m.%Y") if m.appointment_date else "",
            m.completion_date.strftime("%d.%m.%Y") if m.completion_date else "",
            m.mileage_at_service,
            _sanitize_excel_cell(m.contractor or ""),
            _sanitize_excel_cell(m.document_number or ""),
            m.cost,
            _sanitize_excel_cell(status_labels.get(m.status, m.status)),
            _sanitize_excel_cell(m.notes or ""),
        ])
        for col_idx in range(1, len(headers) + 1):
            ws.cell(row=row_num, column=col_idx).border = thin_border
        row_num += 1

    for col in ws.columns:
        max_len = max(len(str(cell.value or "")) for cell in col)
        col_letter = col[0].column_letter
        ws.column_dimensions[col_letter].width = min(max(max_len + 3, 12), 50)

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)

    filename = f"Maintenance_Registry_{date.today().strftime('%Y%m%d')}.xlsx"
    return Response(
        content=output.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )
