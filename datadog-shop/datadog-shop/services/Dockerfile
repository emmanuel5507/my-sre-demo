FROM python:3.12-slim
ARG SERVICE_ROLE
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 SERVICE_ROLE=${SERVICE_ROLE}
WORKDIR /app
COPY services/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --uid 10001 --create-home app
COPY services/app.py .
COPY services/static ./static
USER 10001
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --start-period=30s --retries=3 CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/healthz',timeout=2)"
CMD ["ddtrace-run", "gunicorn", "--bind", "0.0.0.0:8000", "--workers", "1", "--threads", "4", "--timeout", "30", "--pid", "/tmp/gunicorn.pid", "--worker-tmp-dir", "/tmp", "app:app"]
