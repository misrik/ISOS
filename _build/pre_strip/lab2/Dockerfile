# Один параметризований Dockerfile для всіх Python-мікросервісів.
# Порядок інструкцій підібрано під кешування шарів: залежності
# змінюються рідко, тому їх встановлено до копіювання коду сервісу.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
 && useradd --system --uid 10001 app

COPY common/ ./common/
ARG SERVICE
COPY services/${SERVICE}/ ./service/

USER app
EXPOSE 8000

HEALTHCHECK --interval=10s --timeout=3s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request as u; \
                 u.urlopen('http://127.0.0.1:8000/health', timeout=2)" || exit 1

CMD ["uvicorn", "service.app:app", "--host", "0.0.0.0", "--port", "8000", \
     "--no-access-log"]
