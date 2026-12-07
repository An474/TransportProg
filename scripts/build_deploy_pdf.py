"""
Generates a complete Russian server deployment & administration guide in PDF format:
  docs/РУКОВОДСТВО_ПО_РАЗВЕРТЫВАНИЮ.pdf

Uses headless Microsoft Edge / Chrome / Chromium (--print-to-pdf) with pure stdlib.
Run:
  python scripts/build_deploy_pdf.py
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path


def find_browser_executable() -> str:
    candidates = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        "/usr/bin/google-chrome",
        "/usr/bin/chromium",
        "/usr/bin/chromium-browser",
        "/usr/bin/microsoft-edge",
    ]
    for path in candidates:
        if os.path.isfile(path):
            return path
    for cmd in ("msedge", "microsoft-edge", "google-chrome", "chromium", "chromium-browser"):
        resolved = shutil.which(cmd)
        if resolved:
            return resolved
    raise FileNotFoundError(
        "Не найден браузер Edge/Chrome/Chromium для генерации PDF. "
        "Установите Microsoft Edge или Google Chrome."
    )


def build_html(version: str = "1.0.0") -> str:
    generated_date = datetime.now().strftime("%d.%m.%Y")
    return f"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="UTF-8" />
<title>Руководство по развёртыванию и администрированию — LocalLogistic</title>
<style>
  @page {{
    size: A4 portrait;
    margin: 12mm 13mm 13.5mm 13mm;
    @bottom-left {{
      content: "LocalLogistic • Руководство системного администратора (v{version})";
      font-family: 'Segoe UI', Arial, sans-serif;
      font-size: 8pt;
      color: #64748b;
    }}
    @bottom-right {{
      content: "Стр. " counter(page);
      font-family: 'Segoe UI', Arial, sans-serif;
      font-size: 8.5pt;
      font-weight: 600;
      color: #475569;
    }}
  }}

  @page :first {{
    margin: 0;
    @bottom-left {{ content: none; }}
    @bottom-right {{ content: none; }}
  }}

  * {{
    box-sizing: border-box;
  }}

  body {{
    font-family: 'Segoe UI', -apple-system, BlinkMacSystemFont, Roboto, Arial, sans-serif;
    color: #1e293b;
    font-size: 9.3pt;
    line-height: 1.42;
    margin: 0;
    padding: 0;
    background: #ffffff;
  }}

  /* ---------- COVER PAGE ---------- */
  .cover-page {{
    width: 210mm;
    height: 296.5mm;
    padding: 26mm 22mm 20mm 22mm;
    background: linear-gradient(155deg, #0b1f3a 0%, #102e56 55%, #16487a 100%);
    color: #f8fafc;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    page-break-after: always;
    overflow: hidden;
  }}

  .cover-top-badge {{
    display: inline-block;
    background: rgba(56, 189, 248, 0.16);
    border: 1px solid rgba(56, 189, 248, 0.45);
    color: #7dd3fc;
    font-size: 9pt;
    font-weight: 600;
    letter-spacing: 0.8px;
    text-transform: uppercase;
    padding: 6px 14px;
    border-radius: 999px;
  }}

  .cover-hero {{
    margin-top: 14mm;
  }}

  .cover-kicker {{
    font-size: 11.5pt;
    color: #93c5fd;
    font-weight: 600;
    margin-bottom: 10px;
    letter-spacing: 0.4px;
  }}

  .cover-title {{
    font-size: 27pt;
    font-weight: 800;
    line-height: 1.15;
    margin: 0 0 14px 0;
    color: #ffffff;
    letter-spacing: -0.4px;
  }}

  .cover-subtitle {{
    font-size: 12.5pt;
    line-height: 1.5;
    color: #cbd5e1;
    max-width: 155mm;
    margin: 0 0 18mm 0;
  }}

  .cover-grid {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 10px;
    margin-bottom: 14mm;
  }}

  .cover-card {{
    background: rgba(255, 255, 255, 0.08);
    border: 1px solid rgba(255, 255, 255, 0.16);
    border-radius: 8px;
    padding: 11px 14px;
  }}

  .cover-card-label {{
    font-size: 8pt;
    text-transform: uppercase;
    letter-spacing: 0.6px;
    color: #93c5fd;
    margin-bottom: 4px;
    font-weight: 600;
  }}

  .cover-card-value {{
    font-size: 10.2pt;
    font-weight: 600;
    color: #ffffff;
  }}

  .cover-toc {{
    background: rgba(15, 23, 42, 0.45);
    border: 1px solid rgba(148, 163, 184, 0.25);
    border-radius: 8px;
    padding: 13px 16px;
  }}

  .cover-toc-title {{
    font-size: 9.5pt;
    font-weight: 700;
    color: #e2e8f0;
    text-transform: uppercase;
    letter-spacing: 0.5px;
    margin-bottom: 8px;
  }}

  .cover-toc-list {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 5px 14px;
    font-size: 9.2pt;
    color: #cbd5e1;
    margin: 0;
    padding: 0;
    list-style: none;
  }}

  .cover-footer {{
    border-top: 1px solid rgba(255, 255, 255, 0.18);
    padding-top: 10px;
    display: flex;
    justify-content: space-between;
    font-size: 8.8pt;
    color: #94a3b8;
  }}

  /* ---------- SECTIONS & HEADINGS ---------- */
  h1.sec-title {{
    font-size: 14.5pt;
    font-weight: 800;
    color: #0f274a;
    margin: 0 0 8px 0;
    padding-bottom: 5px;
    border-bottom: 2.5px solid #1677ff;
    display: flex;
    align-items: center;
    gap: 9px;
    break-after: avoid;
    page-break-after: avoid;
  }}

  .sec-num {{
    display: inline-flex;
    align-items: center;
    justify-content: center;
    background: #1677ff;
    color: #ffffff;
    font-size: 10pt;
    font-weight: 700;
    width: 22px;
    height: 22px;
    border-radius: 5px;
    flex-shrink: 0;
  }}

  h2 {{
    font-size: 11pt;
    font-weight: 700;
    color: #0f274a;
    margin: 10px 0 5px 0;
    break-after: avoid;
    page-break-after: avoid;
  }}

  h3 {{
    font-size: 9.8pt;
    font-weight: 700;
    color: #1e3a5f;
    margin: 8px 0 4px 0;
    break-after: avoid;
    page-break-after: avoid;
  }}

  p {{
    margin: 0 0 6px 0;
  }}

  ul, ol {{
    margin: 3px 0 7px 0;
    padding-left: 17px;
  }}

  li {{
    margin-bottom: 2.5px;
  }}

  .section-break {{
    page-break-before: always;
    break-before: page;
  }}

  /* ---------- CODE & TERMINAL BLOCKS ---------- */
  code {{
    font-family: 'Consolas', 'Courier New', monospace;
    font-size: 8.8pt;
    background: #f1f5f9;
    color: #0f172a;
    padding: 1px 4px;
    border-radius: 3px;
    border: 1px solid #e2e8f0;
  }}

  .code-wrap {{
    margin: 6px 0 10px 0;
    border-radius: 7px;
    overflow: hidden;
    border: 1px solid #1e293b;
    break-inside: avoid;
    page-break-inside: avoid;
  }}

  .code-header {{
    background: #1e293b;
    color: #94a3b8;
    font-family: 'Consolas', monospace;
    font-size: 8pt;
    padding: 4px 10px;
    display: flex;
    justify-content: space-between;
  }}

  pre {{
    margin: 0;
    padding: 9px 11px;
    background: #0f172a;
    color: #e2e8f0;
    font-family: 'Consolas', 'Courier New', monospace;
    font-size: 8.5pt;
    line-height: 1.42;
    white-space: pre-wrap;
    word-break: break-word;
  }}

  /* ---------- TABLES ---------- */
  table {{
    width: 100%;
    border-collapse: collapse;
    margin: 5px 0 9px 0;
    font-size: 8.5pt;
    table-layout: fixed;
  }}

  thead th {{
    background: #0f274a;
    color: #ffffff;
    text-align: left;
    font-weight: 600;
    padding: 5px 7px;
    border: 1px solid #0f274a;
  }}

  tbody td {{
    padding: 4.2px 7px;
    border: 1px solid #cbd5e1;
    vertical-align: top;
    word-wrap: break-word;
  }}

  tbody tr:nth-child(even) {{
    background: #f8fafc;
  }}

  tr {{
    break-inside: avoid;
    page-break-inside: avoid;
  }}

  /* ---------- CALLOUTS ---------- */
  .callout {{
    border-radius: 7px;
    padding: 9px 12px;
    margin: 8px 0 10px 0;
    border-left: 4px solid #1677ff;
    background: #eff6ff;
    break-inside: avoid;
    page-break-inside: avoid;
  }}

  .callout-warn {{
    border-left-color: #d97706;
    background: #fffbeb;
  }}

  .callout-danger {{
    border-left-color: #dc2626;
    background: #fef2f2;
  }}

  .callout-ok {{
    border-left-color: #16a34a;
    background: #f0fdf4;
  }}

  .callout-title {{
    font-weight: 700;
    font-size: 9.4pt;
    margin-bottom: 3px;
    color: #0f172a;
  }}

  /* ---------- BADGES & CARDS ---------- */
  .badge {{
    display: inline-block;
    font-size: 8pt;
    font-weight: 700;
    padding: 1px 6px;
    border-radius: 4px;
    background: #dbeafe;
    color: #1d4ed8;
  }}

  .badge-green {{
    background: #dcfce7;
    color: #15803d;
  }}

  .badge-amber {{
    background: #fef3c7;
    color: #b45309;
  }}

  .badge-red {{
    background: #fee2e2;
    color: #b91c1c;
  }}

  .diagram-box {{
    border: 1px solid #cbd5e1;
    border-radius: 8px;
    padding: 10px;
    background: #f8fafc;
    margin: 8px 0 11px 0;
    text-align: center;
    break-inside: avoid;
    page-break-inside: avoid;
  }}

  .diagram-caption {{
    font-size: 8.3pt;
    color: #475569;
    margin-top: 5px;
    font-weight: 600;
  }}

  .two-col {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 10px;
    margin: 6px 0 10px 0;
  }}

  .mini-card {{
    border: 1px solid #cbd5e1;
    border-radius: 7px;
    padding: 9px 11px;
    background: #ffffff;
    break-inside: avoid;
    page-break-inside: avoid;
  }}

  .mini-card pre {{
    font-size: 7.7pt;
    padding: 7px 9px;
  }}

  .mini-card-title {{
    font-weight: 700;
    color: #0f274a;
    margin-bottom: 4px;
    font-size: 9.6pt;
  }}

  .checklist {{
    list-style: none;
    padding-left: 2px;
  }}

  .checklist li {{
    padding: 3px 0;
  }}

  .chk {{
    display: inline-block;
    width: 12px;
    height: 12px;
    border: 1.5px solid #1677ff;
    border-radius: 2.5px;
    margin-right: 7px;
    vertical-align: -1.5px;
  }}
</style>
</head>
<body>

<!-- ==================== ТИТУЛЬНАЯ СТРАНИЦА ==================== -->
<div class="cover-page">
  <div>
    <div class="cover-top-badge">Документация по развёртыванию • Production Ready</div>
    <div class="cover-hero">
      <div class="cover-kicker">Информационная система транспортного отдела (LocalLogistic)</div>
      <h1 class="cover-title">Руководство по развёртыванию на сервере Ubuntu, обновлению и обслуживанию</h1>
      <p class="cover-subtitle">
        Полная пошаговая инструкция для системных администраторов и DevOps-инженеров по запуску
        системы на чистой виртуальной машине Ubuntu с нуля, настройке HTTPS, переносу базы данных,
        подключению автообновлений из приватного GitHub и безопасному откату версий.
      </p>
    </div>

    <div class="cover-grid">
      <div class="cover-card">
        <div class="cover-card-label">Целевая ОС</div>
        <div class="cover-card-value">Ubuntu 20.04 / 22.04 / 24.04 LTS (64-bit)</div>
      </div>
      <div class="cover-card">
        <div class="cover-card-label">Технологический стек</div>
        <div class="cover-card-value">FastAPI + SQLite WAL / PostgreSQL + React 19</div>
      </div>
      <div class="cover-card">
        <div class="cover-card-label">Варианты запуска</div>
        <div class="cover-card-value">systemd + Nginx (рекомендуемый) или Docker</div>
      </div>
      <div class="cover-card">
        <div class="cover-card-label">Версия системы / Дата</div>
        <div class="cover-card-value">v{version} • {generated_date}</div>
      </div>
    </div>

    <div class="cover-toc">
      <div class="cover-toc-title">Содержание руководства</div>
      <ul class="cover-toc-list">
        <li>1. Архитектура, требования и структура файлов</li>
        <li>2. Способ 1: Автоустановка в Ubuntu (systemd + Nginx)</li>
        <li>3. Способ 2: Автоустановка через Docker Compose</li>
        <li>4. Конфигурация (.env), HTTPS, UFW и PostgreSQL</li>
        <li>5. Перенос данных с ПК и резервное копирование</li>
        <li>6. Система обновлений GitHub и откат (Rollback)</li>
        <li>7. Обслуживание, диагностика и чек-лист приёмки</li>
      </ul>
    </div>
  </div>

  <div class="cover-footer">
    <span>Репозиторий: An474/TransportProg</span>
    <span>Для внутренней передачи команде развёртывания</span>
  </div>
</div>

<!-- ==================== РАЗДЕЛ 1 ==================== -->
<h1 class="sec-title"><span class="sec-num">1</span> Архитектура системы и требования к серверу</h1>

<p>
  <strong>LocalLogistic</strong> представляет собой монолитное веб-приложение:
  серверная часть (API на базе FastAPI) одновременно обслуживает REST API с префиксом
  <code>/api/v1</code> и раздаёт статическую production-сборку интерфейса (<code>frontend/dist</code>).
  Такая схема упрощает развёртывание — на сервере работает один порт и одна служба.
</p>

<div class="diagram-box">
  <svg viewBox="0 0 760 205" width="100%" height="auto" xmlns="http://www.w3.org/2000/svg" style="font-family: 'Segoe UI', Arial, sans-serif;">
    <defs>
      <marker id="arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
        <path d="M 0 1 L 10 5 L 0 9 z" fill="#334155"/>
      </marker>
    </defs>
    <!-- Users -->
    <rect x="10" y="55" width="128" height="82" rx="8" fill="#eff6ff" stroke="#2563eb" stroke-width="1.6"/>
    <text x="74" y="83" text-anchor="middle" font-size="12" font-weight="700" fill="#1e3a8a">Пользователи</text>
    <text x="74" y="102" text-anchor="middle" font-size="10" fill="#334155">Браузеры (Офис / VPN)</text>
    <text x="74" y="118" text-anchor="middle" font-size="9.5" fill="#475569">HTTP :80 / HTTPS :443</text>

    <line x1="138" y1="96" x2="178" y2="96" stroke="#334155" stroke-width="1.8" marker-end="url(#arrow)"/>

    <!-- Nginx -->
    <rect x="182" y="45" width="142" height="102" rx="8" fill="#f0fdf4" stroke="#16a34a" stroke-width="1.6"/>
    <text x="253" y="72" text-anchor="middle" font-size="12" font-weight="700" fill="#14532d">Nginx Proxy</text>
    <text x="253" y="90" text-anchor="middle" font-size="10" fill="#334155">SSL / TLS (Certbot)</text>
    <text x="253" y="107" text-anchor="middle" font-size="9.5" fill="#475569">max_body_size: 210M</text>
    <text x="253" y="123" text-anchor="middle" font-size="9.5" fill="#475569">timeout: 180s</text>

    <line x1="324" y1="96" x2="364" y2="96" stroke="#334155" stroke-width="1.8" marker-end="url(#arrow)"/>

    <!-- Uvicorn -->
    <rect x="368" y="34" width="176" height="124" rx="8" fill="#ffffff" stroke="#0f274a" stroke-width="2"/>
    <text x="456" y="59" text-anchor="middle" font-size="12" font-weight="700" fill="#0f274a">Uvicorn / FastAPI</text>
    <text x="456" y="77" text-anchor="middle" font-size="10" fill="#334155">127.0.0.1:8000 (--workers 1)</text>
    <rect x="382" y="88" width="148" height="24" rx="4" fill="#f1f5f9" stroke="#cbd5e1"/>
    <text x="456" y="104" text-anchor="middle" font-size="9.5" fill="#1e293b">API /api/v1 + SPA dist</text>
    <rect x="382" y="119" width="148" height="26" rx="4" fill="#fef3c7" stroke="#f59e0b"/>
    <text x="456" y="136" text-anchor="middle" font-size="9.3" font-weight="600" fill="#92400e">APScheduler (00:00 / 6ч)</text>

    <!-- Arrows to storage & external -->
    <line x1="544" y1="62" x2="584" y2="42" stroke="#334155" stroke-width="1.6" marker-end="url(#arrow)"/>
    <line x1="544" y1="96" x2="584" y2="96" stroke="#334155" stroke-width="1.6" marker-end="url(#arrow)"/>
    <line x1="544" y1="130" x2="584" y2="152" stroke="#334155" stroke-width="1.6" marker-end="url(#arrow)"/>

    <!-- DB -->
    <rect x="588" y="12" width="160" height="52" rx="7" fill="#eff6ff" stroke="#1d4ed8" stroke-width="1.4"/>
    <text x="668" y="33" text-anchor="middle" font-size="10.8" font-weight="700" fill="#1e3a8a">База и сканы</text>
    <text x="668" y="50" text-anchor="middle" font-size="9" fill="#334155">data/transport.db + uploads/</text>

    <!-- Backups -->
    <rect x="588" y="72" width="160" height="50" rx="7" fill="#faf5ff" stroke="#7e22ce" stroke-width="1.4"/>
    <text x="668" y="93" text-anchor="middle" font-size="10.8" font-weight="700" fill="#581c87">Backups/ и Откаты</text>
    <text x="668" y="109" text-anchor="middle" font-size="9" fill="#334155">.zip архивы + Google Диск</text>

    <!-- GitHub -->
    <rect x="588" y="130" width="160" height="54" rx="7" fill="#f1f5f9" stroke="#475569" stroke-width="1.4"/>
    <text x="668" y="151" text-anchor="middle" font-size="10.8" font-weight="700" fill="#0f172a">GitHub Releases</text>
    <text x="668" y="167" text-anchor="middle" font-size="9" fill="#334155">update.zip + SHA256SUMS.txt</text>
  </svg>
  <div class="diagram-caption">Рис. 1. Топология серверного развёртывания LocalLogistic на базе Ubuntu</div>
</div>

<h2>1.1. Минимальные и рекомендуемые требования к ВМ</h2>
<table>
  <thead>
    <tr>
      <th style="width: 24%;">Параметр</th>
      <th style="width: 36%;">Минимум</th>
      <th style="width: 40%;">Рекомендуется</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td><strong>Операционная система</strong></td>
      <td>Ubuntu 20.04 / 22.04 / 24.04 LTS (amd64/arm64)</td>
      <td>Ubuntu 24.04 LTS (чистый образ с <code>sudo</code>)</td>
    </tr>
    <tr>
      <td><strong>Процессор (vCPU)</strong></td>
      <td>1 vCPU</td>
      <td>2 vCPU</td>
    </tr>
    <tr>
      <td><strong>Оперативная память</strong></td>
      <td>1 ГБ RAM + 2 ГБ swap (для <code>npm run build</code>)</td>
      <td>2–4 ГБ RAM</td>
    </tr>
    <tr>
      <td><strong>Дисковое пространство</strong></td>
      <td>10 ГБ свободного места</td>
      <td>20+ ГБ SSD (с запасом под архивы <code>Backups/</code> и сканы)</td>
    </tr>
    <tr>
      <td><strong>Сеть и порты</strong></td>
      <td>Входящий TCP <code>80</code> (или <code>8000</code>), SSH <code>22</code></td>
      <td>TCP <code>80</code> + <code>443</code> (HTTPS), исходящий HTTPS на <code>github.com</code></td>
    </tr>
  </tbody>
</table>

<h2>1.2. Ключевые файлы и директории проекта на сервере</h2>
<table>
  <thead>
    <tr>
      <th style="width: 34%;">Путь относительно корня проекта</th>
      <th style="width: 66%;">Назначение</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td><code>deploy/install_ubuntu.sh</code></td>
      <td>Автоматическая установка зависимостей, сборки фронтенда, systemd-сервиса и Nginx</td>
    </tr>
    <tr>
      <td><code>deploy/update_ubuntu.sh</code></td>
      <td>Ручное обновление сервера по SSH из Git (с предварительным бэкапом БД)</td>
    </tr>
    <tr>
      <td><code>deploy/install_docker_ubuntu.sh</code></td>
      <td>Автоустановка Docker Engine + Docker Compose plugin и запуск контейнера</td>
    </tr>
    <tr>
      <td><code>.env</code> / <code>.env.example</code></td>
      <td>Переменные окружения сервера: секретный ключ, токен GitHub, порт, часовой пояс, БД</td>
    </tr>
    <tr>
      <td><code>backend/data/transport.db</code></td>
      <td>Основная база данных SQLite (режим WAL); здесь же лежат <code>settings.json</code> и <code>update_state.json</code></td>
    </tr>
    <tr>
      <td><code>backend/data/uploads/</code></td>
      <td>Загруженные пользователями сканы документов, договоров и квитанций</td>
    </tr>
    <tr>
      <td><code>Backups/</code></td>
      <td>Ежедневные <code>.zip</code>-копии (в 00:00) и страховочные <code>pre_restore_*</code> / <code>pre_update_*</code></td>
    </tr>
    <tr>
      <td><code>backend/data/updates/rollbacks/</code></td>
      <td>До 3 последних снимков кода и фронтенда (<code>rollback_v*.zip</code>) для мгновенного отката</td>
    </tr>
  </tbody>
</table>

<!-- ==================== РАЗДЕЛ 2 ==================== -->
<div class="section-break"></div>
<h1 class="sec-title"><span class="sec-num">2</span> Способ 1 (рекомендуемый): Автоустановка на Ubuntu (systemd + Nginx)</h1>

<p>
  Этот способ подходит для 95% инсталляций. Скрипт <code>deploy/install_ubuntu.sh</code> спроектирован
  для чистой машины без установленных Python venv, Node.js и Nginx — он сам доустановит всё необходимое.
</p>

<h2>2.1. Запуск установки на чистой виртуальной машине</h2>
<div class="code-wrap">
  <div class="code-header"><span>bash • Подключение к серверу и запуск автоустановщика</span><span>root / sudo</span></div>
  <pre>sudo apt-get update && sudo apt-get install -y git
sudo git clone https://github.com/An474/TransportProg.git /opt/locallogistic
cd /opt/locallogistic
sudo bash deploy/install_ubuntu.sh</pre>
</div>

<div class="callout callout-warn">
  <div class="callout-title">Если репозиторий приватный:</div>
  При <code>git clone</code> на приватный репозиторий GitHub попросит логин и Personal Access Token (PAT) с правом чтения <code>Contents</code>
  (либо используйте Deploy Key SSH). Если исходники переданы архивом — распакуйте их в <code>/opt/locallogistic</code> и выполните
  <code>sudo bash deploy/install_ubuntu.sh</code>.
</div>

<h2>2.2. Что автоматически делает скрипт установки (7 шагов)</h2>
<ol>
  <li><strong>Системные пакеты:</strong> ставит <code>ca-certificates curl gnupg git build-essential python3 python3-venv python3-pip python3-dev libffi-dev sqlite3 tzdata</code> и <code>nginx</code>.</li>
  <li><strong>Часовой пояс:</strong> задаёт <code>Asia/Almaty</code> (или указанный через <code>--tz</code>), чтобы ночные авто-бэкапы и автообновления срабатывали по местному времени.</li>
  <li><strong>Node.js 22 LTS:</strong> проверяет установленный Node.js и при необходимости автоматически подключает репозиторий NodeSource и устанавливает Node.js 22 + npm.</li>
  <li><strong>Пользователь и файл <code>.env</code>:</strong> создаёт системного пользователя <code>locallogistic</code> (если проект в <code>/home/&lt;user&gt;</code> — использует владельца папки, чтобы избежать ошибки прав systemd), копирует <code>.env.example</code> → <code>.env</code>, генерирует 64-символьный <code>SECRET_KEY</code> и выставляет права <code>600</code>.</li>
  <li><strong>Python и Frontend:</strong> создаёт <code>backend/venv</code>, ставит пакеты из <code>backend/requirements.txt</code>, затем в <code>frontend/</code> выполняет <code>npm ci && npm run build</code>.</li>
  <li><strong>Служба автозапуска:</strong> регистрирует <code>/etc/systemd/system/locallogistic.service</code> с авторестартом (<code>Restart=always</code>, <code>RestartSec=2</code>) и одним воркером (<code>--workers 1</code>).</li>
  <li><strong>Nginx и проверка здоровья:</strong> настраивает проксирование порта <code>80</code> на <code>127.0.0.1:8000</code> с лимитом загрузки <code>210M</code>, добавляет правила в активный UFW и проверяет <code>http://127.0.0.1:8000/api/v1/health</code>.</li>
</ol>

<h2>2.3. Параметры командной строки установщика</h2>
<table>
  <thead>
    <tr>
      <th style="width: 28%;">Флаг</th>
      <th style="width: 22%;">По умолчанию</th>
      <th style="width: 50%;">Назначение и пример использования</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td><code>--domain &lt;домен&gt;</code></td>
      <td><code>_</code> (любой)</td>
      <td>Задаёт <code>server_name</code> в Nginx: <code>sudo bash deploy/install_ubuntu.sh --domain fleet.company.kz</code></td>
    </tr>
    <tr>
      <td><code>--port &lt;порт&gt;</code></td>
      <td><code>8000</code></td>
      <td>Внутренний порт uvicorn (или внешний порт при <code>--no-nginx</code>)</td>
    </tr>
    <tr>
      <td><code>--no-nginx</code></td>
      <td>выключен</td>
      <td>Не ставить Nginx; открыть uvicorn напрямую на <code>0.0.0.0:&lt;port&gt;</code></td>
    </tr>
    <tr>
      <td><code>--tz &lt;часовой пояс&gt;</code></td>
      <td><code>Asia/Almaty</code></td>
      <td>Часовой пояс ОС и сервиса (например, <code>Asia/Aqtau</code> или <code>Europe/Moscow</code>)</td>
    </tr>
    <tr>
      <td><code>--user &lt;имя&gt;</code></td>
      <td>автовыбор</td>
      <td>Явно задать системного пользователя, от которого запускается служба</td>
    </tr>
    <tr>
      <td><code>--service-name &lt;имя&gt;</code></td>
      <td><code>locallogistic</code></td>
      <td>Имя systemd-сервиса и конфигурации Nginx (удобно для нескольких инстансов)</td>
    </tr>
  </tbody>
</table>

<h2>2.4. Быстрая проверка после установки</h2>
<div class="code-wrap">
  <div class="code-header"><span>bash • Проверка сервиса и API</span><span>Ubuntu</span></div>
  <pre>sudo systemctl status locallogistic --no-pager
curl -s http://127.0.0.1/api/v1/health
# Ожидаемый ответ: {{"status":"ok","version":"1.0.0","database":"sqlite"}}</pre>
</div>

<!-- ==================== РАЗДЕЛ 3 ==================== -->
<div class="section-break"></div>
<h1 class="sec-title"><span class="sec-num">3</span> Способ 2: Автоустановка через Docker Compose</h1>

<p>
  Если на сервере требуется изоляция в контейнере или уже работает несколько приложений с разными версиями
  Node.js/Python, используйте полностью автоматизированный сценарий Docker Compose.
</p>

<h2>3.1. Автоматический запуск в 1 команду</h2>
<div class="code-wrap">
  <div class="code-header"><span>bash • Установка Docker и запуск контейнера</span><span>Ubuntu</span></div>
  <pre>sudo apt-get update && sudo apt-get install -y git
sudo git clone https://github.com/An474/TransportProg.git /opt/locallogistic
cd /opt/locallogistic
sudo bash deploy/install_docker_ubuntu.sh</pre>
</div>

<p>Что делает <code>deploy/install_docker_ubuntu.sh</code>:</p>
<ul>
  <li>Если Docker не установлен — добавляет официальный репозиторий Docker (<code>download.docker.com</code>) и устанавливает <code>docker-ce</code>, <code>containerd.io</code> и <code>docker-compose-plugin</code>.</li>
  <li>Создаёт каталоги <code>backend/data/uploads</code> и <code>Backups</code>, формирует <code>.env</code> с уникальным <code>SECRET_KEY</code> и правами <code>600</code>.</li>
  <li>Собирает двухэтапный образ (<span class="badge">node:22-bookworm-slim</span> для сборки React + <span class="badge">python:3.12-slim</span> для бэкенда) и запускает сервис <code>docker compose up -d --build</code>.</li>
  <li>Дожидается положительного ответа <code>/api/v1/health</code> на порту <code>APP_PORT</code> (по умолчанию <code>8000</code>).</li>
</ul>

<h2>3.2. Постоянные тома (Volumes) и управление контейнером</h2>
<div class="two-col">
  <div class="mini-card">
    <div class="mini-card-title">Монтируемые данные (сохраняются при пересборке)</div>
    <ul>
      <li><code>./backend/data:/app/backend/data</code> — база <code>transport.db</code>, <code>uploads/</code>, <code>settings.json</code> и снимки отката.</li>
      <li><code>./Backups:/app/Backups</code> — папка для всех локальных <code>.zip</code>-бэкапов.</li>
    </ul>
  </div>
  <div class="mini-card">
    <div class="mini-card-title">Основные команды Docker Compose</div>
    <ul>
      <li>Логи: <code>docker compose logs -f</code></li>
      <li>Перезапуск: <code>docker compose restart</code></li>
      <li>Остановка: <code>docker compose down</code></li>
      <li>Пересборка: <code>docker compose up -d --build</code></li>
    </ul>
  </div>
</div>

<div class="callout callout-ok">
  <div class="callout-title">Важно о многоворкерном режиме и обновлениях в Docker</div>
  В <code>Dockerfile</code> принудительно задан параметр <code>--workers 1</code> — это обязательно для работы SQLite
  и встроенного планировщика APScheduler (иначе каждый воркер запускал бы свой дублирующий ночной бэкап).
  Внутри контейнера также работает авторестарт (<code>/.dockerenv</code> определяется сервисом обновлений),
  после которого Docker автоматически перезапускает контейнер политикой <code>restart: unless-stopped</code>.
</div>

<!-- ==================== РАЗДЕЛ 4 ==================== -->
<div class="section-break"></div>
<h1 class="sec-title"><span class="sec-num">4</span> Конфигурация (.env), HTTPS, брандмауэр и безопасность</h1>

<h2>4.1. Полный справочник переменных файла <code>.env</code></h2>
<table>
  <thead>
    <tr>
      <th style="width: 28%;">Переменная</th>
      <th style="width: 22%;">По умолчанию</th>
      <th style="width: 50%;">Описание</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td><code>SECRET_KEY</code></td>
      <td>автогенерация</td>
      <td>Секрет для подписи JWT-токенов (64 hex-символа). Не передавайте посторонним.</td>
    </tr>
    <tr>
      <td><code>APP_PORT</code></td>
      <td><code>8000</code></td>
      <td>Порт backend/контейнера. С Nginx используется как внутренний <code>127.0.0.1:8000</code>.</td>
    </tr>
    <tr>
      <td><code>TZ</code></td>
      <td><code>Asia/Almaty</code></td>
      <td>Часовой пояс процесса Python и APScheduler (бэкапы и ночные обновления).</td>
    </tr>
    <tr>
      <td><code>CORS_ORIGINS</code></td>
      <td><code>*</code></td>
      <td>Список разрешённых доменов через запятую (например, <code>https://fleet.company.kz</code>).</td>
    </tr>
    <tr>
      <td><code>BACKUP_RETENTION_COUNT</code></td>
      <td><code>30</code></td>
      <td>Сколько обычных ночных/ручных бэкапов хранить (страховочные <code>pre_restore</code> — отдельно до 10).</td>
    </tr>
    <tr>
      <td><code>DATABASE_URL</code></td>
      <td><code>sqlite:///.../transport.db</code></td>
      <td>Строка SQLAlchemy. Для PostgreSQL: <code>postgresql+psycopg2://user:pass@host:5432/transport_db</code></td>
    </tr>
    <tr>
      <td><code>GITHUB_REPO</code></td>
      <td><code>An474/TransportProg</code></td>
      <td>Репозиторий GitHub (<code>owner/repo</code>) для проверки и загрузки релизов.</td>
    </tr>
    <tr>
      <td><code>GITHUB_TOKEN</code></td>
      <td>пусто</td>
      <td>Fine-grained PAT GitHub (права <code>Contents: Read-only</code>) для приватного репозитория.</td>
    </tr>
    <tr>
      <td><code>AUTO_RESTART_ON_UPDATE</code></td>
      <td><code>true</code></td>
      <td>Разрешает процессу перезапустить себя через <code>SIGTERM</code> после установки обновления.</td>
    </tr>
    <tr>
      <td><code>GOOGLE_DRIVE_WEBHOOK_URL</code></td>
      <td>пусто</td>
      <td>URL веб-приложения Google Apps Script для дублирования бэкапов на Google Диск.</td>
    </tr>
  </tbody>
</table>

<h2>4.2. Подключение HTTPS (SSL-сертификат Let's Encrypt)</h2>
<p>
  Если к серверу привязано доменное имя (DNS A-запись указывает на IP сервера), обязательно включите HTTPS,
  чтобы пароли, токены авторизации и файлы передавались в зашифрованном виде:
</p>
<div class="code-wrap">
  <div class="code-header"><span>bash • Выпуск и автопродление бесплатного SSL-сертификата</span><span>Ubuntu</span></div>
  <pre>sudo apt-get update && sudo apt-get install -y certbot python3-certbot-nginx
sudo certbot --nginx -d fleet.company.kz
# Проверка автопродления сертификата:
sudo certbot renew --dry-run</pre>
</div>

<h2>4.3. Настройка брандмауэра UFW (без потери SSH)</h2>
<div class="callout callout-danger">
  <div class="callout-title">Осторожно при удалённой настройке!</div>
  Перед включением <code>ufw enable</code> всегда сначала разрешите порт SSH (<code>22/tcp</code>), иначе потеряете доступ к серверу.
</div>
<div class="code-wrap">
  <div class="code-header"><span>bash • Рекомендуемые правила UFW</span><span>Ubuntu</span></div>
  <pre>sudo ufw allow OpenSSH
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
# Если ставили с флагом --no-nginx, вместо 80/443 откройте порт приложения:
# sudo ufw allow 8000/tcp
sudo ufw enable
sudo ufw status verbose</pre>
</div>

<h2>4.4. Предустановленные учётные записи и обязательный чек-лист безопасности</h2>
<table>
  <thead>
    <tr>
      <th style="width: 20%;">Роль</th>
      <th style="width: 18%;">Логин</th>
      <th style="width: 20%;">Начальный пароль</th>
      <th style="width: 42%;">Права доступа</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td><strong>Администратор</strong></td>
      <td><code>admin</code></td>
      <td><code>admin123</code></td>
      <td>Полный доступ, пользователи, аудит, резервные копии и обновления</td>
    </tr>
    <tr>
      <td><strong>Диспетчер</strong></td>
      <td><code>dispatcher</code></td>
      <td><code>disp123</code></td>
      <td>Все операции с авто, водителями, путевыми, штрафами, ТО, ГСМ и импортом</td>
    </tr>
    <tr>
      <td><strong>Руководитель</strong></td>
      <td><code>viewer</code></td>
      <td><code>view123</code></td>
      <td>Только чтение разделов, просмотр аналитики и выгрузка Excel-отчётов</td>
    </tr>
  </tbody>
</table>
<p>
  <span class="badge badge-red">ОБЯЗАТЕЛЬНО:</span> сразу после первого входа в веб-интерфейс смените пароли для всех
  трёх учётных записей в разделе <strong>Пользователи</strong> и проверьте права на файл конфигурации (<code>chmod 600 /opt/locallogistic/.env</code>).
</p>

<h2>4.5. Переключение с SQLite на PostgreSQL (при росте нагрузки)</h2>
<p>
  Для отдела до 20–30 одновременных пользователей достаточно встроенной базы SQLite (включён режим WAL).
  При необходимости вынести БД на отдельный сервер PostgreSQL достаточно указать в <code>.env</code> строку подключения
  и установить драйвер (или раскомментировать блок <code>postgres-db</code> в <code>docker-compose.yml</code>):
</p>
<div class="code-wrap">
  <div class="code-header"><span>env / bash • Пример переключения на PostgreSQL</span><span>Ubuntu</span></div>
  <pre>/opt/locallogistic/backend/venv/bin/pip install psycopg2-binary
# В .env укажите:
DATABASE_URL=postgresql+psycopg2://transport:STRONG_PASS@127.0.0.1:5432/transport_db</pre>
</div>

<!-- ==================== РАЗДЕЛ 5 ==================== -->
<div class="section-break"></div>
<h1 class="sec-title"><span class="sec-num">5</span> Перенос данных на сервер и резервное копирование</h1>

<h2>5.1. Перенос существующей базы данных и сканов с рабочего ПК</h2>
<div class="two-col">
  <div class="mini-card">
    <div class="mini-card-title">Вариант А: Через веб-интерфейс (самый простой)</div>
    <ol>
      <li>На старом компьютере откройте раздел <strong>Резервные копии</strong> и нажмите <strong>«Создать резервную копию сейчас»</strong>, затем скачайте свежий <code>.zip</code>-архив.</li>
      <li>Откройте новый сервер в браузере и войдите под <code>admin</code>.</li>
      <li>Перейдите в <strong>Резервные копии → Восстановить данные</strong>.</li>
      <li>Откройте вкладку <strong>«Загрузить файл (.zip / .db)»</strong>, перетащите архив и подтвердите.</li>
      <li>Система сама загрузит базу, распакует сканы в <code>uploads/</code> и применит миграции.</li>
    </ol>
  </div>
  <div class="mini-card">
    <div class="mini-card-title">Вариант Б: Копированием файлов по SSH (scp)</div>
    <p>Остановите сервис, скопируйте файлы и верните права владельца:</p>
    <div class="code-wrap">
      <div class="code-header"><span>bash</span><span>Локальный ПК → Сервер</span></div>
      <pre>ssh root@IP "systemctl stop locallogistic"
scp backend/data/transport.db root@IP:/opt/locallogistic/backend/data/
scp -r backend/data/uploads root@IP:/opt/locallogistic/backend/data/
ssh root@IP "chown -R locallogistic:locallogistic /opt/locallogistic/backend/data && systemctl start locallogistic"</pre>
    </div>
  </div>
</div>

<h2>5.2. Как устроено резервное копирование на сервере</h2>
<ul>
  <li><strong>Ежедневный авто-бэкап:</strong> встроенный планировщик каждый день в <code>00:00</code> создаёт консистентный снимок базы через SQLite Online Backup API (безопасно даже при активной работе пользователей в режиме WAL) и упаковывает его вместе с каталогом <code>uploads/</code> в <code>Backups/backup_transport_YYYYMMDD_HHMMSS.zip</code>.</li>
  <li><strong>Раздельная ротация:</strong> хранится до <code>30</code> обычных бэкапов (<code>BACKUP_RETENTION_COUNT</code>) и отдельно до <code>10</code> страховочных копий <code>pre_restore_transport_*.zip</code> / <code>pre_update_transport_*.zip</code>.</li>
  <li><strong>Защита при восстановлении:</strong> перед любым восстановлением загруженный архив проверяется на целостность SQLite, наличие 7 обязательных таблиц и отсутствие Zip Bomb (лимит загрузки <code>200 МБ</code>, распаковки — <code>500 МБ</code>), а также создаётся страховочная копия текущего состояния.</li>
  <li><strong>Облачная копия на Google Диск:</strong> в разделе <strong>Резервные копии</strong> можно за 2 минуты подключить бесплатный Google Apps Script Webhook (подробная пошаговая инструкция встроена прямо в интерфейс).</li>
</ul>

<!-- ==================== РАЗДЕЛ 6 ==================== -->
<div class="section-break"></div>
<h1 class="sec-title"><span class="sec-num">6</span> Система обновлений (GitHub Releases) и откат (Rollback)</h1>

<p>
  В систему встроен защищённый механизм доставки обновлений без ручной сборки фронтенда на сервере.
  Новая версия компилируется и тестируется в облаке GitHub Actions, а сервер скачивает уже проверенный пакет.
</p>

<div class="diagram-box">
  <svg viewBox="0 0 760 158" width="100%" height="auto" xmlns="http://www.w3.org/2000/svg" style="font-family: 'Segoe UI', Arial, sans-serif;">
    <defs>
      <marker id="arr2" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto">
        <path d="M 0 1 L 10 5 L 0 9 z" fill="#334155"/>
      </marker>
    </defs>
    <!-- Step 1 -->
    <rect x="8" y="25" width="128" height="96" rx="7" fill="#eff6ff" stroke="#2563eb" stroke-width="1.5"/>
    <text x="72" y="48" text-anchor="middle" font-size="10.8" font-weight="700" fill="#1e3a8a">1. GitHub Actions</text>
    <text x="72" y="66" text-anchor="middle" font-size="9.2" fill="#334155">Тег v1.0.1 →</text>
    <text x="72" y="81" text-anchor="middle" font-size="9.2" fill="#334155">Автотесты (47 шт.)</text>
    <text x="72" y="96" text-anchor="middle" font-size="9.2" fill="#334155">update.zip +</text>
    <text x="72" y="110" text-anchor="middle" font-size="9.2" font-weight="600" fill="#1e3a8a">SHA256SUMS.txt</text>

    <line x1="136" y1="73" x2="158" y2="73" stroke="#334155" stroke-width="1.6" marker-end="url(#arr2)"/>

    <!-- Step 2 -->
    <rect x="162" y="25" width="136" height="96" rx="7" fill="#f8fafc" stroke="#475569" stroke-width="1.5"/>
    <text x="230" y="48" text-anchor="middle" font-size="10.8" font-weight="700" fill="#0f172a">2. Проверка до записи</text>
    <text x="230" y="67" text-anchor="middle" font-size="9.2" fill="#334155">HTTPS + GITHUB_TOKEN</text>
    <text x="230" y="82" text-anchor="middle" font-size="9.2" fill="#334155">Сверка SHA-256</text>
    <text x="230" y="97" text-anchor="middle" font-size="9.2" fill="#334155">Zip Slip / Bomb защита</text>
    <text x="230" y="112" text-anchor="middle" font-size="9.2" font-weight="600" fill="#0f172a">py_compile всех .py</text>

    <line x1="298" y1="73" x2="320" y2="73" stroke="#334155" stroke-width="1.6" marker-end="url(#arr2)"/>

    <!-- Step 3 -->
    <rect x="324" y="25" width="136" height="96" rx="7" fill="#fffbeb" stroke="#d97706" stroke-width="1.5"/>
    <text x="392" y="48" text-anchor="middle" font-size="10.8" font-weight="700" fill="#92400e">3. Двойной бэкап</text>
    <text x="392" y="67" text-anchor="middle" font-size="9.2" fill="#334155">Снимок БД в Backups/</text>
    <text x="392" y="82" text-anchor="middle" font-size="9.2" fill="#334155">(pre_update_transport)</text>
    <text x="392" y="97" text-anchor="middle" font-size="9.2" fill="#334155">+ Снимок старого кода</text>
    <text x="392" y="112" text-anchor="middle" font-size="9.2" font-weight="600" fill="#92400e">rollback_v*.zip (до 3)</text>

    <line x1="460" y1="73" x2="482" y2="73" stroke="#334155" stroke-width="1.6" marker-end="url(#arr2)"/>

    <!-- Step 4 -->
    <rect x="486" y="25" width="132" height="96" rx="7" fill="#f0fdf4" stroke="#16a34a" stroke-width="1.5"/>
    <text x="552" y="48" text-anchor="middle" font-size="10.8" font-weight="700" fill="#14532d">4. Чистая замена</text>
    <text x="552" y="67" text-anchor="middle" font-size="9.2" fill="#334155">pip install при смене</text>
    <text x="552" y="82" text-anchor="middle" font-size="9.2" fill="#334155">requirements.txt</text>
    <text x="552" y="97" text-anchor="middle" font-size="9.2" fill="#334155">Атомарная подмена</text>
    <text x="552" y="112" text-anchor="middle" font-size="9.2" font-weight="600" fill="#14532d">backend/app + dist</text>

    <line x1="618" y1="73" x2="640" y2="73" stroke="#334155" stroke-width="1.6" marker-end="url(#arr2)"/>

    <!-- Step 5 -->
    <rect x="644" y="25" width="108" height="96" rx="7" fill="#eef2ff" stroke="#4f46e5" stroke-width="1.5"/>
    <text x="698" y="48" text-anchor="middle" font-size="10.8" font-weight="700" fill="#312e81">5. Авто-рестарт</text>
    <text x="698" y="67" text-anchor="middle" font-size="9.2" fill="#334155">SIGTERM (1.2 сек)</text>
    <text x="698" y="82" text-anchor="middle" font-size="9.2" fill="#334155">systemd подъем (2с)</text>
    <text x="698" y="97" text-anchor="middle" font-size="9.2" fill="#334155">Опрос /health в UI</text>
    <text x="698" y="112" text-anchor="middle" font-size="9.2" font-weight="600" fill="#312e81">Перезагрузка стр.</text>
  </svg>
  <div class="diagram-caption">Рис. 2. Жизненный цикл безопасного транзакционного обновления и отката</div>
</div>

<h2>6.1. Подключение приватного репозитория GitHub (GITHUB_TOKEN)</h2>
<ol>
  <li>На GitHub откройте <strong>Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token</strong>.</li>
  <li>В разделе <strong>Repository access</strong> выберите <em>Only select repositories → An474/TransportProg</em>.</li>
  <li>В разделе <strong>Repository permissions → Contents</strong> выберите <strong>Read-only</strong> (другие права не нужны).</li>
  <li>Сгенерируйте токен и добавьте его в <code>/opt/locallogistic/.env</code>:</li>
</ol>
<div class="code-wrap">
  <div class="code-header"><span>bash • Прописывание токена обновления на сервере</span><span>Ubuntu</span></div>
  <pre>sudo sed -i 's/^GITHUB_TOKEN=.*/GITHUB_TOKEN=github_pat_ВАШ_ТОКЕН/' /opt/locallogistic/.env
sudo systemctl restart locallogistic</pre>
</div>

<h2>6.2. Режимы работы обновлений и отката</h2>
<ul>
  <li><strong>Уведомление и обновление в 1 клик:</strong> сервер проверяет релизы раз в 6 часов (кэш). При появлении новой версии у администратора загорается зелёный тег <em>«Доступна v...»</em> в верхней панели. Кнопка обновления в разделе <strong>Резервные копии</strong> применяет пакет и сама перезапускает сервис.</li>
  <li><strong>Ночное автообновление:</strong> во вкладке <strong>Автообновление</strong> можно включить автоматическую установку релизов в выбранный час (например, <code>03:15</code>).</li>
  <li><strong>Оффлайн-обновление (если нет выхода на GitHub):</strong> соберите пакет командой <code>python scripts/make_release.py 1.0.1</code> и загрузите готовый <code>update.zip</code> через вкладку <strong>«Загрузить update.zip (оффлайн)»</strong>.</li>
  <li><strong>Откат версии (Rollback):</strong> во вкладке <strong>«Откат и история»</strong> хранятся последние 3 снимка предыдущих версий (<code>rollback_v*.zip</code>). Нажатие <strong>«Откатить»</strong> возвращает предыдущий код и интерфейс без потери данных в БД.</li>
  <li><strong>Ручное обновление через Git (по SSH):</strong> альтернативно можно выполнить <code>cd /opt/locallogistic && sudo bash deploy/update_ubuntu.sh</code>.</li>
</ul>

<!-- ==================== РАЗДЕЛ 7 ==================== -->
<div class="section-break"></div>
<h1 class="sec-title"><span class="sec-num">7</span> Обслуживание, диагностика неполадок и чек-лист приёмки</h1>

<h2>7.1. Шпаргалка команд администратора</h2>
<table>
  <thead>
    <tr>
      <th style="width: 44%;">Задача</th>
      <th style="width: 56%;">Команда в терминале Ubuntu</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td>Проверить статус и время работы сервиса</td>
      <td><code>sudo systemctl status locallogistic</code></td>
    </tr>
    <tr>
      <td>Смотреть логи сервера в реальном времени</td>
      <td><code>sudo journalctl -u locallogistic -f</code></td>
    </tr>
    <tr>
      <td>Перезапустить сервис (например, после правки <code>.env</code>)</td>
      <td><code>sudo systemctl restart locallogistic</code></td>
    </tr>
    <tr>
      <td>Проверить конфигурацию Nginx и перезагрузить</td>
      <td><code>sudo nginx -t && sudo systemctl reload nginx</code></td>
    </tr>
    <tr>
      <td>Создать ручной бэкап БД из консоли</td>
      <td><code>cd /opt/locallogistic/backend && ./venv/bin/python -c "from app.services.backup_service import create_database_backup; print(create_database_backup(False))"</code></td>
    </tr>
  </tbody>
</table>

<h2>7.2. Частые проблемы на чистой Ubuntu и их решение</h2>
<table>
  <thead>
    <tr>
      <th style="width: 28%;">Симптом / Ошибка</th>
      <th style="width: 28%;">Причина</th>
      <th style="width: 44%;">Решение</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td><strong>Ошибка 413 Request Entity Too Large</strong> при загрузке <code>.zip</code>-бэкапа</td>
      <td>Дефолтный лимит Nginx 1 МБ</td>
      <td>Убедитесь, что в <code>/etc/nginx/sites-available/locallogistic</code> указано <code>client_max_body_size 210M;</code> и выполните <code>sudo systemctl reload nginx</code>.</td>
    </tr>
    <tr>
      <td><strong>systemd <code>status=200/CHDIR</code></strong> при старте</td>
      <td>Проект лежит в <code>/home/&lt;user&gt;</code> с правами <code>0750</code>, а сервис запущен от другого юзера</td>
      <td>Переместите проект в <code>/opt/locallogistic</code> или переустановите с флагом <code>--user &lt;ваш_логин&gt;</code>.</td>
    </tr>
    <tr>
      <td><strong><code>npm run build</code> падает (OOM / Killed)</strong> на ВМ с 1 ГБ RAM</td>
      <td>Нехватка оперативной памяти для Vite/Rolldown без swap</td>
      <td>Создайте swap 2 ГБ:<br/><code>sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile</code></td>
    </tr>
    <tr>
      <td><strong>404 / 403 при проверке обновлений GitHub</strong></td>
      <td>Приватный репозиторий без <code>GITHUB_TOKEN</code> или истёк токен</td>
      <td>Выпустите Fine-grained PAT (<code>Contents: Read-only</code>), пропишите в <code>.env</code> и перезапустите <code>locallogistic</code>.</td>
    </tr>
    <tr>
      <td><strong>Nginx не стартует (<code>Address already in use :80</code>)</strong></td>
      <td>Порт 80 занят Apache2 или другим сайтом</td>
      <td>Остановите Apache (<code>sudo systemctl disable --now apache2</code>) либо ставьте с <code>--no-nginx --port 8000</code>.</td>
    </tr>
    <tr>
      <td><strong><code>bad interpreter / $'\\r': command not found</code></strong></td>
      <td>Файлы заливались с Windows без сохранения переводов строк <code>LF</code></td>
      <td>Выполните <code>sed -i 's/\\r$//' deploy/*.sh</code> и перезапустите скрипт.</td>
    </tr>
  </tbody>
</table>

<h2>7.3. Финальный чек-лист приёмки сервера</h2>
<div class="callout callout-ok">
  <ul class="checklist">
    <li><span class="chk"></span>Сервис запущен и активен (<code>systemctl is-active locallogistic</code> → <code>active</code>, <code>/api/v1/health</code> → <code>ok</code>).</li>
    <li><span class="chk"></span>В настройках запуска указан строго 1 воркер (<code>--workers 1</code>).</li>
    <li><span class="chk"></span>В <code>.env</code> задан уникальный <code>SECRET_KEY</code>, часовой пояс <code>TZ=Asia/Almaty</code>, права <code>chmod 600 .env</code>.</li>
    <li><span class="chk"></span>Подключён HTTPS через Certbot (при наличии домена) и настроены правила UFW (<code>OpenSSH</code>, <code>80</code>, <code>443</code>).</li>
    <li><span class="chk"></span>Восстановлена боевая база данных и проверены количества ТС, водителей, путевых листов и сканов.</li>
    <li><span class="chk"></span>Сменены стандартные пароли для <code>admin</code>, <code>dispatcher</code> и <code>viewer</code>.</li>
    <li><span class="chk"></span>Прописан <code>GITHUB_TOKEN</code> (для приватного репо) и кнопка «Проверить обновления» отвечает без ошибок.</li>
    <li><span class="chk"></span>Выполнен тестовый ручной бэкап в разделе «Резервные копии» и проверено наличие <code>.zip</code> в <code>Backups/</code>.</li>
  </ul>
</div>

</body>
</html>
"""


