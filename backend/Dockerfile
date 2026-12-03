FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY app ./app

# store.py/db.py resolve their defaults relative to this package, which lands this at /app/data --
# matches the volume mount in docker-compose.yml, so workspaces and (in local/no-RDS runs) the
# sqlite file survive a container restart.
RUN mkdir -p /app/data

EXPOSE 8000
CMD ["uv", "run", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
