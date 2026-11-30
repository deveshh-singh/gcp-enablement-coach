# The API's container. CI builds it once, and the same image goes to staging and then
# production, so what was tested is exactly what runs.
FROM python:3.12-slim

# Print logs straight away so they reach Cloud Logging, and don't write .pyc files.
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /srv
COPY requirements.txt .
# Every package is checked against the hash in requirements.txt, so a tampered or
# swapped download fails the build instead of shipping.
RUN pip install --no-cache-dir --require-hashes -r requirements.txt

COPY app ./app
COPY static ./static

# The release, shown by /api/health. CI passes the commit's short hash.
ARG APP_VERSION=dev
ENV APP_VERSION=${APP_VERSION}

# Run as an ordinary user, not root.
RUN useradd --create-home --uid 10001 coach
USER coach

# Cloud Run tells the app which port to use through $PORT.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080} --no-server-header"]