def main():
    parser = argparse.ArgumentParser(description="Build deployment manual PDF")
    parser.add_argument(
        "--output",
        default=None,
        help="Путь для сохранения PDF (по умолчанию docs/РУКОВОДСТВО_ПО_РАЗВЕРТЫВАНИЮ.pdf)",
    )
    args = parser.parse_args()

    project_root = Path(__file__).resolve().parent.parent
    docs_dir = project_root / "docs"
    docs_dir.mkdir(parents=True, exist_ok=True)
    output_pdf = Path(args.output).resolve() if args.output else (docs_dir / "РУКОВОДСТВО_ПО_РАЗВЕРТЫВАНИЮ.pdf")

    # Read current APP_VERSION from backend/app/core/config.py if available
    version = "1.0.0"
    cfg_path = project_root / "backend" / "app" / "core" / "config.py"
    if cfg_path.is_file():
        import re
        m = re.search(r'APP_VERSION:\s*str\s*=\s*["\']([^"\']+)["\']', cfg_path.read_text(encoding="utf-8"))
        if m:
            version = m.group(1)

    browser = find_browser_executable()
    html = build_html(version=version)

    with tempfile.TemporaryDirectory(prefix="deploy_pdf_") as td:
        html_path = Path(td) / "deploy_guide.html"
        html_path.write_text(html, encoding="utf-8")
        file_url = html_path.as_uri()

        cmd = [
            browser,
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            "--allow-file-access-from-files",
            "--no-pdf-header-footer",
            f"--print-to-pdf={output_pdf}",
            file_url,
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if res.returncode != 0 or not output_pdf.is_file():
            print("STDOUT:", res.stdout)
            print("STDERR:", res.stderr)
            sys.exit(res.returncode or 1)

    data_head = output_pdf.read_bytes()[:8]
    if not data_head.startswith(b"%PDF-"):
        raise RuntimeError(f"Generated file is not a valid PDF: {output_pdf}")

    size_kb = round(output_pdf.stat().st_size / 1024, 1)
    print(f"PDF generated successfully: {output_pdf} ({size_kb} KB)")


if __name__ == "__main__":
    main()
