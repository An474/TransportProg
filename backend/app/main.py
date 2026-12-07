import os
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Request, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import engine, Base, SessionLocal, ensure_schema_migrations, ensure_indexes, get_db
from app.services.import_service import init_db_data
from app.services.backup_service import create_database_backup
from app.services.update_service import (
    check_for_updates,
    get_update_settings,
    register_schedule_sync_callback,
    run_scheduled_auto_update,
)

# Routers
from app.api.auth import router as auth_router
from app.api.references import router as ref_router
from app.api.vehicles import router as vehicles_router
from app.api.drivers import router as drivers_router
from app.api.assignments import router as assignments_router
from app.api.waybills import router as waybills_router
from app.api.fines import router as fines_router
from app.api.maintenance import router as maint_router
from app.api.fuel import router as fuel_router
from app.api.reports import router as reports_router
from app.api.audit import router as audit_router
from app.api.backup import router as backup_router
from app.api.system import router as system_router
from app.api.files import router as files_router
from app.api.imports import router as imports_router

scheduler = BackgroundScheduler()


def _periodic_update_check() -> None:
    try:
        check_for_updates(force=True)
    except Exception:
        pass


def sync_auto_update_schedule() -> None:
    """Adds, updates, or removes the nightly auto-update job in APScheduler."""
    job_id = "auto_update_nightly"
    try:
        conf = get_update_settings()
        if conf.get("auto_update_enabled"):
            scheduler.add_job(
                run_scheduled_auto_update,
                "cron",
                hour=int(conf.get("auto_update_hour", 3)),
                minute=15,
                id=job_id,
                replace_existing=True,
                misfire_grace_time=3600,
            )
        elif scheduler.get_job(job_id) is not None:
            scheduler.remove_job(job_id)
    except Exception:
        pass


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 1. Ensure all database tables, migrations, and performance indexes exist
    Base.metadata.create_all(bind=engine)
    ensure_schema_migrations()
    ensure_indexes()

    # 2. Seed initial data (vehicles, drivers, companies, departments, fines)
    db = SessionLocal()
    try:
        init_db_data(db)
    finally:
        db.close()

    # 3. Setup daily automated backup at 00:00 and update check/scheduler
    scheduler.add_job(
        create_database_backup,
        'cron',
        hour=0,
        minute=0,
        id="daily_backup",
        replace_existing=True,
        misfire_grace_time=3600,
    )
    scheduler.add_job(
        _periodic_update_check,
        'interval',
        hours=6,
        id="check_updates_periodic",
        replace_existing=True,
    )
    register_schedule_sync_callback(sync_auto_update_schedule)
    sync_auto_update_schedule()

    if not scheduler.running:
        scheduler.start()

    yield

    if scheduler.running:
        scheduler.shutdown()


app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.APP_VERSION,
    description="Единая автоматизированная информационная система транспортного отдела",
    lifespan=lifespan
)

# Configure CORS cleanly (with Bearer tokens, wildcard origins must not enable credentials)
raw_origins = settings.CORS_ORIGINS.strip()
if raw_origins == "*" or not raw_origins:
    cors_origins = ["*"]
    cors_credentials = False
else:
    cors_origins = [o.strip() for o in raw_origins.split(",") if o.strip()]
    cors_credentials = True

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=cors_credentials,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    return response


@app.exception_handler(IntegrityError)
async def sqlalchemy_integrity_error_handler(request: Request, exc: IntegrityError):
    return JSONResponse(
        status_code=400,
        content={"detail": "Ошибка целостности данных: дублирующая запись или неверная ссылка"},
    )


@app.get(f"{settings.API_V1_STR}/health", tags=["Система"])
def health_check(db: Session = Depends(get_db)):
    """Database and application liveness probe."""
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        raise HTTPException(status_code=503, detail="База данных недоступна")
    db_backend = "sqlite" if settings.DATABASE_URL.startswith("sqlite") else "postgresql"
    return {
        "status": "ok",
        "version": settings.APP_VERSION,
        "database": db_backend,
    }


# Connect API routers
app.include_router(auth_router, prefix=settings.API_V1_STR)
app.include_router(ref_router, prefix=settings.API_V1_STR)
app.include_router(vehicles_router, prefix=settings.API_V1_STR)
app.include_router(drivers_router, prefix=settings.API_V1_STR)
app.include_router(assignments_router, prefix=settings.API_V1_STR)
app.include_router(waybills_router, prefix=settings.API_V1_STR)
app.include_router(fines_router, prefix=settings.API_V1_STR)
app.include_router(maint_router, prefix=settings.API_V1_STR)
app.include_router(fuel_router, prefix=settings.API_V1_STR)
app.include_router(reports_router, prefix=settings.API_V1_STR)
app.include_router(audit_router, prefix=settings.API_V1_STR)
app.include_router(backup_router, prefix=settings.API_V1_STR)
app.include_router(system_router, prefix=settings.API_V1_STR)
app.include_router(files_router, prefix=settings.API_V1_STR)
app.include_router(imports_router, prefix=settings.API_V1_STR)

# Mount static frontend build if it exists
frontend_dist = os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../frontend/dist"))
if not os.path.exists(frontend_dist):
    frontend_dist = os.path.abspath(os.path.join(os.path.dirname(__file__), "../../frontend/dist"))

if os.path.exists(frontend_dist):
    frontend_dist_real = os.path.realpath(frontend_dist)
    assets_dir = os.path.join(frontend_dist_real, "assets")
    if os.path.exists(assets_dir):
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

    @app.get("/{full_path:path}")
    async def serve_spa(full_path: str):
        # Allow API and Swagger docs through
        if (
            full_path == "api"
            or full_path.startswith("api/")
            or full_path == "docs"
            or full_path.startswith("docs/")
            or full_path == "redoc"
            or full_path.startswith("redoc/")
            or full_path == "openapi.json"
        ):
            raise HTTPException(status_code=404, detail="Маршрут не найден")
        if full_path:
            candidate = os.path.realpath(os.path.join(frontend_dist_real, full_path))
            try:
                within_root = os.path.commonpath([frontend_dist_real, candidate]) == frontend_dist_real
            except ValueError:
                within_root = False
            if within_root and os.path.isfile(candidate):
                return FileResponse(candidate)
        return FileResponse(os.path.join(frontend_dist_real, "index.html"))
else:
    @app.get("/")
    def root():
        return {
            "status": "online",
            "service": settings.PROJECT_NAME,
            "docs_url": "/docs",
            "api_prefix": settings.API_V1_STR
        }
