FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

RUN useradd -m app && mkdir /data && chown app:app /data
COPY --chown=app:app . .
USER app

ENV TI_DB_PATH=/data/ti_manager.db
VOLUME /data
EXPOSE 5000

# SQLite-hoz 1 worker elég (a gunicorn alapértelmezése is ennyi)
CMD ["sh", "-c", "alembic upgrade head && gunicorn --bind 0.0.0.0:5000 app:app"]