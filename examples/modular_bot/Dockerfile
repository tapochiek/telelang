# Dockerfile для проекта TeleLang (modular_bot)
FROM python:3.12-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app/.tele-runtime.zip
RUN pip install --no-cache-dir 'aiogram>=3.0.0' 'aiosqlite>=0.19.0' 'python-dotenv>=1.0.0' 'aiohttp>=3.8.0'
COPY . /app/
CMD ["python", "-m", "telelang.cli.main", "run", "main.tl"]
