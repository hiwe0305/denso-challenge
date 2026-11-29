# Flywheel Console (packages/flywheel-console) in a container: `fw console serve` and
# `fw console index`. Built and run through docker/console/compose.yaml; build context is the
# repo root. The image holds the code, the docs the index quotes and a venv with only
# flywheel-cli + flywheel-console and their dependencies (no torch, no GPU packages).
# Data (fwdata) is bind-mounted at run time, secrets come from env_file: neither is in the image.

# Base images pinned by index digest (03 §3.1). Python 3.10 is CI's version.
# python:3.10-slim-bookworm and ghcr.io/astral-sh/uv:0.13.5 on 29/11/2026.
ARG PYTHON_IMAGE=python:3.10-slim-bookworm@sha256:5be5aaecb962a41567bc8041f1e9e3432cb085b037fe057f9a562630b2e4b370
ARG UV_IMAGE=ghcr.io/astral-sh/uv:0.13.5@sha256:32a7bb39b496babbd997b0a39a4d66c126bdaf5661b302bf6f06abda8deca6ff

FROM ${UV_IMAGE} AS uv

FROM ${PYTHON_IMAGE} AS build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    UV_PYTHON_DOWNLOADS=never \
    UV_PYTHON=/usr/local/bin/python3.10 \
    UV_PROJECT_ENVIRONMENT=/app/.venv \
    UV_NO_CACHE=1
WORKDIR /app
# Every workspace member's pyproject.toml: `--locked` checks uv.lock against all of them.
COPY pyproject.toml uv.lock ./
COPY packages/flywheel-cli/pyproject.toml packages/flywheel-cli/
COPY packages/flywheel-console/pyproject.toml packages/flywheel-console/
COPY packages/flywheel-contracts/pyproject.toml packages/flywheel-contracts/
COPY packages/flywheel-data/pyproject.toml packages/flywheel-data/
COPY packages/flywheel-eval/pyproject.toml packages/flywheel-eval/
COPY packages/flywheel-loop/pyproject.toml packages/flywheel-loop/
COPY packages/flywheel-psi0/pyproject.toml packages/flywheel-psi0/
COPY packages/flywheel-simple/pyproject.toml packages/flywheel-simple/
COPY packages/flywheel-store/pyproject.toml packages/flywheel-store/
COPY packages/flywheel-testkit/pyproject.toml packages/flywheel-testkit/
# Third-party dependencies first (a layer that survives code changes).
RUN uv sync --locked --no-dev --no-install-workspace \
        --package flywheel-cli --package flywheel-console
# Then the two workspace packages, as wheels: the runtime stage needs no packages/ source.
COPY packages/flywheel-cli packages/flywheel-cli
COPY packages/flywheel-console packages/flywheel-console
RUN uv sync --locked --no-dev --no-editable \
        --package flywheel-cli --package flywheel-console

FROM ${PYTHON_IMAGE}
# Non-root (03 §10.3). compose runs the container as the host uid:gid instead, so files written
# under fwdata stay the user's; this user is the default for a bare `docker run`.
RUN useradd --uid 1000 --user-group --no-create-home --home-dir /tmp fw
WORKDIR /app
COPY --from=build /app/.venv /app/.venv
# ConsolePaths finds the repo by the workspace pyproject.toml in the working directory; the
# index reads docs/ (story titles, ledger CSVs, quoted lines of the seeds) and CLAUDE.md.
COPY pyproject.toml CLAUDE.md ./
COPY docs docs
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    HOME=/tmp \
    TZ=Asia/Ho_Chi_Minh \
    FW_ROOT=/fwdata
USER fw
EXPOSE 4178
CMD ["fw", "console", "serve", "--host", "0.0.0.0", "--port", "4178", "--lock", "--chat"]
