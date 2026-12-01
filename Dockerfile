FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY . ./

# Run a single process because SQLite is the current database.
CMD ["/bin/sh", "-c", "python bootstrap_admin.py && exec python -m uvicorn server:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
