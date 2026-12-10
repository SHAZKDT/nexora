import re
import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from app.models.enums import UserRole

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
Password = Annotated[str, Field(min_length=1, max_length=256)]


class LoginRequest(BaseModel):
    email: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=320)]
    password: Password


class Me(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    role: UserRole
    must_change_password: bool
    permissions: list[str]


class PasswordChange(BaseModel):
    current_password: Password
    new_password: Password


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    full_name: str
    role: UserRole
    is_active: bool
    must_change_password: bool
    last_login_at: datetime | None
    locked_until: datetime | None
    created_at: datetime


_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class UserCreate(BaseModel):
    email: Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, max_length=320)]
    full_name: Name
    role: UserRole = UserRole.SALES
    # A temporary password: the user must choose their own at first sign-in.
    password: Password

    @field_validator("email")
    @classmethod
    def _email(cls, value: str) -> str:
        if not _EMAIL.match(value):
            raise ValueError("Enter a valid email address")
        return value


class UserUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: Name | None = None
    role: UserRole | None = None
    is_active: bool | None = None


class PasswordReset(BaseModel):
    password: Password


class OrganizationProfileBody(BaseModel):
    company_name: Name
    website: Annotated[str | None, Field(max_length=2048)] = None
    description: Annotated[str | None, Field(max_length=5000)] = None
    value_proposition: Annotated[str | None, Field(max_length=3000)] = None
    target_markets: Annotated[str | None, Field(max_length=2000)] = None

    @field_validator("website", "description", "value_proposition", "target_markets", mode="before")
    @classmethod
    def _blank(cls, value: object) -> object:
        return value.strip() or None if isinstance(value, str) else value


class OrganizationProfileRead(OrganizationProfileBody):
    model_config = ConfigDict(from_attributes=True)

    updated_by: str | None
    updated_at: datetime
