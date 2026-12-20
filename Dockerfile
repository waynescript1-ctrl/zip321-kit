# zip321-kit in a container: the test suite by default, the CLI with `python -m zip321 ...`.
# Node.js is included so the JavaScript cross-check tests run too (Debian's Node 18), and git so the
# keyscan bench can build its committed-then-deleted (git history) cases.
FROM python:3.12-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends nodejs git \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 app

WORKDIR /app
COPY . .
RUN pip install --no-cache-dir -e ".[test]" && chown -R app:app /app

USER app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
CMD ["python", "-m", "pytest", "-q"]
