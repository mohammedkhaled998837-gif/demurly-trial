# A locked, non-root runtime image for the demurly command line.
FROM python:3.12-slim AS build

ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /src
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install --upgrade pip \
    && /opt/venv/bin/pip install .

FROM python:3.12-slim

ENV PATH=/opt/venv/bin:$PATH PYTHONDONTWRITEBYTECODE=1 DEMURLY_DB=/data/desk.db
RUN groupadd --system demurly && useradd --system --gid demurly --home /data demurly \
    && mkdir -p /data && chown demurly:demurly /data
COPY --from=build /opt/venv /opt/venv
USER demurly
WORKDIR /data
VOLUME ["/data"]
HEALTHCHECK --interval=30s --timeout=5s --start-period=5s \
    CMD ["demurly", "health", "--db", "/data/desk.db"]
ENTRYPOINT ["demurly"]
