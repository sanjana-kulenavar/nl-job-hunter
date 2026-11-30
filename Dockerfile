FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Install the package first so Python dependencies stay cached when only
# configuration files change.
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install .

COPY config.yaml companies.yaml ./

RUN useradd --create-home --shell /usr/sbin/nologin jobhunter \
    && mkdir -p /app/data /app/reports /app/.cache/http \
    && chown -R jobhunter:jobhunter /app

USER jobhunter

VOLUME ["/app/data", "/app/reports"]

ENTRYPOINT ["jobhunter"]
CMD ["run"]
