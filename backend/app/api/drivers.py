from datetime import date
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import or_

from app.core.database import get_db
from app.models.models import Department, Driver, DriverAssignment, Waybill, Fine, MaintenanceRecord, FuelLog, User
from app.schemas.schemas import DriverOut, DriverCreate, DriverUpdate
from app.api.deps import get_current_user, require_roles, record_audit

router = APIRouter(prefix="/drivers", tags=["Водители"])


def _get_active_assignments_by_driver(db: Session, driver_ids: List[int]) -> dict[int, DriverAssignment]:
    """Batch-fetches latest active DriverAssignment per driver_id to avoid N+1 queries."""
    if not driver_ids:
        return {}
    rows = (
        db.query(DriverAssignment)
        .options(joinedload(DriverAssignment.vehicle))
        .filter(
            DriverAssignment.driver_id.in_(driver_ids),
            DriverAssignment.is_active == True,
        )
        .order_by(DriverAssignment.id.desc())
        .all()
    )
    mapping: dict[int, DriverAssignment] = {}
    for row in rows:
        if row.driver_id not in mapping:
            mapping[row.driver_id] = row
    return mapping


def enrich_driver(d: Driver, db: Session, active_assign: Optional[DriverAssignment] = None, assign_loaded: bool = False) -> dict:
    if not assign_loaded:
        active_assign = (
            db.query(DriverAssignment)
            .options(joinedload(DriverAssignment.vehicle))
            .filter(
                DriverAssignment.driver_id == d.id,
                DriverAssignment.is_active == True,
            )
            .order_by(DriverAssignment.id.desc())
            .first()
        )

    plate = active_assign.vehicle.plate_display if active_assign and active_assign.vehicle else None

    return {
        "id": d.id,
        "full_name": d.full_name,
        "phone": d.phone,
        "position": d.position,
        "department_id": d.department_id,
        "department_name": d.department.name if d.department else None,
        "status": d.status,
        "driving_contract_number": d.driving_contract_number,
        "driving_contract_url": d.driving_contract_url,
        "notes": d.notes,
        "current_vehicle_plate": plate,
        "created_at": d.created_at
    }


@router.get("", response_model=List[DriverOut])
def get_drivers(
    query: Optional[str] = None,
    department_id: Optional[int] = None,
    status: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    q = db.query(Driver).options(joinedload(Driver.department))

    if query:
        q = q.filter(
            or_(
                Driver.full_name.ilike(f"%{query}%"),
                Driver.phone.ilike(f"%{query}%"),
                Driver.position.ilike(f"%{query}%")
            )
        )
    if department_id:
        q = q.filter(Driver.department_id == department_id)
    if status:
        q = q.filter(Driver.status == status)

    drivers = q.order_by(Driver.full_name).all()
    assign_map = _get_active_assignments_by_driver(db, [d.id for d in drivers])
    return [
        enrich_driver(d, db, active_assign=assign_map.get(d.id), assign_loaded=True)
        for d in drivers
    ]


@router.get("/{driver_id}", response_model=DriverOut)
def get_driver(driver_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    d = (
        db.query(Driver)
        .options(joinedload(Driver.department))
        .filter(Driver.id == driver_id)
        .first()
    )
    if not d:
        raise HTTPException(status_code=404, detail="Водитель не найден")
    return enrich_driver(d, db)

@router.post("", response_model=DriverOut)
def create_driver(
    d_in: DriverCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(["admin", "dispatcher"]))
):
    d_data = d_in.model_dump()
    if not (d_data.get("full_name") or "").strip():
        raise HTTPException(status_code=400, detail="ФИО водителя обязательно")
    d_data["full_name"] = d_data["full_name"].strip()
    if d_data.get("department_id") is not None:
        if not db.query(Department.id).filter(Department.id == d_data["department_id"]).first():
            raise HTTPException(status_code=404, detail="Подразделение не найдено")

    driver = Driver(**d_data)
    db.add(driver)
    db.commit()
    db.refresh(driver)
    record_audit(db, current_user, "DRIVER", driver.id, "CREATE", {"name": driver.full_name})
    return enrich_driver(driver, db)

@router.put("/{driver_id}", response_model=DriverOut)
def update_driver(
    driver_id: int,
    d_in: DriverUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(["admin", "dispatcher"]))
):
    driver = db.query(Driver).filter(Driver.id == driver_id).first()
    if not driver:
        raise HTTPException(status_code=404, detail="Водитель не найден")
    
    update_data = d_in.model_dump(exclude_unset=True)
    for req_field in ("full_name", "status"):
        if req_field in update_data and (update_data[req_field] is None or not str(update_data[req_field]).strip()):
            raise HTTPException(status_code=400, detail=f"Поле {req_field} не может быть пустым")
    if "full_name" in update_data:
        update_data["full_name"] = update_data["full_name"].strip()
    if update_data.get("department_id") is not None:
        if not db.query(Department.id).filter(Department.id == update_data["department_id"]).first():
            raise HTTPException(status_code=404, detail="Подразделение не найдено")

    changes = {}
    for field, new_val in update_data.items():
        old_val = getattr(driver, field)
        if old_val != new_val:
            changes[field] = {"old": str(old_val), "new": str(new_val)}
            setattr(driver, field, new_val)

    # Auto-deactivate active vehicle assignments when driver is dismissed or suspended
    if driver.status in ("DISMISSED", "SUSPENDED"):
        active_assigns = db.query(DriverAssignment).filter(
            DriverAssignment.driver_id == driver.id,
            DriverAssignment.is_active == True,
        ).all()
        today_d = date.today()
        for a in active_assigns:
            a.is_active = False
            if not a.end_date:
                a.end_date = max(today_d, a.start_date)

    db.commit()
    db.refresh(driver)
    if changes:
        record_audit(db, current_user, "DRIVER", driver.id, "UPDATE", changes)
    return enrich_driver(driver, db)

@router.delete("/{driver_id}")
def delete_driver(
    driver_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(["admin"]))
):
    driver = db.query(Driver).filter(Driver.id == driver_id).first()
    if not driver:
        raise HTTPException(status_code=404, detail="Водитель не найден")

    has_history = (
        db.query(DriverAssignment.id).filter(DriverAssignment.driver_id == driver_id).first()
        or db.query(Waybill.id).filter(Waybill.driver_id == driver_id).first()
        or db.query(Fine.id).filter(Fine.driver_id == driver_id).first()
        or db.query(MaintenanceRecord.id).filter(MaintenanceRecord.driver_id == driver_id).first()
        or db.query(FuelLog.id).filter(FuelLog.driver_id == driver_id).first()
    )
    if has_history:
        raise HTTPException(
            status_code=400,
            detail="Нельзя удалить водителя с историей записей. Измените его статус на «Уволен»."
        )

    name = driver.full_name
    db.delete(driver)
    db.commit()
    record_audit(db, current_user, "DRIVER", driver_id, "DELETE", {"name": name})
    return {"status": "ok", "message": f"Водитель {name} удален"}
