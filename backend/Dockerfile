FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY polyarb ./polyarb
RUN useradd --create-home --uid 10001 app && chown -R app /app
USER app

EXPOSE 8000
# Default: the API. Bots override the command (python -m polyarb.bots <name>).
CMD ["uvicorn", "polyarb.api.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
