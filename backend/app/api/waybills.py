import json
from datetime import date
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import or_, func

from app.core.database import get_db
from app.models.models import Waybill, Vehicle, Driver, DriverAssignment, MaintenanceRecord, User
from app.schemas.schemas import WaybillOut, WaybillCreate, WaybillUpdate
from app.services.initial_data import normalize_plate
from app.api.deps import get_current_user, require_roles, record_audit

router = APIRouter(prefix="/waybills", tags=["Путевые листы"])


def _recalculate_vehicle_mileage(db: Session, vehicle: Vehicle) -> None:
    """Recalculates vehicle.current_mileage across waybills and maintenance records (SQLite & PostgreSQL compatible)."""
    wb_start_max = db.query(func.max(Waybill.start_odometer)).filter(Waybill.vehicle_id == vehicle.id).scalar() or 0
    wb_end_max = db.query(func.max(Waybill.end_odometer)).filter(Waybill.vehicle_id == vehicle.id).scalar() or 0
    maint_max = db.query(func.max(MaintenanceRecord.mileage_at_service)).filter(MaintenanceRecord.vehicle_id == vehicle.id).scalar() or 0
    vehicle.current_mileage = max(int(wb_start_max), int(wb_end_max), int(maint_max), 0)


def _validate_weekly_returns_json(raw: Optional[str]) -> Optional[str]:
    if raw is None:
        return None
    try:
        parsed = json.loads(raw)
        if not isinstance(parsed, dict):
            raise ValueError("weekly_returns must be an object")
    except Exception:
        raise HTTPException(status_code=400, detail="Некорректный формат JSON для еженедельного возврата")
    return raw

def enrich_waybill(w: Waybill) -> dict:
    return {
        "id": w.id,
        "waybill_number": w.waybill_number,
        "vehicle_id": w.vehicle_id,
        "plate_number": w.vehicle.plate_display if w.vehicle else "Не указан",
        "driver_id": w.driver_id,
        "driver_name": w.driver.full_name if w.driver else "Не указан",
        "driver_phone": w.driver.phone if w.driver else None,
        "period_month": w.period_month,
        "issue_date": w.issue_date,
        "valid_until": w.valid_until,
        "start_odometer": w.start_odometer,
        "end_odometer": w.end_odometer,
        "total_distance": w.total_distance,
        "is_lost": w.is_lost,
        "weekly_returns": w.weekly_returns,
        "status": w.status,
        "notes": w.notes,
        "created_at": w.created_at
    }

