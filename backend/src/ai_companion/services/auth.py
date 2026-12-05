import uuid
from collections.abc import Callable
from datetime import datetime, timedelta

from ai_companion.domain.auth import (
    AuthRepository,
    LoginRequest,
    PasswordHasher,
    RegisterRequest,
    User,
    UserSession,
    normalize_email,
)
from ai_companion.domain.dashboard import DashboardRepository
from ai_companion.domain.errors import ConflictError, UnauthorizedError, ValidationError
from ai_companion.domain.memory import MemoryRepository


class AuthService:
    def __init__(
        self,
        *,
        auth_repo: AuthRepository,
        dashboard_repo: DashboardRepository,
        memory_repo: MemoryRepository,
        hasher: PasswordHasher,
        token_generator: Callable[[], str],
        token_hasher: Callable[[str], str],
        session_ttl_days: int = 14,
    ) -> None:
        self._auth_repo = auth_repo
        self._dashboard_repo = dashboard_repo
        self._memory_repo = memory_repo
        self._hasher = hasher
        self._token_generator = token_generator
        self._token_hasher = token_hasher
        self._session_ttl_days = session_ttl_days

    async def register(
        self,
        payload: RegisterRequest,
        *,
        now: datetime,
    ) -> tuple[User, str]:
        try:
            email = normalize_email(payload.email)
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc

        display_name = payload.display_name.strip()
        if not display_name:
            raise ValidationError("Display name cannot be empty.")

        existing = await self._auth_repo.get_user_by_email(email)
        if existing is not None:
            raise ConflictError("An account with this email already exists.")

        user = await self._auth_repo.create_user(
            user_id=str(uuid.uuid4()),
            email=email,
            display_name=display_name,
            password_hash=self._hasher.hash(payload.password),
            created_at=now,
        )
        await self._dashboard_repo.create_space(
            space_id=str(uuid.uuid4()),
            user_id=user.id,
            name="Home",
            position=0,
            created_at=now,
        )
        await self._memory_repo.upsert_memory(
            user_id=user.id,
            category="profile",
            content_md="",
            updated_at=now,
        )
        raw_token = await self._issue_session(user.id, now=now)
        return user, raw_token

    async def login(
        self,
        payload: LoginRequest,
        *,
        now: datetime,
    ) -> tuple[User, str]:
        try:
            email = normalize_email(payload.email)
        except ValueError as exc:
            raise UnauthorizedError("Invalid email or password.") from exc

        stored = await self._auth_repo.get_user_by_email(email)
        if stored is None or not self._hasher.verify(payload.password, stored.password_hash):
            raise UnauthorizedError("Invalid email or password.")

        raw_token = await self._issue_session(stored.id, now=now)
        user = User(
            id=stored.id,
            email=stored.email,
            display_name=stored.display_name,
            created_at=stored.created_at,
        )
        return user, raw_token

    async def authenticate(self, raw_token: str | None, *, now: datetime) -> User:
        if not raw_token:
            raise UnauthorizedError("Authentication required.")
        token_hash = self._token_hasher(raw_token)
        user = await self._auth_repo.get_user_by_session_hash(token_hash, now=now)
        if user is None:
            raise UnauthorizedError("Session expired or invalid.")
        return user

    async def logout(self, raw_token: str | None) -> None:
        if not raw_token:
            return
        await self._auth_repo.delete_session(self._token_hasher(raw_token))

    async def _issue_session(self, user_id: str, *, now: datetime) -> str:
        raw_token = self._token_generator()
        session = UserSession(
            token_hash=self._token_hasher(raw_token),
            user_id=user_id,
            expires_at=now + timedelta(days=self._session_ttl_days),
            created_at=now,
        )
        await self._auth_repo.create_session(session)
        return raw_token
