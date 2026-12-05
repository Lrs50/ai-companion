import argparse
import asyncio
from datetime import UTC, datetime

from ai_companion.adapters.db import models as _models
from ai_companion.adapters.db.base import Base, create_engine_and_sessionmaker
from ai_companion.adapters.db.repositories import (
    SqlAuthRepository,
    SqlDashboardRepository,
    SqlMemoryRepository,
)
from ai_companion.adapters.security import (
    Argon2PasswordHasher,
    generate_session_token,
    hash_session_token,
)
from ai_companion.adapters.settings import Settings
from ai_companion.domain.auth import RegisterRequest
from ai_companion.domain.errors import ConflictError
from ai_companion.services.auth import AuthService

_ = _models

DEFAULT_DEV_EMAIL = "dev@local.test"
DEFAULT_DEV_PASSWORD = "devpassword"
DEFAULT_DEV_NAME = "Lucas"


async def seed_dev_user(
    *,
    email: str = DEFAULT_DEV_EMAIL,
    password: str = DEFAULT_DEV_PASSWORD,
    display_name: str = DEFAULT_DEV_NAME,
    settings: Settings | None = None,
) -> bool:
    resolved = settings or Settings()
    engine, session_factory = create_engine_and_sessionmaker(resolved.database_url)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        async with session_factory() as session:
            service = AuthService(
                auth_repo=SqlAuthRepository(session),
                dashboard_repo=SqlDashboardRepository(session),
                memory_repo=SqlMemoryRepository(session),
                hasher=Argon2PasswordHasher(),
                token_generator=generate_session_token,
                token_hasher=hash_session_token,
                session_ttl_days=resolved.session_ttl_days,
            )
            try:
                await service.register(
                    RegisterRequest(
                        email=email,
                        password=password,
                        display_name=display_name,
                    ),
                    now=datetime.now(UTC),
                )
                await session.commit()
                return True
            except ConflictError:
                return False
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(prog="ai-companion-cli")
    subparsers = parser.add_subparsers(dest="command", required=True)

    seed_parser = subparsers.add_parser("seed-dev", help="Create a local development account.")
    seed_parser.add_argument("--email", default=DEFAULT_DEV_EMAIL)
    seed_parser.add_argument("--password", default=DEFAULT_DEV_PASSWORD)
    seed_parser.add_argument("--name", default=DEFAULT_DEV_NAME)

    args = parser.parse_args()
    if args.command == "seed-dev":
        created = asyncio.run(
            seed_dev_user(
                email=args.email,
                password=args.password,
                display_name=args.name,
            )
        )
        if created:
            print(f"Created dev user: {args.email} (password: {args.password})")
        else:
            print(f"Dev user already exists: {args.email}")


if __name__ == "__main__":
    main()