@router.get("", response_model=List[WaybillOut])
def get_waybills(
    query: Optional[str] = None,
    vehicle_id: Optional[int] = None,
    driver_id: Optional[int] = None,
    status: Optional[str] = None,
    is_lost: Optional[bool] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    q = db.query(Waybill).options(
        joinedload(Waybill.vehicle),
        joinedload(Waybill.driver),
    )

    if query:
        norm_q = normalize_plate(query)
        clauses = [
            Waybill.waybill_number.ilike(f"%{query}%"),
            Driver.full_name.ilike(f"%{query}%"),
        ]
        if norm_q:
            clauses.append(Vehicle.plate_number.ilike(f"%{norm_q}%"))
        q = q.outerjoin(Vehicle).outerjoin(Driver).filter(or_(*clauses))
    if vehicle_id:
        q = q.filter(Waybill.vehicle_id == vehicle_id)
    if driver_id:
        q = q.filter(Waybill.driver_id == driver_id)
    if status:
        q = q.filter(Waybill.status == status)
    if is_lost is not None:
        q = q.filter(Waybill.is_lost == is_lost)

    waybills = q.order_by(Waybill.issue_date.desc(), Waybill.id.desc()).all()
    return [enrich_waybill(w) for w in waybills]

@router.post("", response_model=WaybillOut)
def create_waybill(
    w_in: WaybillCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(["admin", "dispatcher"]))
):
    vehicle = db.query(Vehicle).filter(Vehicle.id == w_in.vehicle_id).first()
    if not vehicle:
        raise HTTPException(status_code=404, detail="Автомобиль не найден")
    driver = db.query(Driver).filter(Driver.id == w_in.driver_id).first()
    if not driver:
        raise HTTPException(status_code=404, detail="Водитель не найден")

    if w_in.valid_until and w_in.issue_date and w_in.valid_until < w_in.issue_date:
        raise HTTPException(status_code=400, detail="Дата окончания действия не может быть раньше даты выдачи")

    weekly_json = _validate_weekly_returns_json(w_in.weekly_returns) or '{"w1":false,"w2":false,"w3":false,"w4":false}'

    # If start odometer is not provided, use vehicle current mileage
    start_odo = w_in.start_odometer if w_in.start_odometer > 0 else vehicle.current_mileage
    if w_in.end_odometer > 0 and w_in.end_odometer < start_odo:
        raise HTTPException(status_code=400, detail="Конечный пробег не может быть меньше начального")
    total_dist = (w_in.end_odometer - start_odo) if w_in.end_odometer > start_odo else 0

    wb_status = "LOST" if w_in.is_lost else w_in.status
    is_lost = True if wb_status == "LOST" else w_in.is_lost

    waybill = Waybill(
        waybill_number=w_in.waybill_number,
        vehicle_id=w_in.vehicle_id,
        driver_id=w_in.driver_id,
        period_month=w_in.period_month or (w_in.issue_date.strftime("%Y-%m") if w_in.issue_date else date.today().strftime("%Y-%m")),
        issue_date=w_in.issue_date,
        valid_until=w_in.valid_until,
        start_odometer=start_odo,
        end_odometer=w_in.end_odometer,
        total_distance=total_dist,
        is_lost=is_lost,
        weekly_returns=weekly_json,
        status=wb_status,
        notes=w_in.notes
    )
    db.add(waybill)

    # Update vehicle mileage from end_odometer or start_odometer if higher
    max_odo = max(start_odo, w_in.end_odometer)
    if max_odo > vehicle.current_mileage:
        vehicle.current_mileage = max_odo

    if w_in.sync_assignment:
        prev_active = db.query(DriverAssignment).filter(
            DriverAssignment.vehicle_id == vehicle.id,
            DriverAssignment.is_active == True,
        ).all()
        same_active = any(p.driver_id == driver.id for p in prev_active)
        if not same_active:
            for p in prev_active:
                p.is_active = False
                if not p.end_date:
                    p.end_date = max(w_in.issue_date, p.start_date)
            db.add(DriverAssignment(
                vehicle_id=vehicle.id,
                driver_id=driver.id,
                start_date=w_in.issue_date,
                end_date=w_in.valid_until,
                assignment_type="PRIMARY" if not prev_active else "TEMPORARY",
                reason=f"По путевому листу №{w_in.waybill_number}",
                is_active=True,
            ))

    db.commit()
    db.refresh(waybill)

    record_audit(db, current_user, "WAYBILL", waybill.id, "CREATE", {"number": waybill.waybill_number, "plate": vehicle.plate_number, "driver": driver.full_name})
    return enrich_waybill(waybill)

