from datetime import datetime
from typing import Protocol

from pydantic import BaseModel, Field


class User(BaseModel):
    id: str
    email: str
    display_name: str
    created_at: datetime


class UserWithPassword(User):
    password_hash: str


class UserSession(BaseModel):
    token_hash: str
    user_id: str
    expires_at: datetime
    created_at: datetime


class RegisterRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=8, max_length=128)
    display_name: str = Field(min_length=1, max_length=80)


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=128)


class AuthResponse(BaseModel):
    user: User


def normalize_email(raw_email: str) -> str:
    cleaned = raw_email.strip().lower()
    if "@" not in cleaned or "." not in cleaned.split("@", maxsplit=1)[1]:
        raise ValueError("Enter a valid email address.")
    return cleaned


class PasswordHasher(Protocol):
    def hash(self, password: str) -> str: ...
    def verify(self, password: str, password_hash: str) -> bool: ...


class AuthRepository(Protocol):
    async def get_user_by_email(self, email: str) -> UserWithPassword | None: ...
    async def get_user_by_id(self, user_id: str) -> User | None: ...
    async def create_user(
        self,
        *,
        user_id: str,
        email: str,
        display_name: str,
        password_hash: str,
        created_at: datetime,
    ) -> User: ...
    async def create_session(self, session: UserSession) -> None: ...
    async def get_user_by_session_hash(
        self,
        token_hash: str,
        *,
        now: datetime,
    ) -> User | None: ...
    async def delete_session(self, token_hash: str) -> None: ...
