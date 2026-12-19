FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

RUN useradd --system --uid 10001 --home-dir /app documind
COPY --chown=documind:documind app ./app
COPY --chown=documind:documind alembic ./alembic
COPY --chown=documind:documind alembic.ini ./alembic.ini
COPY --chown=documind:documind migrations ./migrations
USER documind

# Behind a reverse proxy, set this to the proxy's address (or "*" when only the
# proxy can reach the API) so rate limits see real client IPs.
ENV FORWARDED_ALLOW_IPS=127.0.0.1

EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=5 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4).status == 200 else 1)"

# Background ingestion runs in-process: keep one worker per container.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