@router.put("/{waybill_id}", response_model=WaybillOut)
def update_waybill(
    waybill_id: int,
    w_in: WaybillUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(["admin", "dispatcher"]))
):
    waybill = db.query(Waybill).filter(Waybill.id == waybill_id).first()
    if not waybill:
        raise HTTPException(status_code=404, detail="Путевой лист не найден")
    
    update_data = w_in.model_dump(exclude_unset=True)
    for req_field in ("waybill_number", "vehicle_id", "driver_id", "issue_date", "start_odometer", "end_odometer", "status", "is_lost"):
        if req_field in update_data and update_data[req_field] is None:
            raise HTTPException(status_code=400, detail=f"Поле {req_field} не может быть пустым")
    if "vehicle_id" in update_data:
        target_vehicle = db.query(Vehicle).filter(Vehicle.id == update_data["vehicle_id"]).first()
        if not target_vehicle:
            raise HTTPException(status_code=404, detail="Автомобиль не найден")
    if "driver_id" in update_data:
        if not db.query(Driver.id).filter(Driver.id == update_data["driver_id"]).first():
            raise HTTPException(status_code=404, detail="Водитель не найден")
    if "weekly_returns" in update_data:
        _validate_weekly_returns_json(update_data["weekly_returns"])

    # Validate effective dates and odometers before applying
    eff_issue = update_data.get("issue_date", waybill.issue_date)
    eff_valid = update_data.get("valid_until", waybill.valid_until)
    if eff_valid and eff_issue and eff_valid < eff_issue:
        raise HTTPException(status_code=400, detail="Дата окончания действия не может быть раньше даты выдачи")
    eff_start = update_data.get("start_odometer", waybill.start_odometer)
    eff_end = update_data.get("end_odometer", waybill.end_odometer)
    if eff_end > 0 and eff_end < eff_start:
        raise HTTPException(status_code=400, detail="Конечный пробег не может быть меньше начального")

    # Sync is_lost <-> status if changed
    if "is_lost" in update_data and "status" not in update_data:
        update_data["status"] = "LOST" if update_data["is_lost"] else ("RETURNED" if waybill.end_odometer > 0 else "ISSUED")
    elif "status" in update_data and "is_lost" not in update_data:
        update_data["is_lost"] = (update_data["status"] == "LOST")
    update_data.pop("total_distance", None)

    old_end = waybill.end_odometer
    old_start = waybill.start_odometer
    old_vehicle = waybill.vehicle
    changes = {}

    for field, new_val in update_data.items():
        old_val = getattr(waybill, field)
        if old_val != new_val:
            changes[field] = {"old": str(old_val), "new": str(new_val)}
            setattr(waybill, field, new_val)

    db.flush()

    # Recalculate total distance
    if waybill.end_odometer > waybill.start_odometer:
        waybill.total_distance = waybill.end_odometer - waybill.start_odometer
    else:
        waybill.total_distance = 0

    current_vehicle = db.query(Vehicle).filter(Vehicle.id == waybill.vehicle_id).first()
    eff_max = max(waybill.start_odometer, waybill.end_odometer)
    if current_vehicle and eff_max > current_vehicle.current_mileage:
        current_vehicle.current_mileage = eff_max

    if old_vehicle and (
        (old_vehicle.id != waybill.vehicle_id)
        or (old_end == old_vehicle.current_mileage and waybill.end_odometer < old_end)
        or (old_start == old_vehicle.current_mileage and waybill.start_odometer < old_start)
    ):
        _recalculate_vehicle_mileage(db, old_vehicle)

    db.commit()
    db.refresh(waybill)
    if changes:
        record_audit(db, current_user, "WAYBILL", waybill.id, "UPDATE", changes)
    return enrich_waybill(waybill)

@router.delete("/{waybill_id}")
def delete_waybill(
    waybill_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(["admin"]))
):
    waybill = db.query(Waybill).filter(Waybill.id == waybill_id).first()
    if not waybill:
        raise HTTPException(status_code=404, detail="Путевой лист не найден")
    
    num = waybill.waybill_number
    vehicle = waybill.vehicle
    deleted_end = waybill.end_odometer
    deleted_start = waybill.start_odometer

    db.delete(waybill)
    db.flush()
    if vehicle and vehicle.current_mileage in (deleted_end, deleted_start) and vehicle.current_mileage > 0:
        _recalculate_vehicle_mileage(db, vehicle)

    db.commit()
    record_audit(db, current_user, "WAYBILL", waybill_id, "DELETE", {"number": num})
    return {"status": "ok", "message": f"Путевой лист {num} удален"}
