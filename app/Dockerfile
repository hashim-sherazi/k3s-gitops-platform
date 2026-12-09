# syntax=docker/dockerfile:1
# ---- build stage: install dependencies into a virtualenv ----
FROM python:3.12-slim AS build
WORKDIR /build
COPY requirements.txt .
RUN python -m venv /venv \
 && /venv/bin/pip install --no-cache-dir --upgrade pip \
 && /venv/bin/pip install --no-cache-dir -r requirements.txt

# ---- runtime stage: small image, non-root user ----
FROM python:3.12-slim
LABEL org.opencontainers.image.source="https://github.com/hashim-sherazi/k3s-gitops-platform" \
      org.opencontainers.image.description="kpi-api: 5G radio KPI service used to demo a K3s GitOps platform"
ENV PATH="/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    KPI_DB_PATH=/data/kpi.sqlite3
RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid app --no-create-home app \
 && mkdir -p /data && chown app:app /data
COPY --from=build /venv /venv
WORKDIR /srv
COPY app.py .
USER 10001
EXPOSE 8080
VOLUME ["/data"]
CMD ["gunicorn", "--bind", "0.0.0.0:8080", "--workers", "2", "--access-logfile", "-", "app:create_app()"]
