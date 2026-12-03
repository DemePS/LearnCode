FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

WORKDIR /app

# git: needed both to install the seedagent dependency (a git+https source, below) and at runtime,
# since the agent's own clone tool shells out to git to fetch the repos a learner's session explores.
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

# The [browser] extra (pyproject.toml) only installs the `playwright` Python package; the actual
# browser binary web_open/web_click/web_page drive is separate and has to be fetched here.
# --with-deps also apt-installs Chromium's OS-level libraries (it runs its own apt-get update, since
# the git/ca-certificates layer above already dropped the apt lists).
RUN uv run playwright install --with-deps chromium

COPY app ./app

# store.py/db.py resolve their defaults relative to this package, which lands this at /app/data --
# matches the volume mount in docker-compose.yml, so workspaces and (in local/no-RDS runs) the
# sqlite file survive a container restart.
RUN mkdir -p /app/data

EXPOSE 8000
CMD ["uv", "run", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
