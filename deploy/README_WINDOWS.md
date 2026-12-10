# Быстрое развёртывание LocalLogistic на Windows (с GitHub в 1 клик)

Инструкция для пользователей и администраторов, которые скачивают проект с GitHub (`git clone` или ZIP-архив) на чистый компьютер под **Windows 10 / 11 (64-bit)**.

---

## Запуск «в 1 клик» на чистом ПК

Предварительно устанавливать Python, Node.js или настраивать окружение вручную **не требуется**.

1. Скачайте проект с GitHub:
   - через Git:
     ```bat
     git clone https://github.com/An474/TransportProg.git
     cd TransportProg
     ```
   - либо через кнопку **Code → Download ZIP** на GitHub и распакуйте архив в удобную папку (например, `C:\LocalLogistic`).
2. Запустите двойным кликом файл **`Запустить_Транспорт.bat`** в корне проекта.

При **первом запуске** система автоматически выполнит полную установку через [`deploy/install_windows.ps1`](install_windows.ps1):
- найдёт установленный Python (3.10–3.13) или **автоматически скачает и тихо установит** официальный Python 3.12 без прав администратора;
- создаст виртуальное окружение `backend\venv` и установит все пакеты из `backend\requirements.txt`;
- найдёт Node.js (≥ 20.19 / 22) или **автоматически скачает портативный Node.js 22 LTS** в `.tools\node` и соберёт веб-интерфейс (`frontend\dist`);
- создаст папки `Backups\`, `backend\data\uploads\` и файл `.env` с уникальным `SECRET_KEY`;
- сразу запустит сервер и откроет браузер на `http://localhost:8000`.

Все **последующие запуски** через `Запустить_Транспорт.bat` происходят мгновенно (меньше 1 секунды).

---

## Дополнительные возможности

- **Создать ярлык на Рабочем столе и перепроверить зависимости:**
  ```powershell
  powershell -ExecutionPolicy Bypass -File deploy\install_windows.ps1 -CreateShortcut -Launch
  ```
- **Полная переустановка окружения и пересборка интерфейса:**
  ```powershell
  powershell -ExecutionPolicy Bypass -File deploy\install_windows.ps1 -Force
  ```
- **Обновление через Git на Windows (с авто-бэкапом БД перед обновлением):**
  ```powershell
  powershell -ExecutionPolicy Bypass -File deploy\update_windows.ps1
  ```
- **Учётные записи по умолчанию (смените пароли после первого входа):**
  - Администратор: `admin` / `admin123`
  - Диспетчер: `dispatcher` / `disp123`
  - Руководитель: `viewer` / `view123`
