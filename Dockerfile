# VBdata.io platform image: Dagster + the vbdata package + dbt (from uv.lock),
# plus Node.js to build the Evidence dashboards.
# One image runs the webserver and the daemon (which also executes the runs).
FROM python:3.12-slim-bookworm

COPY --from=ghcr.io/astral-sh/uv:0.13.12 /uv /uvx /bin/
# Node.js for building the Evidence dashboards (asset serving/dashboards).
COPY --from=node:22-bookworm-slim /usr/local/bin/node /usr/local/bin/node
COPY --from=node:22-bookworm-slim /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s /usr/local/lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
    && ln -s /usr/local/lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH=/opt/venv/bin:$PATH \
    DAGSTER_HOME=/opt/dagster/home \
    HOME=/opt/dagster/home \
    VBDATA_DATA_DIR=/opt/vbdata/data \
    PYTHONUNBUFFERED=1 \
    npm_config_cache=/opt/dagster/home/storage/npm-cache

WORKDIR /opt/vbdata

# Dependencies first, so code changes do not reinstall them.
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --group orchestration --no-install-project

COPY src ./src
COPY transformations ./transformations
RUN uv sync --locked --no-dev --group orchestration

# Evidence dashboards project with its npm dependencies (production builds the
# site inside the container; locally the folder is mounted over this copy).
COPY dashboards ./dashboards
RUN cd dashboards && npm ci --no-audit --no-fund && rm -rf /opt/dagster/home/storage/npm-cache

COPY deploy/dagster/dagster.yaml deploy/dagster/workspace.yaml /opt/dagster/home/
# Production instance (one run at a time, small server): DAGSTER_HOME=/opt/dagster/prod
COPY deploy/dagster/workspace.yaml /opt/dagster/prod/
COPY deploy/dagster/dagster.prod.yaml /opt/dagster/prod/dagster.yaml

# Compose runs the containers as the host user (DAGSTER_UID) so ./data stays
# writable. Give that UID a named account, and let it write Dagster's storage.
ARG DAGSTER_UID=1000
RUN useradd --uid "${DAGSTER_UID}" --gid 0 --home-dir /opt/dagster/home --no-create-home dagster \
    && mkdir -p /opt/dagster/home/storage /opt/dagster/prod/storage /opt/vbdata/data /site /data \
    && chmod -R 777 /opt/dagster/home /opt/dagster/prod /opt/vbdata/data /site /data \
        /opt/vbdata/transformations /opt/vbdata/dashboards

EXPOSE 3000
