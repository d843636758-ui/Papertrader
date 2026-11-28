FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app
COPY . .
RUN python -m pip install --no-cache-dir ".[mcp,realmarket]"

RUN useradd --create-home --uid 10001 papertrader && \
    mkdir -p /data && chown -R papertrader:papertrader /data /app
USER papertrader

VOLUME ["/data"]
EXPOSE 8322 8000
CMD ["python", "-m", "papertrader", "serve", "--mode", "external", "--data-dir", "/data", "--host", "0.0.0.0", "--port", "8322"]
