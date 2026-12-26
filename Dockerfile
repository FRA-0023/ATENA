FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

RUN groupadd --system appuser && useradd --system --gid appuser --create-home appuser

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY atena ./atena
COPY atena_cli.py sync_vault.py migrate_vault.py recalculate_related.py manage_lifecycle.py lint_vault.py config.yaml ./

RUN mkdir -p /app/data /app/vault && chown -R appuser:appuser /app

USER appuser

CMD ["python", "atena_cli.py", "--help"]
