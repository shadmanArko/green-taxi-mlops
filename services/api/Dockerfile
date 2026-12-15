# syntax=docker/dockerfile:1
# Two images from one file:   --target api      the prediction service (small)
#                             --target monitor  the scheduled Evidently drift job
# The trained model is baked in (models/ comes from `dvc repro` in CI), so an image is an
# immutable release: image tag = commit SHA = exact code + data + model.
ARG PYTHON=python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7

FROM ghcr.io/astral-sh/uv:0.13.15@sha256:9e1afff0fa28872489c48436636abdb8b81f1a7cb4ad2052e73cb28b834f0027 AS uv

FROM ${PYTHON} AS build-api
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-default-groups --no-install-project
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-default-groups --no-editable

FROM build-api AS build-monitor
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-default-groups --group monitor --no-editable

FROM ${PYTHON} AS runtime
# CI passes today's date: a changed build arg forces the OS-update layer to rebuild, so
# cached images still pick up security fixes published since the last build.
ARG SECURITY_REFRESH=manual
# hadolint ignore=DL3008
RUN apt-get update && apt-get upgrade -y \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --system --uid 10001 --no-create-home app \
    && mkdir /data && chown app:app /data
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HOME=/tmp \
    PREDICTION_LOG=/data/requests.jsonl DRIFT_SUMMARY=/data/drift_summary.json \
    DRIFT_REPORT=/data/drift_report.html DRIFT_HISTORY=/data/drift_history.jsonl
USER 10001:10001
WORKDIR /app

FROM runtime AS monitor
LABEL org.opencontainers.image.description="Green taxi drift job (Evidently)"
COPY --from=build-monitor --chown=app:app /app/.venv /app/.venv
COPY --chown=app:app monitoring/reference.parquet /reference/reference.parquet
ENV REFERENCE_PATH=/reference/reference.parquet
CMD ["python", "-m", "greentaxi.drift", "run", "--last-n", "5000"]

FROM runtime AS api
LABEL org.opencontainers.image.description="Green taxi trip-duration API"
COPY --from=build-api --chown=app:app /app/.venv /app/.venv
COPY --chown=app:app models/model.joblib models/route_distances.json /models/
ENV MODEL_PATH=/models/model.joblib ROUTES_PATH=/models/route_distances.json
EXPOSE 8000
# start-interval: probe every second while starting, so scale-to-zero wakes are released quickly.
HEALTHCHECK --interval=30s --timeout=3s --start-period=20s --start-interval=1s \
    CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/ready', timeout=2).status == 200 else 1)"]
CMD ["uvicorn", "greentaxi.api:app_from_env", "--factory", "--host", "0.0.0.0", "--port", "8000"]
