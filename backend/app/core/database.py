import os
from sqlalchemy import create_engine, event, text, inspect
from sqlalchemy.orm import declarative_base, sessionmaker

from app.core.config import settings, DEFAULT_DB_PATH
from app.services.initial_data import normalize_plate, format_plate_display

# Ensure data directories exist
os.makedirs(os.path.dirname(DEFAULT_DB_PATH), exist_ok=True)
if settings.DATABASE_URL.startswith("sqlite:///"):
    db_file_dir = os.path.dirname(settings.DATABASE_URL.replace("sqlite:///", "", 1))
    if db_file_dir:
        os.makedirs(db_file_dir, exist_ok=True)
os.makedirs(settings.BACKUP_DIR, exist_ok=True)
os.makedirs(settings.UPLOAD_DIR, exist_ok=True)

connect_args = {}
if settings.DATABASE_URL.startswith("sqlite"):
    connect_args = {"check_same_thread": False, "timeout": 15}

engine = create_engine(
    settings.DATABASE_URL,
    connect_args=connect_args,
    pool_pre_ping=True
)

# For SQLite: enable WAL mode, busy_timeout, and foreign keys to support concurrent reads & writes
if settings.DATABASE_URL.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA busy_timeout=15000")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

_INDEX_STATEMENTS = [
    "CREATE INDEX IF NOT EXISTS ix_vehicles_company_id ON vehicles (company_id)",
    "CREATE INDEX IF NOT EXISTS ix_vehicles_department_id ON vehicles (department_id)",
    "CREATE INDEX IF NOT EXISTS ix_vehicles_status ON vehicles (status)",
    "CREATE INDEX IF NOT EXISTS ix_drivers_department_id ON drivers (department_id)",
    "CREATE INDEX IF NOT EXISTS ix_drivers_status ON drivers (status)",
    "CREATE INDEX IF NOT EXISTS ix_driver_assignments_vehicle_id ON driver_assignments (vehicle_id)",
    "CREATE INDEX IF NOT EXISTS ix_driver_assignments_driver_id ON driver_assignments (driver_id)",
    "CREATE INDEX IF NOT EXISTS ix_driver_assignments_is_active ON driver_assignments (is_active)",
    "CREATE INDEX IF NOT EXISTS ix_waybills_vehicle_id ON waybills (vehicle_id)",
    "CREATE INDEX IF NOT EXISTS ix_waybills_driver_id ON waybills (driver_id)",
    "CREATE INDEX IF NOT EXISTS ix_waybills_status ON waybills (status)",
    "CREATE INDEX IF NOT EXISTS ix_fines_vehicle_id ON fines (vehicle_id)",
    "CREATE INDEX IF NOT EXISTS ix_fines_driver_id ON fines (driver_id)",
    "CREATE INDEX IF NOT EXISTS ix_fines_status ON fines (status)",
    "CREATE INDEX IF NOT EXISTS ix_fines_violation_date ON fines (violation_date)",
    "CREATE INDEX IF NOT EXISTS ix_maintenance_records_vehicle_id ON maintenance_records (vehicle_id)",
    "CREATE INDEX IF NOT EXISTS ix_maintenance_records_driver_id ON maintenance_records (driver_id)",
    "CREATE INDEX IF NOT EXISTS ix_maintenance_records_status ON maintenance_records (status)",
    "CREATE INDEX IF NOT EXISTS ix_fuel_logs_vehicle_id ON fuel_logs (vehicle_id)",
    "CREATE INDEX IF NOT EXISTS ix_fuel_logs_driver_id ON fuel_logs (driver_id)",
    "CREATE INDEX IF NOT EXISTS ix_fuel_logs_period_date ON fuel_logs (period_date)",
    "CREATE INDEX IF NOT EXISTS ix_audit_logs_entity_name ON audit_logs (entity_name)",
    "CREATE INDEX IF NOT EXISTS ix_audit_logs_created_at ON audit_logs (created_at)",
]


_SCHEMA_MIGRATIONS = {
    "vehicles": [
        ("tech_passport_url", "VARCHAR(500)"),
        ("insurance_url", "VARCHAR(500)"),
        ("inspection_url", "VARCHAR(500)"),
    ],
    "drivers": [
        ("driving_contract_number", "VARCHAR(100)"),
        ("driving_contract_url", "VARCHAR(500)"),
    ],
}


def ensure_schema_migrations() -> None:
    """Safely adds missing nullable columns to existing tables."""
    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())
    with engine.begin() as conn:
        for table_name, columns in _SCHEMA_MIGRATIONS.items():
            if table_name not in existing_tables:
                continue
            existing_cols = {col["name"] for col in inspector.get_columns(table_name)}
            for col_name, col_type in columns:
                if col_name not in existing_cols:
                    conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_type}"))

        # Idempotent normalization of Cyrillic lookalike characters in vehicle plate numbers
        if "vehicles" in existing_tables:
            rows = conn.execute(text("SELECT id, plate_number, plate_display FROM vehicles")).fetchall()
            seen_plates = {r[1] for r in rows}
            for vid, plate, disp in rows:
                norm = normalize_plate(plate)
                new_disp = format_plate_display(norm)
                if norm and norm != plate:
                    if norm not in seen_plates:
                        seen_plates.add(norm)
                        conn.execute(
                            text("UPDATE vehicles SET plate_number = :norm, plate_display = :disp WHERE id = :id"),
                            {"norm": norm, "disp": new_disp, "id": vid},
                        )
                elif norm and new_disp and disp != new_disp:
                    conn.execute(
                        text("UPDATE vehicles SET plate_display = :disp WHERE id = :id"),
                        {"disp": new_disp, "id": vid},
                    )


def ensure_indexes() -> None:
    """Creates missing indexes on existing databases safely."""
    with engine.begin() as conn:
        for stmt in _INDEX_STATEMENTS:
            conn.execute(text(stmt))


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
