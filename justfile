set windows-shell := ["powershell.exe", "-NoLogo", "-Command"]

verify: verify-backend verify-frontend

verify-backend:
    cd backend; uv run ruff check . ../extensions
    cd backend; uv run ruff format --check . ../extensions
    cd backend; uv run lint-imports
    cd backend; uv run mypy src tests
    uv run --project backend mypy --config-file backend/pyproject.toml --explicit-package-bases extensions
    cd backend; uv run pytest -q

verify-frontend:
    cd frontend; npm run lint
    cd frontend; npm run typecheck
    cd frontend; npm run build

run:
    cd frontend; npx concurrently -k -n API,WEB -c yellow,green \
        "uv run --directory ../backend uvicorn ai_companion.entrypoints.api:app --reload --port 8000" \
        "npm run dev"

dev-backend:
    cd backend; uv run uvicorn ai_companion.entrypoints.api:app --reload --port 8000

dev-frontend:
    cd frontend; npm run dev

migrate:
    cd backend; uv run alembic upgrade head

seed-dev:
    cd backend; uv run alembic upgrade head
    cd backend; uv run python -m ai_companion.entrypoints.cli seed-dev
