# Развертывание LocalLogistic на чистом сервере Ubuntu

Руководство для быстрого развертывания системы на чистой виртуальной машине **Ubuntu 20.04 / 22.04 / 24.04 LTS** с автоматической установкой всех зависимостей (Python, Node.js, системные библиотеки, Nginx / Docker).

> 📄 **Готовая PDF-версия руководства** для передачи команде развёртывания: [docs/РУКОВОДСТВО_ПО_РАЗВЕРТЫВАНИЮ.pdf](../docs/РУКОВОДСТВО_ПО_РАЗВЕРТЫВАНИЮ.pdf) (пересобирается командой `python scripts/build_deploy_pdf.py`).

---

## 1. Минимальные требования к виртуальной машине

- **ОС:** Ubuntu 20.04 / 22.04 / 24.04 (64-bit)
- **CPU:** 1–2 vCPU
- **RAM:** 2 ГБ (минимум 1 ГБ; при 1 ГБ желательно наличие swap 1–2 ГБ на время сборки фронтенда `npm run build`)
- **Диск:** от 10 ГБ свободного места
- **Сеть:** доступ в интернет на время установки (для `apt`, `pip`, `npm`) и открытый порт `80` (или `8000`)

---

## 2. Способ 1 (рекомендуемый): Установка напрямую в Ubuntu (`systemd` + `Nginx`)

Этот способ автоматически устанавливает `python3`, `venv`, `Node.js 22`, `nginx`, собирает фронтенд, настраивает службу автозапуска `locallogistic.service` и проксирует порт `80`.

```bash
# 1. На чистом сервере скачайте проект (пример в /opt/locallogistic)
sudo apt-get update && sudo apt-get install -y git
sudo git clone <URL_вашего_репозитория> /opt/locallogistic
cd /opt/locallogistic

# 2. Запустите автоматическую установку
sudo bash deploy/install_ubuntu.sh
```

Дополнительные опции установщика:
- С привязкой домена (нужно, если планируете подключить HTTPS):
  ```bash
  sudo bash deploy/install_ubuntu.sh --domain fleet.company.kz
  ```
- Без Nginx (доступ напрямую на порту `8000`):
  ```bash
  sudo bash deploy/install_ubuntu.sh --no-nginx --port 8000
  ```
- Другой часовой пояс (по умолчанию `Asia/Almaty`, влияет на ночной авто-бэкап в `00:00`):
  ```bash
  sudo bash deploy/install_ubuntu.sh --tz Asia/Almaty
  ```

После завершения скрипт сам проверит `http://127.0.0.1:8000/api/v1/health` и выведет готовый адрес сайта.

---

## 3. Способ 2: Автоматическая установка через Docker Compose

Если удобнее запускать приложение в изолированном контейнере:

```bash
sudo apt-get update && sudo apt-get install -y git
sudo git clone <URL_вашего_репозитория> /opt/locallogistic
cd /opt/locallogistic

sudo bash deploy/install_docker_ubuntu.sh
```

Скрипт сам установит Docker Engine + Docker Compose plugin (если их ещё нет), создаст `.env`, примонтирует постоянные тома `./backend/data` и `./Backups`, соберёт контейнер и запустит его на порту `8000`.

---

## 4. Перенос базы данных и файлов с текущего компьютера на сервер

База данных, загруженные сканы и бэкапы не хранятся в Git (`.gitignore`). Перенести накопленные данные можно двумя способами:

### Вариант А — через веб-интерфейс (самый простой)
1. На старом ПК зайдите в раздел **Резервные копии** и скачайте свежий `.zip`-архив (он включает `transport.db` и все сканы из `uploads/`).
2. Откройте новый сервер в браузере, войдите под `admin`, перейдите в **Резервные копии → Загрузить и восстановить** и выберите скачанный `.zip`.

### Вариант Б — копированием файлов по SSH (`scp`)
```bash
scp backend/data/transport.db root@<IP_сервера>:/opt/locallogistic/backend/data/
scp -r backend/data/uploads root@<IP_сервера>:/opt/locallogistic/backend/data/
```
После копирования перезапустите сервис и исправьте владельца файлов:
```bash
sudo chown -R locallogistic:locallogistic /opt/locallogistic/backend/data
sudo systemctl restart locallogistic
```

---

## 5. Важные настройки после первого входа

1. **Смените стандартные пароли** для `admin` (`admin123`), `dispatcher` (`disp123`) и `viewer` (`view123`) в разделе **Пользователи**.
2. **Включите HTTPS (если есть домен):**
   ```bash
   sudo apt-get install -y certbot python3-certbot-nginx
   sudo certbot --nginx -d fleet.company.kz
   ```
3. **Если используете SQLite:** оставляйте `--workers 1` (как настроено в скриптах). Если нагрузка вырастет до десятков одновременных пользователей, можно переключиться на PostgreSQL через `DATABASE_URL` в `.env`.

---

## 6. Система обновлений и автоматический откат

После развёртывания сервер получает обновления из **GitHub Releases** (поддерживаются как публичные, так и приватные репозитории).

### Настройка доступа к приватному репозиторию GitHub
1. В GitHub откройте **Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token**.
2. Выберите репозиторий `TransportProg` и выдайте минимальные права: **Contents → Read-only**.
3. Добавьте токен в `/opt/locallogistic/.env` и перезапустите сервис:
   ```bash
   echo "GITHUB_TOKEN=github_pat_ВАШ_ТОКЕН" | sudo tee -a /opt/locallogistic/.env
   sudo systemctl restart locallogistic
   ```

### Как выпустить новое обновление (со стороны разработчика)
Достаточно поставить тег версии и отправить его на GitHub:
```bash
git tag v1.0.1 && git push origin v1.0.1
```
**GitHub Actions** (`.github/workflows/release.yml`) автоматически:
- прогонит автотесты бэкенда (`test_full_suite.py`);
- соберёт интерфейс (`npm run build`);
- упакует `update.zip` и `SHA256SUMS.txt` и опубликует новый релиз на GitHub.

### Как происходит обновление на сервере
- При выходе новой версии в боковом меню администратора появляется уведомление **«Доступна v...»**.
- В разделе **Резервные копии → Обновление программы** доступны:
  1. **Обновление в 1 клик** — проверка `SHA-256`, синтаксическая проверка `py_compile`, бэкап БД (`pre_update_transport_*.zip`), снимок кода для отката (`rollback_v*.zip`), установка зависимостей `requirements.txt` и **автоматический перезапуск systemd** (~2 сек).
  2. **Ночное автообновление** — опциональный переключатель с выбором часа запуска.
  3. **Оффлайн-обновление из файла** — загрузка готового `update.zip` вручную (если сервер изолирован от интернета).
  4. **Откат версии (Rollback)** — возврат кода к одной из 3 последних версий в 1 клик.

---

## 7. Повседневное управление и обновление вручную

- **Обновить сервер вручную через Git:**
  ```bash
  cd /opt/locallogistic
  sudo bash deploy/update_ubuntu.sh
  ```
- **Посмотреть статус и логи сервиса:**
  ```bash
  sudo systemctl status locallogistic
  sudo journalctl -u locallogistic -n 100 -f
  ```
- **Перезапустить сервис:**
  ```bash
  sudo systemctl restart locallogistic
  ```
- **Где лежат данные и бэкапы:**
  - Конфигурация: `/opt/locallogistic/.env`
  - База данных и сканы: `/opt/locallogistic/backend/data/`
  - Резервные копии: `/opt/locallogistic/Backups/`
