"""
Comprehensive End-to-End Test Suite for Transport Department System.
Verifies all 12 modules, user roles, security, Kazakh UTF-8 encoding,
database consistency, and Excel export validity.
"""
import os
import sys
import io
import json
import zipfile
from datetime import date, timedelta

# Fix Windows console encoding for Kazakh characters
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')

# Ensure backend root is on path
root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, root_dir)

from fastapi.testclient import TestClient
from app.main import app

passed = 0
failed = 0

def test(name):
    def decorator(fn):
        global passed, failed
        try:
            fn()
            print(f"  [PASS] {name}")
            passed += 1
        except Exception as e:
            print(f"  [FAIL] {name}: {str(e)}")
            failed += 1
    return decorator

print("=" * 70)
print(" ЗАПУСК ПОЛНОГО КОМПЛЕКСНОГО ТЕСТИРОВАНИЯ СИСТЕМЫ ТРАНСПОРТНОГО ОТДЕЛА")
print("=" * 70)

# Tokens storage
tokens = {}
created_ids = {}

with TestClient(app) as client:
  try:
    # -------------------------------------------------------------
    # 1. AUTHENTICATION & ACCESS CONTROL (RBAC)
    # -------------------------------------------------------------
    print("\n[МОДУЛЬ 1] Авторизация и разграничение прав (RBAC)...")

    @test("1.1 Вход администратора (admin / admin123)")
    def _():
        r = client.post("/api/v1/auth/login", json={"username": "admin", "password": "admin123"})
        assert r.status_code == 200, f"Expected 200, got {r.status_code}: {r.text}"
        data = r.json()
        assert "access_token" in data
        assert data["user"]["role"] == "admin"
        tokens["admin"] = data["access_token"]

    @test("1.2 Вход диспетчера (dispatcher / disp123)")
    def _():
        r = client.post("/api/v1/auth/login", json={"username": "dispatcher", "password": "disp123"})
        assert r.status_code == 200, f"Expected 200, got {r.status_code}: {r.text}"
        tokens["dispatcher"] = r.json()["access_token"]

    @test("1.3 Вход руководителя (viewer / view123)")
    def _():
        r = client.post("/api/v1/auth/login", json={"username": "viewer", "password": "view123"})
        assert r.status_code == 200, f"Expected 200, got {r.status_code}: {r.text}"
        tokens["viewer"] = r.json()["access_token"]

    @test("1.4 Защита от неверного пароля")
    def _():
        r = client.post("/api/v1/auth/login", json={"username": "admin", "password": "wrong_password"})
        assert r.status_code == 401

    @test("1.5 Доступ к управлению пользователями: Администратор разрешен, Диспетчер запрещен")
    def _():
        h_admin = {"Authorization": f"Bearer {tokens['admin']}"}
        h_disp = {"Authorization": f"Bearer {tokens['dispatcher']}"}
        
        r_admin = client.get("/api/v1/auth/users", headers=h_admin)
        assert r_admin.status_code == 200
        
        r_disp = client.get("/api/v1/auth/users", headers=h_disp)
        assert r_disp.status_code == 403, f"Expected 403 Forbidden for dispatcher, got {r_disp.status_code}"

    @test("1.6 Защита от самоблокировки и самопонижения роли администратора")
    def _():
        h_admin = {"Authorization": f"Bearer {tokens['admin']}"}
        me = client.get("/api/v1/auth/me", headers=h_admin).json()
        r1 = client.put(f"/api/v1/auth/users/{me['id']}", json={"is_active": False}, headers=h_admin)
        assert r1.status_code == 400, f"Expected 400, got {r1.status_code}"
        r2 = client.put(f"/api/v1/auth/users/{me['id']}", json={"role": "viewer"}, headers=h_admin)
        assert r2.status_code == 400, f"Expected 400, got {r2.status_code}"

    # -------------------------------------------------------------
    # 2. REFERENCES & DICTIONARIES
    # -------------------------------------------------------------
    print("\n[МОДУЛЬ 2] Справочники (Компании и Подразделения)...")

    @test("2.1 Список компаний (Meganet, EPB, NLS, CCK)")
    def _():
        h = {"Authorization": f"Bearer {tokens['admin']}"}
        r = client.get("/api/v1/ref/companies", headers=h)
        assert r.status_code == 200, f"Expected 200, got {r.status_code}"
        comps = r.json()
        assert len(comps) >= 4
        names = [c["name"] for c in comps]
        assert any("Meganet" in n for n in names)
        assert any("Elite ProBuilding" in n for n in names)

    @test("2.2 Список подразделений (Юго-Запад, Юго-Восток, ВОЛС, Шымкент и др.)")
    def _():
        h = {"Authorization": f"Bearer {tokens['admin']}"}
        r = client.get("/api/v1/ref/departments", headers=h)
        assert r.status_code == 200, f"Expected 200, got {r.status_code}"
        depts = r.json()
        assert len(depts) >= 10

    @test("2.3 Запрет создания дубликата компании (HTTP 400)")
    def _():
        h = {"Authorization": f"Bearer {tokens['admin']}"}
        r = client.post("/api/v1/ref/companies", json={"name": "ТОО «Meganet»"}, headers=h)
        assert r.status_code == 400, f"Expected 400, got {r.status_code}"

    # -------------------------------------------------------------
    # 3. VEHICLES FLEET MANAGEMENT
    # -------------------------------------------------------------
    print("\n[МОДУЛЬ 3] Автопарк (Реестр ТС, Поиск, Карточка)...")

    @test("3.1 Загрузка реестра автопарка (217+ ТС)")
    def _():
        h = {"Authorization": f"Bearer {tokens['viewer']}"}
        r = client.get("/api/v1/vehicles?limit=300", headers=h)
        assert r.status_code == 200
        vehicles = r.json()
        assert len(vehicles) >= 217

    @test("3.2 Поиск автомобиля по госномеру (нормализованному и с пробелами)")
    def _():
        h = {"Authorization": f"Bearer {tokens['dispatcher']}"}
        r1 = client.get("/api/v1/vehicles?query=014GI02", headers=h)
        assert r1.status_code == 200
        assert len(r1.json()) >= 1
        
        r2 = client.get("/api/v1/vehicles?query=014 GI 02", headers=h)
        assert r2.status_code == 200
        assert len(r2.json()) >= 1

    @test("3.3 Создание нового автомобиля и проверка светофора техосмотра")
    def _():
        h = {"Authorization": f"Bearer {tokens['dispatcher']}"}
        payload = {
            "plate_number": "777ТЕСТ02",
            "brand_model": "JAC Sunray Тестовый",
            "fuel_type": "ДТ",
            "insurance_expiry": str(date.today() + timedelta(days=20)),  # Желтый светофор (<30 дней)
            "inspection_expiry": str(date.today() - timedelta(days=5)), # Красный светофор (просрочен)
            "status": "ACTIVE"
        }
        r = client.post("/api/v1/vehicles", json=payload, headers=h)
        assert r.status_code == 200, f"Got {r.status_code}: {r.text}"
        v = r.json()
        assert v["plate_number"] == "777TECT02"
        assert v["insurance_state"] == "WARNING"
        assert v["inspection_state"] == "EXPIRED"
        created_ids["vehicle_id"] = v["id"]

        # Verify unified Cyrillic/Latin lookup & duplicate blocking
        r_cyr = client.get("/api/v1/vehicles?query=061 ЕО 02", headers=h)
        r_lat = client.get("/api/v1/vehicles?query=061EO02", headers=h)
        assert r_cyr.status_code == 200 and r_lat.status_code == 200
        assert len(r_cyr.json()) == 1 and len(r_lat.json()) == 1
        assert r_cyr.json()[0]["id"] == r_lat.json()[0]["id"]
        r_dup = client.post("/api/v1/vehicles", json={"plate_number": "061 ЕО 02", "brand_model": "Dup"}, headers=h)
        assert r_dup.status_code == 400

    @test("3.4 Детальная карточка ТС со связанными историями")
    def _():
        h = {"Authorization": f"Bearer {tokens['viewer']}"}
        v_id = created_ids["vehicle_id"]
        r = client.get(f"/api/v1/vehicles/{v_id}/history", headers=h)
        assert r.status_code == 200
        hist = r.json()
        assert "vehicle" in hist
        assert "assignments" in hist
        assert "fines" in hist
        assert "maintenance" in hist

    @test("3.5 Запрет изменения госномера на уже существующий (HTTP 400)")
    def _():
        h = {"Authorization": f"Bearer {tokens['dispatcher']}"}
        v_id = created_ids["vehicle_id"]
        r = client.put(f"/api/v1/vehicles/{v_id}", json={"plate_number": "014GI02"}, headers=h)
        assert r.status_code == 400, f"Expected 400, got {r.status_code}"

    # -------------------------------------------------------------
    # 4. DRIVERS & KAZAKH ALPHABET PRESERVATION
    # -------------------------------------------------------------
    print("\n[МОДУЛЬ 4] Водители и поддержка казахского алфавита...")

    @test("4.1 Загрузка базы водителей (124+ водителей)")
    def _():
        h = {"Authorization": f"Bearer {tokens['viewer']}"}
        r = client.get("/api/v1/drivers", headers=h)
        assert r.status_code == 200
        drivers = r.json()
        assert len(drivers) >= 124

    @test("4.2 Корректность сохранения и поиска специфических букв казахского языка")
    def _():
        h = {"Authorization": f"Bearer {tokens['dispatcher']}"}
        kazakh_name = "Қасымжомарт Ғаниұлы Өмірзақ Әбдірахманұлы"
        payload = {
            "full_name": kazakh_name,
            "phone": "+7 707 999 88 77",
            "position": "Монтажник ВОЛС",
            "status": "ACTIVE"
        }
        r = client.post("/api/v1/drivers", json=payload, headers=h)
        assert r.status_code == 200
        d = r.json()
        assert d["full_name"] == kazakh_name, f"Expected {kazakh_name}, got {d['full_name']}"
        created_ids["driver_id"] = d["id"]

        # Search with Kazakh letter
        r_search = client.get("/api/v1/drivers?query=Ғаниұлы", headers=h)
        assert r_search.status_code == 200
        found = [x["full_name"] for x in r_search.json()]
        assert kazakh_name in found

    # -------------------------------------------------------------
    # 5. ASSIGNMENTS & DRIVER TRANSFERS
    # -------------------------------------------------------------
    print("\n[МОДУЛЬ 5] Журнал пересадок и замен водителей...")

    @test("5.1 Закрепление водителя за автомобилем и обновление текущего водителя")
    def _():
        h = {"Authorization": f"Bearer {tokens['dispatcher']}"}
        v_id = created_ids["vehicle_id"]
        d_id = created_ids["driver_id"]

        assign_payload = {
            "vehicle_id": v_id,
            "driver_id": d_id,
            "start_date": str(date.today()),
            "assignment_type": "PRIMARY",
            "reason": "Основное закрепление по приказу"
        }
        r = client.post("/api/v1/assignments", json=assign_payload, headers=h)
        assert r.status_code == 200
        created_ids["assignment_id"] = r.json()["id"]

        # Check vehicle now shows current driver
        r_veh = client.get(f"/api/v1/vehicles/{v_id}", headers=h)
        assert r_veh.status_code == 200
        assert "Ғаниұлы" in (r_veh.json()["current_driver_name"] or "")

    @test("5.2 Запрет удаления водителя с историей закреплений (HTTP 400)")
    def _():
        h_admin = {"Authorization": f"Bearer {tokens['admin']}"}
        d_id = created_ids["driver_id"]
        r = client.delete(f"/api/v1/drivers/{d_id}", headers=h_admin)
        assert r.status_code == 400, f"Expected 400, got {r.status_code}"

    # -------------------------------------------------------------
    # 6. WAYBILLS & ODOMETER TRACKING
    # -------------------------------------------------------------
    print("\n[МОДУЛЬ 6] Путевые листы и расчет пробега...")

    @test("6.1 Создание путевого листа с расчетом дистанции")
    def _():
        h = {"Authorization": f"Bearer {tokens['dispatcher']}"}
        wb_payload = {
            "waybill_number": "ПЛ-ТЕСТ-001",
            "vehicle_id": created_ids["vehicle_id"],
            "driver_id": created_ids["driver_id"],
            "period_month": "2026-11",
            "issue_date": str(date.today()),
            "start_odometer": 10000,
            "end_odometer": 10550,
            "status": "RETURNED"
        }
        r = client.post("/api/v1/waybills", json=wb_payload, headers=h)
        assert r.status_code == 200
        wb = r.json()
        assert wb["total_distance"] == 550
        created_ids["waybill_id"] = wb["id"]

    @test("6.2 Еженедельный контроль возврата (Недели 1, 2, 3, 4)")
    def _():
        h = {"Authorization": f"Bearer {tokens['dispatcher']}"}
        wb_id = created_ids["waybill_id"]
        update_payload = {
            "weekly_returns": json.dumps({"w1": True, "w2": True, "w3": False, "w4": False})
        }
        r = client.put(f"/api/v1/waybills/{wb_id}", json=update_payload, headers=h)
        assert r.status_code == 200
        assert r.json()["weekly_returns"] == update_payload["weekly_returns"]

    # -------------------------------------------------------------
    # 7. FINES & SMART DRIVER AUTO-DETECTION
    # -------------------------------------------------------------
    print("\n[МОДУЛЬ 7] Штрафы ПДД и умное автоопределение водителя...")

    @test("7.1 Автоматическое определение ответственного водителя по дате нарушения")
    def _():
        h = {"Authorization": f"Bearer {tokens['dispatcher']}"}
        fine_payload = {
            "vehicle_id": created_ids["vehicle_id"],
            "notice_number": "ШТР-ТЕСТ-999",
            "violation_date": str(date.today()),
            "accounting_date": str(date.today()),
            "amount": 19500.0,
            "status": "NEW"
        }
        r = client.post("/api/v1/fines", json=fine_payload, headers=h)
        assert r.status_code == 200
        fine = r.json()
        # Driver must be auto-assigned because of active assignment
        assert fine["driver_id"] == created_ids["driver_id"]
        assert "Ғаниұлы" in fine["driver_name"]
        created_ids["fine_id"] = fine["id"]

    @test("7.2 Перевод статуса штрафа: Оповещен -> Оплачен")
    def _():
        h = {"Authorization": f"Bearer {tokens['dispatcher']}"}
        f_id = created_ids["fine_id"]
        r = client.put(f"/api/v1/fines/{f_id}", json={"status": "PAID", "payment_date": str(date.today())}, headers=h)
        assert r.status_code == 200
        assert r.json()["status"] == "PAID"

    # -------------------------------------------------------------
    # 8. MAINTENANCE & REPAIRS
    # -------------------------------------------------------------
    print("\n[МОДУЛЬ 8] ТО, Ремонты и Эвакуация...")

    @test("8.1 Создание записи ТО и эвакуации ИП Мухраев")
    def _():
        h = {"Authorization": f"Bearer {tokens['dispatcher']}"}
        maint_payload = {
            "vehicle_id": created_ids["vehicle_id"],
            "driver_id": created_ids["driver_id"],
            "service_type": "TOW_TRUCK",
            "contractor": "ИП Мухраев",
            "document_number": "ЕРП №9999",
            "description": "Эвакуация после поломки на базу Емцова 11",
            "status": "IN_PROGRESS"
        }
        r = client.post("/api/v1/maintenance", json=maint_payload, headers=h)
        assert r.status_code == 200
        m = r.json()
        assert m["contractor"] == "ИП Мухраев"
        assert "777" in m["plate_number"]
        created_ids["maint_id"] = m["id"]

    # -------------------------------------------------------------
    # 9. FUEL LOGS
    # -------------------------------------------------------------
    print("\n[МОДУЛЬ 9] Учет ГСМ и топлива...")

    @test("9.1 Внесение фактической заправки и расчет отклонений")
    def _():
        h = {"Authorization": f"Bearer {tokens['dispatcher']}"}
        fuel_payload = {
            "vehicle_id": created_ids["vehicle_id"],
            "driver_id": created_ids["driver_id"],
            "period_date": str(date.today()),
            "consumption_rate": 10.0,
            "distance_traveled": 500.0,
            "actual_liters": 55.0,
            "fuel_card_number": "9900-1122-3344"
        }
        r = client.post("/api/v1/fuel", json=fuel_payload, headers=h)
        assert r.status_code == 200, f"Got {r.status_code}: {r.text}"
        fl = r.json()
        assert fl["calculated_liters"] == 50.0  # (500 * 10) / 100
        assert fl["actual_liters"] == 55.0
        assert fl["deviation_liters"] == 5.0    # 55 - 50 = +5.0 (перерасход)
        created_ids["fuel_id"] = fl["id"]

    @test("9.2 Обновление записи ГСМ (PUT) и пересчет отклонения")
    def _():
        h = {"Authorization": f"Bearer {tokens['dispatcher']}"}
        f_id = created_ids["fuel_id"]
        r = client.put(f"/api/v1/fuel/{f_id}", json={"actual_liters": 48.0}, headers=h)
        assert r.status_code == 200, f"Got {r.status_code}: {r.text}"
        fl = r.json()
        assert fl["actual_liters"] == 48.0
        assert fl["deviation_liters"] == -2.0   # 48 - 50 = -2.0 (экономия)

    # -------------------------------------------------------------
    # 10. REPORTS & EXCEL EXPORT
    # -------------------------------------------------------------
    print("\n[МОДУЛЬ 10] Аналитика и Экспорт в Excel...")

    @test("10.1 Показатели сводного дашборда")
    def _():
        h = {"Authorization": f"Bearer {tokens['viewer']}"}
        r = client.get("/api/v1/reports/dashboard", headers=h)
        assert r.status_code == 200
        data = r.json()
        assert "total_vehicles" in data
        assert "active_vehicles" in data
        assert "inspection_expired" in data

    @test("10.2 Выгрузка реестра автопарка в Excel (.xlsx) с валидацией файла")
    def _():
        h = {"Authorization": f"Bearer {tokens['admin']}"}
        r = client.get("/api/v1/reports/export/vehicles", headers=h)
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("application/vnd.openxmlformats")
        # Verify it is a valid zip/xlsx archive
        zipfile.ZipFile(io.BytesIO(r.content))

    @test("10.3 Выгрузка служебной записки в СБ по штрафам (.xlsx)")
    def _():
        h = {"Authorization": f"Bearer {tokens['admin']}"}
        r = client.get("/api/v1/reports/export/memo", headers=h)
        assert r.status_code == 200
        zipfile.ZipFile(io.BytesIO(r.content))

    @test("10.4 Скачивание отчета через параметр ?token=... (для вкладок браузера)")
    def _():
        token = tokens["viewer"]
        r = client.get(f"/api/v1/reports/export/vehicles?token={token}")
        assert r.status_code == 200

    @test("10.5 Выгрузка всех штрафов и реестра ТО в Excel (.xlsx)")
    def _():
        import openpyxl
        h = {"Authorization": f"Bearer {tokens['admin']}"}
        r_fines = client.get("/api/v1/reports/export/fines", headers=h)
        assert r_fines.status_code == 200
        wb_fines = openpyxl.load_workbook(io.BytesIO(r_fines.content))
        assert "Штрафы ПДД" in wb_fines.sheetnames

        r_maint = client.get("/api/v1/reports/export/maintenance", headers=h)
        assert r_maint.status_code == 200
        wb_maint = openpyxl.load_workbook(io.BytesIO(r_maint.content))
        assert "ТО и Ремонты" in wb_maint.sheetnames

    # -------------------------------------------------------------
    # 11. AUDIT TRAIL
    # -------------------------------------------------------------
    print("\n[МОДУЛЬ 11] Журнал аудита...")

    @test("11.1 Запись всех действий в аудит-лог")
    def _():
        h = {"Authorization": f"Bearer {tokens['admin']}"}
        r = client.get("/api/v1/audit", headers=h)
        assert r.status_code == 200
        logs = r.json()
        assert len(logs) > 0
        actions = [l["action"] for l in logs]
        assert "CREATE" in actions

    # -------------------------------------------------------------
    # 12. BACKUPS & GOOGLE DRIVE WEBHOOK
    # -------------------------------------------------------------
    print("\n[МОДУЛЬ 12] Резервные копии и Google Диск...")

    @test("12.1 Создание резервной копии базы данных в папке Backups")
    def _():
        from app.core.config import settings as app_settings
        assert os.path.basename(os.path.normpath(app_settings.BACKUP_DIR)) == "Backups"
        h = {"Authorization": f"Bearer {tokens['admin']}"}
        r = client.post("/api/v1/backup/create", headers=h)
        assert r.status_code == 200
        res = r.json()
        assert res["status"] == "ok"
        assert res["filename"].endswith(".zip")
        assert os.path.isfile(os.path.join(app_settings.BACKUP_DIR, res["filename"]))
        created_ids["backup_filename"] = res["filename"]
        created_ids.setdefault("test_backups", []).append(res["filename"])

    @test("12.2 Сохранение и чтение настроек Google Диска (с валидацией URL)")
    def _():
        from app.core.config import settings as app_settings
        orig_settings_bytes = (
            open(app_settings.SETTINGS_FILE, "rb").read()
            if os.path.exists(app_settings.SETTINGS_FILE)
            else None
        )
        try:
            h = {"Authorization": f"Bearer {tokens['admin']}"}
            r_bad = client.post("/api/v1/backup/settings", json={"google_drive_webhook_url": "http://127.0.0.1/hook", "google_drive_enabled": True}, headers=h)
            assert r_bad.status_code == 422, f"Expected 422 for insecure URL, got {r_bad.status_code}"

            settings_payload = {
                "google_drive_webhook_url": "https://script.google.com/macros/s/TEST_MACRO/exec",
                "google_drive_enabled": False
            }
            r = client.post("/api/v1/backup/settings", json=settings_payload, headers=h)
            assert r.status_code == 200

            r_get = client.get("/api/v1/backup/settings", headers=h)
            assert r_get.status_code == 200
            assert r_get.json()["google_drive_webhook_url"] == settings_payload["google_drive_webhook_url"]
            assert "Backups" in r_get.json().get("backup_dir", "")
        finally:
            if orig_settings_bytes is None:
                if os.path.exists(app_settings.SETTINGS_FILE):
                    os.remove(app_settings.SETTINGS_FILE)
            else:
                with open(app_settings.SETTINGS_FILE, "wb") as f:
                    f.write(orig_settings_bytes)

    @test("12.3 Скачивание архива резервной копии и защита от Path Traversal")
    def _():
        h = {"Authorization": f"Bearer {tokens['admin']}"}
        fname = created_ids["backup_filename"]
        r = client.get(f"/api/v1/backup/download/{fname}", headers=h)
        assert r.status_code == 200
        with zipfile.ZipFile(io.BytesIO(r.content)) as zf:
            assert "transport.db" in zf.namelist()
        r_trav = client.get("/api/v1/backup/download/..%2Fsettings.json", headers=h)
        assert r_trav.status_code in (400, 404)

    @test("12.4 Восстановление данных из локального бэкапа и загруженного файла")
    def _():
        h_admin = {"Authorization": f"Bearer {tokens['admin']}"}
        h_disp = {"Authorization": f"Bearer {tokens['dispatcher']}"}
        fname = created_ids["backup_filename"]

        # Create temporary marker vehicle AFTER backup was taken
        r_mk = client.post("/api/v1/vehicles", json={
            "plate_number": "998RST02",
            "brand_model": "Marker Restore Test",
            "fuel_type": "АИ-92",
            "status": "ACTIVE",
            "current_mileage": 100
        }, headers=h_admin)
        assert r_mk.status_code == 200, r_mk.text
        assert any(v["plate_number"] == "998RST02" for v in client.get("/api/v1/vehicles?query=998RST02", headers=h_admin).json())

        # RBAC: dispatcher forbidden; bad upload and path traversal rejected
        r_forb = client.post(f"/api/v1/backup/restore/{fname}", headers=h_disp)
        assert r_forb.status_code == 403

        r_bad = client.post(
            "/api/v1/backup/restore-upload",
            files={"file": ("broken.zip", b"not-a-zip", "application/zip")},
            headers=h_admin,
        )
        assert r_bad.status_code == 400

        r_trav = client.post("/api/v1/backup/restore/..%2Fsettings.json", headers=h_admin)
        assert r_trav.status_code in (400, 404, 405)

        r_trav_win = client.post("/api/v1/backup/restore/..%5Csettings.json", headers=h_admin)
        assert r_trav_win.status_code in (400, 404)

        # Restore from local backup -> marker vehicle must disappear & pre_restore backup created
        r_res = client.post(f"/api/v1/backup/restore/{fname}", headers=h_admin)
        assert r_res.status_code == 200, r_res.text
        res_data = r_res.json()
        assert res_data["status"] == "ok"
        assert res_data.get("pre_restore_backup")
        created_ids.setdefault("test_backups", []).append(res_data["pre_restore_backup"])
        assert len(client.get("/api/v1/vehicles?query=998RST02", headers=h_admin).json()) == 0

        # Download valid archive and restore via upload endpoint as well
        dl_bytes = client.get(f"/api/v1/backup/download/{fname}", headers=h_admin).content
        r_up = client.post(
            "/api/v1/backup/restore-upload",
            files={"file": (fname, dl_bytes, "application/zip")},
            headers=h_admin,
        )
        assert r_up.status_code == 200, r_up.text
        up_data = r_up.json()
        assert up_data["status"] == "ok"
        if up_data.get("pre_restore_backup"):
            created_ids.setdefault("test_backups", []).append(up_data["pre_restore_backup"])

    # -------------------------------------------------------------
    # 13. SYSTEM, HEALTHCHECK & SECURITY
    # -------------------------------------------------------------
    print("\n[МОДУЛЬ 13] Здоровье системы, безопасность и обновления...")

    @test("13.1 Проверка версии и обновлений GitHub")
    def _():
        h = {"Authorization": f"Bearer {tokens['admin']}"}
        r = client.get("/api/v1/system/updates", headers=h)
        assert r.status_code == 200
        data = r.json()
        assert "current_version" in data
        assert "has_update" in data

    @test("13.2 Healthcheck (/api/v1/health)")
    def _():
        r = client.get("/api/v1/health")
        assert r.status_code == 200
        data = r.json()
        assert data["status"] == "ok"
        assert data["database"] in ("sqlite", "postgresql")

    @test("13.3 Защита от Path Traversal при раздаче статики")
    def _():
        r = client.get("/../backend/data/transport.db")
        assert not r.content.startswith(b"SQLite format 3")

    @test("13.4 Настройки автообновления, py_compile фильтр и защита rollback")
    def _():
        from app.services.update_service import _state_file_path
        h_admin = {"Authorization": f"Bearer {tokens['admin']}"}
        h_disp = {"Authorization": f"Bearer {tokens['dispatcher']}"}
        state_file = _state_file_path()
        orig_state_bytes = open(state_file, "rb").read() if os.path.exists(state_file) else None

        try:
            # RBAC: dispatcher cannot access update endpoints
            assert client.get("/api/v1/system/update-status", headers=h_disp).status_code == 403
            assert client.get("/api/v1/system/update-status", headers=h_admin).status_code == 200
            assert client.get("/api/v1/system/rollbacks", headers=h_admin).status_code == 200

            # Update settings round-trip & invalid hour validation
            r_get = client.get("/api/v1/system/update-settings", headers=h_admin)
            assert r_get.status_code == 200
            r_bad_hr = client.post(
                "/api/v1/system/update-settings",
                json={"auto_update_enabled": True, "auto_update_hour": 29},
                headers=h_admin,
            )
            assert r_bad_hr.status_code == 400
            r_set = client.post(
                "/api/v1/system/update-settings",
                json={"auto_update_enabled": True, "auto_update_hour": 4},
                headers=h_admin,
            )
            assert r_set.status_code == 200
            assert r_set.json()["auto_update_enabled"] is True
            assert r_set.json()["auto_update_hour"] == 4

            # Reject non-zip offline upload
            r_nonzip = client.post(
                "/api/v1/system/update-upload",
                files={"file": ("not_a_zip.txt", b"hello", "text/plain")},
                headers=h_admin,
            )
            assert r_nonzip.status_code == 400

            # Reject zip with broken Python syntax (py_compile gate before touching live code)
            bad_buf = io.BytesIO()
            with zipfile.ZipFile(bad_buf, "w", zipfile.ZIP_DEFLATED) as zf:
                zf.writestr("VERSION", "9.9.9")
                zf.writestr("backend/app/main.py", "def broken_syntax(:\n    pass\n")
                zf.writestr("frontend/dist/index.html", "<html></html>")
            r_bad_py = client.post(
                "/api/v1/system/update-upload",
                files={"file": ("bad_update.zip", bad_buf.getvalue(), "application/zip")},
                headers=h_admin,
            )
            assert r_bad_py.status_code == 400

            # Reject rollback path traversal & missing file
            assert client.post("/api/v1/system/rollback/..%5Csettings.json", headers=h_admin).status_code in (400, 404)
            assert client.post("/api/v1/system/rollback/rollback_v0.0.1_20260101_000000.zip", headers=h_admin).status_code in (400, 404)
        finally:
            if orig_state_bytes is None:
                if os.path.exists(state_file):
                    os.remove(state_file)
            else:
                with open(state_file, "wb") as f:
                    f.write(orig_state_bytes)

    @test("13.5 Изолированное транзакционное обновление: SHA-256, чистка мусора и откат")
    def _():
        import tempfile, hashlib
        from app.services.update_service import _apply_update_archive, list_rollbacks, rollback_to_snapshot

        with tempfile.TemporaryDirectory(prefix="upd_test_") as td:
            tmp_root = os.path.join(td, "project")
            os.makedirs(os.path.join(tmp_root, "backend", "app"), exist_ok=True)
            os.makedirs(os.path.join(tmp_root, "frontend", "dist"), exist_ok=True)
            open(os.path.join(tmp_root, "backend", "app", "main.py"), "w", encoding="utf-8").write("VER = 1\n")
            open(os.path.join(tmp_root, "backend", "app", "stale_old.py"), "w", encoding="utf-8").write("OLD = True\n")
            open(os.path.join(tmp_root, "frontend", "dist", "index.html"), "w", encoding="utf-8").write("v1")
            open(os.path.join(tmp_root, "frontend", "dist", "old_chunk.js"), "w", encoding="utf-8").write("stale")
            open(os.path.join(tmp_root, "backend", "requirements.txt"), "w", encoding="utf-8").write("fastapi>=0.110.0\n")

            upd_zip = os.path.join(td, "update_v2.zip")
            with zipfile.ZipFile(upd_zip, "w", zipfile.ZIP_DEFLATED) as zf:
                zf.writestr("VERSION", "2.0.0")
                zf.writestr("backend/app/main.py", "VER = 2\n")
                zf.writestr("frontend/dist/index.html", "v2")
                zf.writestr("backend/requirements.txt", "fastapi>=0.110.0\n")

            good_sha = hashlib.sha256(open(upd_zip, "rb").read()).hexdigest()

            # 1) Wrong SHA-256 must fail without altering files
            failed_sha = False
            try:
                _apply_update_archive(
                    upd_zip, root_dir=tmp_root, expected_sha256="0" * 64,
                    create_db_backup=False, create_rollback_snapshot=True,
                    install_dependencies=False, trigger_restart=False,
                )
            except ValueError:
                failed_sha = True
            assert failed_sha
            assert os.path.isfile(os.path.join(tmp_root, "backend", "app", "stale_old.py"))

            # 2) Valid SHA-256 applies v2, removes stale files, and writes rollback snapshot
            res = _apply_update_archive(
                upd_zip, root_dir=tmp_root, expected_sha256=good_sha,
                create_db_backup=False, create_rollback_snapshot=True,
                install_dependencies=False, trigger_restart=False,
            )
            assert res["status"] == "ok" and res["to_version"] == "2.0.0"
            assert "VER = 2" in open(os.path.join(tmp_root, "backend", "app", "main.py"), encoding="utf-8").read()
            assert not os.path.exists(os.path.join(tmp_root, "backend", "app", "stale_old.py"))
            assert not os.path.exists(os.path.join(tmp_root, "frontend", "dist", "old_chunk.js"))

            snaps = list_rollbacks(root_dir=tmp_root)
            assert len(snaps) == 1
            snap_name = snaps[0]["filename"]

            # 3) Rollback restores v1 files including previously deleted stale files
            rb = rollback_to_snapshot(
                snap_name, root_dir=tmp_root, trigger_restart=False, create_db_backup=False
            )
            assert rb["status"] == "ok"
            assert "VER = 1" in open(os.path.join(tmp_root, "backend", "app", "main.py"), encoding="utf-8").read()
            assert os.path.isfile(os.path.join(tmp_root, "backend", "app", "stale_old.py"))
            assert os.path.isfile(os.path.join(tmp_root, "frontend", "dist", "old_chunk.js"))

    # -------------------------------------------------------------
    # 14. NEW FIXES: WAYBILL DELETE/SYNC, MEMO CLEAR, DOCS & UPLOAD
    # -------------------------------------------------------------
    print("\n[МОДУЛЬ 14] Новые правки (удаление ПЛ, служебка СБ, сканы и договор вождения)...")

    @test("14.1 Удаление путевого листа с пересчетом пробега авто и sync_assignment")
    def _():
        h_admin = {"Authorization": f"Bearer {tokens['admin']}"}
        h_disp = {"Authorization": f"Bearer {tokens['dispatcher']}"}
        v_id = created_ids["vehicle_id"]
        d_id = created_ids["driver_id"]

        # Create a test waybill with inflated odometer + sync_assignment=True
        r_wb = client.post("/api/v1/waybills", json={
            "waybill_number": "ПЛ-999-ТЕСТ",
            "vehicle_id": v_id,
            "driver_id": d_id,
            "period_month": "2026-11",
            "issue_date": str(date.today()),
            "start_odometer": 10000,
            "end_odometer": 99999999,
            "status": "RETURNED",
            "sync_assignment": True
        }, headers=h_disp)
        assert r_wb.status_code == 200, r_wb.text
        tmp_wb_id = r_wb.json()["id"]

        # History must contain waybills list
        r_hist = client.get(f"/api/v1/vehicles/{v_id}/history", headers=h_disp)
        assert r_hist.status_code == 200
        assert any(w["id"] == tmp_wb_id for w in r_hist.json().get("waybills", []))

        # Vehicle mileage inflated
        r_veh1 = client.get(f"/api/v1/vehicles/{v_id}", headers=h_disp)
        assert r_veh1.json()["current_mileage"] == 99999999

        # Delete inflated waybill -> mileage must roll back to previous max (10550 from test 6.1)
        r_del = client.delete(f"/api/v1/waybills/{tmp_wb_id}", headers=h_admin)
        assert r_del.status_code == 200
        r_veh2 = client.get(f"/api/v1/vehicles/{v_id}", headers=h_disp)
        assert r_veh2.json()["current_mileage"] == 10550, f"Expected 10550, got {r_veh2.json()['current_mileage']}"

    @test("14.2 Логика служебки СБ: REFUSED без флага, автоснятие при PAID и clear-memo")
    def _():
        import openpyxl
        h_disp = {"Authorization": f"Bearer {tokens['dispatcher']}"}
        v_id = created_ids["vehicle_id"]

        # Preserve existing real fines with in_official_memo=True
        existing_memo = client.get("/api/v1/fines?in_official_memo=true", headers=h_disp).json()
        preserved_ids = [f["id"] for f in existing_memo]

        try:
            # 1) REFUSED without in_official_memo=True must NOT appear in memo-candidates
            r_ref = client.post("/api/v1/fines", json={
                "vehicle_id": v_id,
                "notice_number": "ШТР-ОТКАЗ-ТЕСТ",
                "violation_date": str(date.today()),
                "amount": 5000.0,
                "status": "REFUSED",
                "in_official_memo": False
            }, headers=h_disp)
            assert r_ref.status_code == 200
            ref_id = r_ref.json()["id"]
            created_ids["extra_fine_ids"] = [ref_id]

            cands = client.get("/api/v1/fines/memo-candidates", headers=h_disp).json()
            assert all(c["id"] != ref_id for c in cands)

            # 2) Include in memo, verify it's in export/memo, then mark PAID -> auto-removed from memo
            client.put(f"/api/v1/fines/{ref_id}", json={"in_official_memo": True}, headers=h_disp)
            cands2 = client.get("/api/v1/fines/memo-candidates", headers=h_disp).json()
            assert any(c["id"] == ref_id for c in cands2)

            r_paid = client.put(f"/api/v1/fines/{ref_id}", json={"status": "PAID", "payment_date": str(date.today())}, headers=h_disp)
            assert r_paid.status_code == 200
            assert r_paid.json()["in_official_memo"] is False

            # 3) Create another memo fine, export memo, then clear-memo
            r_m2 = client.post("/api/v1/fines", json={
                "vehicle_id": v_id,
                "notice_number": "ШТР-СБ-ТЕСТ",
                "violation_date": str(date.today()),
                "amount": 10000.0,
                "status": "REFUSED",
                "in_official_memo": True
            }, headers=h_disp)
            assert r_m2.status_code == 200
            m2_id = r_m2.json()["id"]
            created_ids["extra_fine_ids"].append(m2_id)

            r_memo_xlsx = client.get("/api/v1/reports/export/memo", headers=h_disp)
            assert r_memo_xlsx.status_code == 200
            wb_m = openpyxl.load_workbook(io.BytesIO(r_memo_xlsx.content))
            ws_m = wb_m.active
            notices = [ws_m.cell(row=r, column=4).value for r in range(8, ws_m.max_row + 1)]
            assert "ШТР-СБ-ТЕСТ" in notices

            r_clr = client.post("/api/v1/fines/clear-memo", headers=h_disp)
            assert r_clr.status_code == 200
            cands3 = client.get("/api/v1/fines/memo-candidates", headers=h_disp).json()
            assert len(cands3) == 0
        finally:
            for fid in preserved_ids:
                client.put(f"/api/v1/fines/{fid}", json={"in_official_memo": True}, headers=h_disp)

    @test("14.3 Загрузка сканов, договор вождения водителя и ссылки на документы авто")
    def _():
        h_disp = {"Authorization": f"Bearer {tokens['dispatcher']}"}
        # Reject forbidden extension
        r_bad = client.post("/api/v1/files/upload", files={"file": ("evil.exe", b"MZ", "application/octet-stream")}, headers=h_disp)
        assert r_bad.status_code == 400

        # Upload valid PDF
        r_up = client.post("/api/v1/files/upload", files={"file": ("scan_test.pdf", b"%PDF-1.4 test", "application/pdf")}, headers=h_disp)
        assert r_up.status_code == 200, r_up.text
        up_data = r_up.json()
        created_ids["uploaded_filename"] = up_data["filename"]

        # Download with ?token= and verify traversal blocked
        r_dl = client.get(f"{up_data['url']}?token={tokens['viewer']}")
        assert r_dl.status_code == 200
        assert r_dl.content == b"%PDF-1.4 test"
        r_trav = client.get(f"/api/v1/files/..%2F..%2Fsettings.json?token={tokens['admin']}")
        assert r_trav.status_code in (400, 404)

        # Save driving contract on driver and doc links on vehicle
        d_id = created_ids["driver_id"]
        v_id = created_ids["vehicle_id"]
        r_d = client.put(f"/api/v1/drivers/{d_id}", json={
            "driving_contract_number": "ДВ-777",
            "driving_contract_url": up_data["url"],
        }, headers=h_disp)
        assert r_d.status_code == 200
        assert r_d.json()["driving_contract_number"] == "ДВ-777"
        assert r_d.json()["driving_contract_url"] == up_data["url"]

        r_v = client.put(f"/api/v1/vehicles/{v_id}", json={
            "tech_passport_url": up_data["url"],
            "insurance_url": "https://example.com/insurance.pdf",
            "inspection_url": "https://example.com/inspection.pdf",
        }, headers=h_disp)
        assert r_v.status_code == 200
        assert r_v.json()["tech_passport_url"] == up_data["url"]
        assert r_v.json()["insurance_url"] == "https://example.com/insurance.pdf"

    # -------------------------------------------------------------
    # 15. UNIVERSAL EXCEL IMPORT (7 ENTITIES)
    # -------------------------------------------------------------
    print("\n[МОДУЛЬ 15] Универсальный импорт Excel (шаблоны, inspect, commit, идемпотентность)...")

    def _make_xlsx(sheet_name: str, rows: list) -> bytes:
        import openpyxl
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = sheet_name
        for r in rows:
            ws.append(r)
        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)
        return buf.getvalue()

    @test("15.1 Метаданные, шаблоны и RBAC/формат для всех 7 разделов импорта")
    def _():
        import openpyxl
        h_disp = {"Authorization": f"Bearer {tokens['dispatcher']}"}
        h_view = {"Authorization": f"Bearer {tokens['viewer']}"}
        entities = ["vehicles", "drivers", "assignments", "waybills", "fines", "maintenance", "fuel"]
        for ent in entities:
            r_meta = client.get(f"/api/v1/import/{ent}/meta", headers=h_disp)
            assert r_meta.status_code == 200, f"meta failed for {ent}: {r_meta.text}"
            assert len(r_meta.json()["fields"]) >= 3

            r_tpl = client.get(f"/api/v1/import/{ent}/template", headers=h_disp)
            assert r_tpl.status_code == 200, f"template failed for {ent}"
            wb_t = openpyxl.load_workbook(io.BytesIO(r_tpl.content))
            assert "Данные" in wb_t.sheetnames and "Инструкция" in wb_t.sheetnames

        # Viewer forbidden & .txt rejected
        xlsx_dummy = _make_xlsx("Данные", [["Гос. номер", "Марка"], ["991TST02", "Test"]])
        r_v = client.post(
            "/api/v1/import/vehicles/inspect",
            files={"file": ("test.xlsx", xlsx_dummy, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            headers=h_view,
        )
        assert r_v.status_code == 403

        r_bad = client.post(
            "/api/v1/import/vehicles/inspect",
            files={"file": ("bad.txt", b"hello", "text/plain")},
            headers=h_disp,
        )
        assert r_bad.status_code == 400

    @test("15.2 Импорт авто и водителей (кириллица/латиница и частичное обновление)")
    def _():
        h_disp = {"Authorization": f"Bearer {tokens['dispatcher']}"}
        # Import new vehicle with Cyrillic letters ЕА + update GPS without wiping brand
        v_xlsx = _make_xlsx("Авто", [
            ["Гос. номер", "Марка", "Компания", "ГСМ", "GPS"],
            ["992 ЕА 02", "DFSK C 35", "Meganet", "АИ-92", "30.06.26 Улан"],
        ])
        r_ins = client.post(
            "/api/v1/import/vehicles/inspect",
            files={"file": ("veh.xlsx", v_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            headers=h_disp,
        )
        assert r_ins.status_code == 200, r_ins.text
        assert r_ins.json()["summary"]["valid_create"] == 1

        r_com = client.post(
            "/api/v1/import/vehicles/commit",
            files={"file": ("veh.xlsx", v_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            headers=h_disp,
        )
        assert r_com.status_code == 200, r_com.text
        assert r_com.json()["created"] == 1

        # Re-inspect using Latin EA -> must match existing vehicle as update, not create duplicate
        v_xlsx_upd = _make_xlsx("Бренд", [
            ["Гос. номер", "Брендирование"],
            ["992EA02", "Да"],
        ])
        r_com2 = client.post(
            "/api/v1/import/vehicles/commit",
            files={"file": ("veh_upd.xlsx", v_xlsx_upd, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            headers=h_disp,
        )
        assert r_com2.status_code == 200
        assert r_com2.json()["updated"] == 1

        v_list = client.get("/api/v1/vehicles?query=992EA02", headers=h_disp).json()
        assert len(v_list) == 1
        assert v_list[0]["has_gps"] is True and v_list[0]["has_branding"] is True
        assert v_list[0]["brand_model"] == "DFSK C 35"
        created_ids["import_vehicle_id"] = v_list[0]["id"]

        # Import driver
        d_xlsx = _make_xlsx("Водители", [
            ["ФИО", "Телефон", "Должность", "Отдел"],
            ["Импорт Тест Водитель", "+7 (701) 555-44-33", "Инсталлятор", "ЮЗ"],
        ])
        r_dc = client.post(
            "/api/v1/import/drivers/commit",
            files={"file": ("drv.xlsx", d_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            headers=h_disp,
        )
        assert r_dc.status_code == 200 and r_dc.json()["created"] == 1
        d_list = client.get("/api/v1/drivers?query=Импорт Тест Водитель", headers=h_disp).json()
        assert len(d_list) == 1 and d_list[0]["phone"] == "87015554433"
        created_ids["import_driver_id"] = d_list[0]["id"]

    @test("15.3 Импорт закреплений, путевых (смешанная ячейка), штрафов (склейка), ТО и ГСМ")
    def _():
        h_disp = {"Authorization": f"Bearer {tokens['dispatcher']}"}
        # Assignments
        a_xlsx = _make_xlsx("Закрепления", [
            ["Гос. номер", "Водитель", "Дата начала", "Тип"],
            ["992EA02", "Импорт Тест Водитель", "01.10.2026", "PRIMARY"],
        ])
        r_ac = client.post(
            "/api/v1/import/assignments/commit",
            files={"file": ("assign.xlsx", a_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            headers=h_disp,
        )
        assert r_ac.status_code == 200 and r_ac.json()["created"] == 1

        # Waybills with mixed driver cell + garbage row (must not create 'ремонт' driver)
        w_xlsx = _make_xlsx("Октябрь", [
            ["№ путевки", "Гос. номер", "Водитель закрепленный", "Кон. одометр (км)"],
            ["ПЛ-ИМП-992", "992EA02", "(01-31.10.26 Импорт Тест Водитель 87015554433 не сдал)", "12345"],
            ["2", "992EA02", "ремонт с 15.10.26", "0"],
        ])
        r_wc = client.post(
            "/api/v1/import/waybills/commit",
            files={"file": ("wb.xlsx", w_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            headers=h_disp,
        )
        assert r_wc.status_code == 200
        assert r_wc.json()["created"] == 1 and r_wc.json()["skipped"] == 1
        assert r_wc.json()["created_drivers_count"] == 0

        w_list = client.get("/api/v1/waybills?query=ПЛ-ИМП-992", headers=h_disp).json()
        assert len(w_list) == 1 and w_list[0]["period_month"] == "2026-10"
        created_ids["import_waybill_id"] = w_list[0]["id"]

        # Fines with blob cell & idempotency
        f_xlsx = _make_xlsx("09.06.26", [
            ["гос.№ авто", "Дата получено от бухг", "№, дата штрафа", "оплачено дата"],
            ["992EA02", "09.06.2026", "267588239990001 от 06.04.2026 мега 992EA02", "10.06.2026"],
        ])
        r_fc1 = client.post(
            "/api/v1/import/fines/commit",
            files={"file": ("fines.xlsx", f_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            headers=h_disp,
        )
        assert r_fc1.status_code == 200 and r_fc1.json()["created"] == 1
        r_fi2 = client.post(
            "/api/v1/import/fines/inspect",
            files={"file": ("fines.xlsx", f_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            data={"mode": "create_only"},
            headers=h_disp,
        )
        assert r_fi2.status_code == 200 and r_fi2.json()["summary"]["valid_create"] == 0

        f_list = client.get("/api/v1/fines?query=267588239990001", headers=h_disp).json()
        assert len(f_list) == 1 and f_list[0]["status"] == "PAID"
        created_ids["import_fine_id"] = f_list[0]["id"]

        # Maintenance with prose in mileage column -> description + auto service_type
        m_xlsx = _make_xlsx("ТО", [
            ["Гос.номер", "Дата запроса", "Пробег", "Примечание"],
            ["992EA02", "05.06.2026", "Эвакуатор до Емцова 11", "ЕРП №5799 от 09.06.26"],
        ])
        r_mc = client.post(
            "/api/v1/import/maintenance/commit",
            files={"file": ("to.xlsx", m_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            headers=h_disp,
        )
        assert r_mc.status_code == 200 and r_mc.json()["created"] == 1
        m_list = client.get("/api/v1/maintenance?query=5799", headers=h_disp).json()
        assert len(m_list) == 1 and m_list[0]["service_type"] == "TOW_TRUCK"
        created_ids["import_maint_id"] = m_list[0]["id"]

        # Fuel with auto calculation
        fl_xlsx = _make_xlsx("ГСМ", [
            ["Гос.номер", "Дата", "Норма в литр /100км", "Пробег", "Факт"],
            ["992EA02", "01.10.2026", "10", "1500", "160"],
        ])
        r_flc = client.post(
            "/api/v1/import/fuel/commit",
            files={"file": ("fuel.xlsx", fl_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            headers=h_disp,
        )
        assert r_flc.status_code == 200 and r_flc.json()["created"] == 1
        fl_list = client.get(f"/api/v1/fuel?vehicle_id={created_ids['import_vehicle_id']}", headers=h_disp).json()
        assert len(fl_list) == 1 and fl_list[0]["calculated_liters"] == 150.0 and fl_list[0]["deviation_liters"] == 10.0
        created_ids["import_fuel_id"] = fl_list[0]["id"]

    @test("15.4 Бизнес-логика: Отказ от оплаты в импорте, откат ТО, увольнение водителя и валидация одометра")
    def _():
        h_admin = {"Authorization": f"Bearer {tokens['admin']}"}
        h_disp = {"Authorization": f"Bearer {tokens['dispatcher']}"}
        v_id = created_ids["import_vehicle_id"]
        d_id = created_ids["import_driver_id"]

        # 1) "Отказ от оплаты" must map to REFUSED, NOT PAID
        f_ref_xlsx = _make_xlsx("Штрафы", [
            ["гос.№ авто", "№ штрафа", "Статус"],
            ["992EA02", "267588239990002", "Отказ от оплаты"],
        ])
        r_ref_c = client.post(
            "/api/v1/import/fines/commit",
            files={"file": ("f_ref.xlsx", f_ref_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            headers=h_disp,
        )
        assert r_ref_c.status_code == 200 and r_ref_c.json()["created"] == 1
        ref_row = client.get("/api/v1/fines?query=267588239990002", headers=h_disp).json()[0]
        assert ref_row["status"] == "REFUSED", f"Expected REFUSED, got {ref_row['status']}"
        created_ids["extra_fine_ids"] = created_ids.get("extra_fine_ids", []) + [ref_row["id"]]

        # 2) IN_PROGRESS maintenance sets REPAIR; CANCELLED restores ACTIVE and lowers inflated mileage on delete
        r_m = client.post("/api/v1/maintenance", json={
            "vehicle_id": v_id,
            "request_date": str(date.today()),
            "mileage_at_service": 888888,
            "service_type": "REPAIR",
            "status": "IN_PROGRESS",
            "description": "Тест статус ремонта",
        }, headers=h_disp)
        assert r_m.status_code == 200
        m_id = r_m.json()["id"]
        assert client.get(f"/api/v1/vehicles/{v_id}", headers=h_disp).json()["status"] == "REPAIR"

        r_m_cancel = client.put(f"/api/v1/maintenance/{m_id}", json={"status": "CANCELLED"}, headers=h_disp)
        assert r_m_cancel.status_code == 200
        assert client.get(f"/api/v1/vehicles/{v_id}", headers=h_disp).json()["status"] == "ACTIVE"

        r_m_del = client.delete(f"/api/v1/maintenance/{m_id}", headers=h_admin)
        assert r_m_del.status_code == 200
        assert client.get(f"/api/v1/vehicles/{v_id}", headers=h_disp).json()["current_mileage"] < 888888

        # 3) Dismissing driver auto-deactivates active assignment
        r_dis = client.put(f"/api/v1/drivers/{d_id}", json={"status": "DISMISSED"}, headers=h_disp)
        assert r_dis.status_code == 200
        active_assigns = client.get(f"/api/v1/assignments?driver_id={d_id}&active_only=true", headers=h_disp).json()
        assert len(active_assigns) == 0

        # 4) Inverted waybill odometer rejected with 400
        r_bad_wb = client.post("/api/v1/waybills", json={
            "waybill_number": "ПЛ-BAD-ODO",
            "vehicle_id": v_id,
            "driver_id": d_id,
            "issue_date": str(date.today()),
            "start_odometer": 5000,
            "end_odometer": 3000,
        }, headers=h_disp)
        assert r_bad_wb.status_code == 400

  finally:
    # -------------------------------------------------------------
    # CLEANUP TEST DATA
    # -------------------------------------------------------------
    print("\n[ОЧИСТКА] Удаление тестовых записей...")
    if "admin" in tokens:
        h_admin = {"Authorization": f"Bearer {tokens['admin']}"}
        if "fuel_id" in created_ids:
            client.delete(f"/api/v1/fuel/{created_ids['fuel_id']}", headers=h_admin)
        if "maint_id" in created_ids:
            client.delete(f"/api/v1/maintenance/{created_ids['maint_id']}", headers=h_admin)
        if "fine_id" in created_ids:
            client.delete(f"/api/v1/fines/{created_ids['fine_id']}", headers=h_admin)
        for extra_fid in created_ids.get("extra_fine_ids", []):
            client.delete(f"/api/v1/fines/{extra_fid}", headers=h_admin)
        if "uploaded_filename" in created_ids:
            from app.core.config import settings as app_settings
            up_path = os.path.join(app_settings.UPLOAD_DIR, created_ids["uploaded_filename"])
            if os.path.exists(up_path):
                os.remove(up_path)
        if "waybill_id" in created_ids:
            client.delete(f"/api/v1/waybills/{created_ids['waybill_id']}", headers=h_admin)
        if "vehicle_id" in created_ids:
            client.delete(f"/api/v1/vehicles/{created_ids['vehicle_id']}", headers=h_admin)
        if "driver_id" in created_ids:
            client.delete(f"/api/v1/drivers/{created_ids['driver_id']}", headers=h_admin)
        if "import_fuel_id" in created_ids:
            client.delete(f"/api/v1/fuel/{created_ids['import_fuel_id']}", headers=h_admin)
        if "import_maint_id" in created_ids:
            client.delete(f"/api/v1/maintenance/{created_ids['import_maint_id']}", headers=h_admin)
        if "import_fine_id" in created_ids:
            client.delete(f"/api/v1/fines/{created_ids['import_fine_id']}", headers=h_admin)
        if "import_waybill_id" in created_ids:
            client.delete(f"/api/v1/waybills/{created_ids['import_waybill_id']}", headers=h_admin)
        if "import_vehicle_id" in created_ids:
            client.delete(f"/api/v1/vehicles/{created_ids['import_vehicle_id']}", headers=h_admin)
        if "import_driver_id" in created_ids:
            client.delete(f"/api/v1/drivers/{created_ids['import_driver_id']}", headers=h_admin)
        for b_name in created_ids.get("test_backups", []):
            from app.core.config import settings as app_settings
            b_path = os.path.join(app_settings.BACKUP_DIR, b_name)
            if os.path.exists(b_path):
                os.remove(b_path)
        print("  Тестовые записи успешно удалены.")

print("\n" + "=" * 70)
print(f"ИТОГ ТЕСТИРОВАНИЯ: УСПЕШНО: {passed} | ПРОВАЛЕНО: {failed}")
print("=" * 70)

if failed > 0:
    sys.exit(1)
