"""
Cross-platform release builder for LocalLogistic (Transport Department System).
Builds frontend (unless --skip-build) and packs update.zip + SHA256SUMS.txt
for publishing on GitHub Releases.
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import zipfile
from datetime import datetime, timezone


def run(cmd, cwd=None):
    print(f">> {' '.join(cmd) if isinstance(cmd, list) else cmd}")
    res = subprocess.run(cmd, cwd=cwd)
    if res.returncode != 0:
        print(f"ERROR: Command failed with code {res.returncode}")
        sys.exit(res.returncode)


def compute_sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest().lower()


def main():
    parser = argparse.ArgumentParser(description="Build update.zip and SHA256SUMS.txt release package")
    parser.add_argument("version", nargs="?", help="Номер новой версии (например, 1.0.1)")
    parser.add_argument("--skip-build", action="store_true", help="Не запускать npm run build (если dist уже собран)")
    parser.add_argument("--output-dir", default=None, help="Директория для сохранения update.zip и SHA256SUMS.txt")
    args = parser.parse_args()

    root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    os.chdir(root_dir)

    raw_version = args.version
    if not raw_version:
        raw_version = input("Введите номер новой версии (например, 1.0.1): ").strip()
    new_version = raw_version.lstrip("vV").strip()
    if not new_version:
        print("Версия не указана. Выход.")
        sys.exit(1)

    output_dir = os.path.abspath(args.output_dir) if args.output_dir else root_dir
    os.makedirs(output_dir, exist_ok=True)

    print("=" * 60)
    print(f"СБОРКА РЕЛИЗА v{new_version}")
    print("=" * 60)

    # 1. Update APP_VERSION in backend/app/core/config.py
    config_path = os.path.join(root_dir, "backend", "app", "core", "config.py")
    with open(config_path, "r", encoding="utf-8") as f:
        conf_content = f.read()

    conf_content, count = re.subn(
        r'APP_VERSION:\s*str\s*=\s*["\'][^"\']+["\']',
        f'APP_VERSION: str = "{new_version}"',
        conf_content,
        count=1,
    )
    if count == 0:
        print("ERROR: APP_VERSION not found in backend/app/core/config.py")
        sys.exit(1)

    with open(config_path, "w", encoding="utf-8") as f:
        f.write(conf_content)
    print(f"[1/4] Версия в backend/app/core/config.py обновлена: {new_version}")

    # 2. Build frontend (cross-platform npm / npm.cmd)
    frontend_dir = os.path.join(root_dir, "frontend")
    dist_dir = os.path.join(frontend_dir, "dist")
    if not args.skip_build:
        print("[2/4] Сборка интерфейса (npm run build)...")
        npm_bin = "npm.cmd" if os.name == "nt" else "npm"
        run([npm_bin, "run", "build"], cwd=frontend_dir)
    else:
        print("[2/4] Сборка интерфейса пропущена (--skip-build).")

    if not os.path.isfile(os.path.join(dist_dir, "index.html")):
        print(f"ERROR: Не найден собранный frontend/dist/index.html в {dist_dir}")
        sys.exit(1)

    # 3. Pack update.zip with POSIX paths
    output_zip = os.path.join(output_dir, "update.zip")
    sums_file = os.path.join(output_dir, "SHA256SUMS.txt")
    for p in (output_zip, sums_file):
        if os.path.exists(p):
            os.remove(p)

    print("[3/4] Упаковка файлов в update.zip...")
    excluded_dirs = {"__pycache__", ".pytest_cache", ".git", ".mypy_cache"}
    excluded_exts = {".pyc", ".pyo", ".tmp", ".log"}

    req_path = os.path.join(root_dir, "backend", "requirements.txt")
    manifest = {
        "version": new_version,
        "built_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "requirements_sha256": compute_sha256(req_path) if os.path.isfile(req_path) else None,
        "components": ["backend/app", "frontend/dist", "backend/requirements.txt"],
    }

    with zipfile.ZipFile(output_zip, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zipf:
        zipf.writestr("VERSION", new_version)
        zipf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))

        if os.path.isfile(req_path):
            zipf.write(req_path, arcname="backend/requirements.txt")

        for source_dir in (os.path.join(root_dir, "backend", "app"), dist_dir):
            for root, dirs, files in os.walk(source_dir):
                dirs[:] = sorted(d for d in dirs if d not in excluded_dirs)
                for fname in sorted(files):
                    if os.path.splitext(fname)[1].lower() in excluded_exts:
                        continue
                    fp = os.path.join(root, fname)
                    rel = os.path.relpath(fp, root_dir).replace("\\", "/")
                    zipf.write(fp, arcname=rel)

    sha256 = compute_sha256(output_zip)
    with open(sums_file, "w", encoding="utf-8", newline="\n") as sf:
        sf.write(f"{sha256}  update.zip\n")

    size_mb = os.path.getsize(output_zip) / (1024 * 1024)
    print(f"[4/4] Готово: {output_zip} ({size_mb:.2f} МБ)")
    print(f"      SHA-256: {sha256}")
    print("=" * 60)
    print("Публикация релиза:")
    print(f"  Вариант А (автоматически через GitHub Actions):")
    print(f"    git tag v{new_version} && git push origin v{new_version}")
    print(f"  Вариант Б (вручную на GitHub Releases):")
    print(f"    Приложите update.zip и SHA256SUMS.txt к релизу v{new_version}.")
    print("=" * 60)


if __name__ == "__main__":
    main()
