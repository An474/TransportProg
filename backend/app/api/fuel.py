from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import or_

from app.core.database import get_db
from app.models.models import Driver, FuelLog, Vehicle, User
from app.schemas.schemas import FuelLogOut, FuelLogCreate, FuelLogUpdate
from app.services.initial_data import normalize_plate
from app.api.deps import get_current_user, require_roles, record_audit

router = APIRouter(prefix="/fuel", tags=["ГСМ и Топливо"])

def enrich_fuel(f: FuelLog) -> dict:
    driver_obj = getattr(f, 'driver', None)
    vehicle_obj = getattr(f, 'vehicle', None)
    return {
        "id": f.id,
        "vehicle_id": f.vehicle_id,
        "plate_number": vehicle_obj.plate_display if vehicle_obj else "Не указан",
        "driver_id": f.driver_id,
        "driver_name": driver_obj.full_name if driver_obj else None,
        "period_date": f.period_date,
        "consumption_rate": f.consumption_rate,
        "distance_traveled": f.distance_traveled,
        "calculated_liters": round(f.calculated_liters, 2),
        "actual_liters": round(f.actual_liters, 2),
        "deviation_liters": round(f.deviation_liters, 2),
        "fuel_card_number": f.fuel_card_number,
        "notes": f.notes,
        "created_at": f.created_at
    }

@router.get("", response_model=List[FuelLogOut])
def get_fuel_logs(
    query: Optional[str] = None,
    vehicle_id: Optional[int] = None,
    driver_id: Optional[int] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    q = db.query(FuelLog).options(
        joinedload(FuelLog.vehicle),
        joinedload(FuelLog.driver),
    ).join(Vehicle)
    if query:
        norm_q = normalize_plate(query)
        clauses = [
            Driver.full_name.ilike(f"%{query}%"),
            FuelLog.fuel_card_number.ilike(f"%{query}%"),
            FuelLog.notes.ilike(f"%{query}%"),
        ]
        if norm_q:
            clauses.append(Vehicle.plate_number.ilike(f"%{norm_q}%"))
        q = q.outerjoin(Driver).filter(or_(*clauses))
    if vehicle_id:
        q = q.filter(FuelLog.vehicle_id == vehicle_id)
    if driver_id:
        q = q.filter(FuelLog.driver_id == driver_id)

    logs = q.order_by(FuelLog.period_date.desc(), FuelLog.id.desc()).all()
    return [enrich_fuel(f) for f in logs]

@router.post("", response_model=FuelLogOut)
def create_fuel_log(
    f_in: FuelLogCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(["admin", "dispatcher"]))
):
    vehicle = db.query(Vehicle).filter(Vehicle.id == f_in.vehicle_id).first()
    if not vehicle:
        raise HTTPException(status_code=404, detail="Автомобиль не найден")
    if f_in.driver_id is not None:
        if not db.query(Driver.id).filter(Driver.id == f_in.driver_id).first():
            raise HTTPException(status_code=404, detail="Водитель не найден")

    # Auto calculate if rate and distance provided
    calc_liters = f_in.calculated_liters
    if calc_liters == 0.0 and f_in.consumption_rate > 0 and f_in.distance_traveled > 0:
        calc_liters = (f_in.distance_traveled * f_in.consumption_rate) / 100.0

    deviation = f_in.actual_liters - calc_liters

    card_num = f_in.fuel_card_number or vehicle.fuel_card_number

    fuel = FuelLog(
        vehicle_id=f_in.vehicle_id,
        driver_id=f_in.driver_id,
        period_date=f_in.period_date,
        consumption_rate=f_in.consumption_rate,
        distance_traveled=f_in.distance_traveled,
        calculated_liters=calc_liters,
        actual_liters=f_in.actual_liters,
        deviation_liters=deviation,
        fuel_card_number=card_num,
        notes=f_in.notes
    )
    db.add(fuel)
    db.commit()
    db.refresh(fuel)

    record_audit(db, current_user, "FUEL", fuel.id, "CREATE", {"plate": vehicle.plate_number, "actual_liters": fuel.actual_liters})
    return enrich_fuel(fuel)

@router.put("/{fuel_id}", response_model=FuelLogOut)
def update_fuel_log(
    fuel_id: int,
    f_in: FuelLogUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(["admin", "dispatcher"]))
):
    fuel = db.query(FuelLog).filter(FuelLog.id == fuel_id).first()
    if not fuel:
        raise HTTPException(status_code=404, detail="Запись не найдена")

    update_data = f_in.model_dump(exclude_unset=True)
    for req_field in ("period_date", "consumption_rate", "distance_traveled", "calculated_liters", "actual_liters"):
        if req_field in update_data and update_data[req_field] is None:
            raise HTTPException(status_code=400, detail=f"Поле {req_field} не может быть пустым")
    if update_data.get("driver_id") is not None:
        if not db.query(Driver.id).filter(Driver.id == update_data["driver_id"]).first():
            raise HTTPException(status_code=404, detail="Водитель не найден")

    changes = {}
    for field, new_val in update_data.items():
        old_val = getattr(fuel, field)
        if old_val != new_val:
            changes[field] = {"old": str(old_val), "new": str(new_val)}
            setattr(fuel, field, new_val)

    # Recalculate normative consumption only when rate or distance changed (unless explicitly overridden)
    if "calculated_liters" not in update_data and ("consumption_rate" in update_data or "distance_traveled" in update_data):
        if fuel.consumption_rate > 0 and fuel.distance_traveled > 0:
            fuel.calculated_liters = (fuel.distance_traveled * fuel.consumption_rate) / 100.0
        else:
            fuel.calculated_liters = 0.0
    fuel.deviation_liters = fuel.actual_liters - fuel.calculated_liters

    db.commit()
    db.refresh(fuel)
    if changes:
        record_audit(db, current_user, "FUEL", fuel.id, "UPDATE", changes)
    return enrich_fuel(fuel)


@router.delete("/{fuel_id}")
def delete_fuel_log(
    fuel_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(["admin"]))
):
    f = db.query(FuelLog).filter(FuelLog.id == fuel_id).first()
    if not f:
        raise HTTPException(status_code=404, detail="Запись не найдена")
    plate = f.vehicle.plate_number if f.vehicle else None
    db.delete(f)
    db.commit()
    record_audit(db, current_user, "FUEL", fuel_id, "DELETE", {"plate": plate})
    return {"status": "ok", "message": "Запись удалена"}
