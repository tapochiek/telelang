"""Генератор Docker-окружения для проектов TeleLang."""

from __future__ import annotations
import io
import json
import re
import zipfile
from pathlib import Path

from telelang.errors import TeleLangError


class DockerEmitter:
    """Генерирует Dockerfile, docker-compose.yml и .dockerignore для проекта TeleLang."""

    @classmethod
    def emit(cls, project_dir: Path, project_name: str, is_userbot: bool = False, entrypoint: str = ".") -> tuple[Path, Path, Path]:
        """Генерирует файлы Docker в директории проекта."""
        dockerfile_path = project_dir / "Dockerfile"
        compose_path = project_dir / "docker-compose.yml"
        dockerignore_path = project_dir / ".dockerignore"

        # 1. Dockerfile
        clean_name = re.sub("[^a-z0-9_]", "_", project_name.lower()).strip("_") or "telelang"
        extra_pkgs = " 'telethon>=1.30.0'" if is_userbot else ""
        # Этот же компилятор должен быть доступен в контейнере без установки из Git.
        runtime = project_dir / ".tele-runtime.zip"
        marker = b"TeleLang runtime"
        if runtime.is_symlink() or (runtime.exists() and not runtime.read_bytes().endswith(marker)):
            raise TeleLangError("Не удалось записать .tele-runtime.zip: путь уже занят.")
        source = Path(__file__).resolve().parents[1]
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as bundle:
            bundle.comment = marker
            for path in sorted(source.rglob("*.py")):
                bundle.write(path, path.relative_to(source.parent))

        runtime.write_bytes(data.getvalue())
        command = json.dumps(["python", "-m", "telelang.cli.main", "run", entrypoint], ensure_ascii=False)
        dockerfile_content = f"""# Dockerfile для проекта TeleLang ({clean_name})
FROM python:3.12-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app/.tele-runtime.zip
RUN pip install --no-cache-dir 'aiogram>=3.0.0' 'aiosqlite>=0.19.0' 'python-dotenv>=1.0.0' 'aiohttp>=3.8.0' 'regex>=2024.11.6'{extra_pkgs}
COPY . /app/
CMD {command}
"""
        dockerfile_path.write_text(dockerfile_content, encoding="utf-8")

        # 2. docker-compose.yml
        compose_content = f"""version: "3.8"

services:
  {clean_name}_bot:
    build:
      context: .
      dockerfile: Dockerfile
    container_name: {clean_name}_container
    restart: unless-stopped
    env_file:
      - .env
    volumes:
      - ./database:/app/database
      - ./sessions:/app/sessions
    environment:
      - PYTHONUNBUFFERED=1
"""
        compose_path.write_text(compose_content, encoding="utf-8")

        # 3. .dockerignore
        dockerignore_content = """__pycache__/
*.py[cod]
*$py.class
.git/
.gitignore
.env
.env.*
**/.env
**/.env.*
**/*.session*
**/*.db*
database/
sessions/
.tele-stage-*/
.venv/
venv/
*.log
.DS_Store
"""
        dockerignore_path.write_text(dockerignore_content, encoding="utf-8")

        return dockerfile_path, compose_path, dockerignore_path
