set windows-shell := ["powershell.exe", "-NoLogo", "-Command"]

# Run all deterministic checks (backend + frontend once scaffolded)
verify: verify-backend

verify-backend:
    cd backend; uv run ruff check .
    cd backend; uv run ruff format --check .
    cd backend; uv run lint-imports
    cd backend; uv run mypy src tests
    cd backend; uv run pytest -q
