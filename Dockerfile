# VBdata.io platform image: Dagster + the vbdata package + dbt, all from uv.lock.
# One image runs the webserver and the daemon (which also executes the runs).
FROM python:3.12-slim-bookworm

COPY --from=ghcr.io/astral-sh/uv:0.13.12 /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH=/opt/venv/bin:$PATH \
    DAGSTER_HOME=/opt/dagster/home \
    HOME=/opt/dagster/home \
    VBDATA_DATA_DIR=/opt/vbdata/data \
    PYTHONUNBUFFERED=1

WORKDIR /opt/vbdata

# Dependencies first, so code changes do not reinstall them.
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --group orchestration --no-install-project

COPY src ./src
COPY transformations ./transformations
RUN uv sync --locked --no-dev --group orchestration

COPY deploy/dagster/dagster.yaml deploy/dagster/workspace.yaml /opt/dagster/home/

# Compose runs the containers as the host user (DAGSTER_UID) so ./data stays
# writable. Give that UID a named account, and let it write Dagster's storage.
ARG DAGSTER_UID=1000
RUN useradd --uid "${DAGSTER_UID}" --gid 0 --home-dir /opt/dagster/home --no-create-home dagster \
    && mkdir -p /opt/dagster/home/storage /opt/vbdata/data \
    && chmod -R 777 /opt/dagster/home /opt/vbdata/data /opt/vbdata/transformations

EXPOSE 3000
