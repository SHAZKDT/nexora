"""Sign-in, sessions and user administration."""

import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.permissions import permissions_for
from app.core.security import hash_password, new_session_token, password_problem, token_hash, verify_password
from app.db.base import utcnow
from app.models.enums import UserRole
from app.models.user import User, UserSession
from app.repositories.audit_repository import AuditRepository
from app.services.errors import ConflictError, InvalidFieldError, NotFoundError, ServiceError

logger = logging.getLogger(__name__)


class NotAuthenticated(ServiceError):
    status_code = 401


class Forbidden(ServiceError):
    status_code = 403


@dataclass(frozen=True)
class CurrentUser:
    id: uuid.UUID
    email: str
    full_name: str
    role: UserRole
    must_change_password: bool = False

    @property
    def permissions(self) -> list[str]:
        return sorted(p.value for p in permissions_for(self.role))


def _aware(value: datetime | None) -> datetime | None:
    # SQLite (tests) returns naive datetimes; PostgreSQL returns aware ones.
    if value is not None and value.tzinfo is None:
        from datetime import UTC

        return value.replace(tzinfo=UTC)
    return value


def _current(user: User) -> CurrentUser:
    return CurrentUser(user.id, user.email, user.full_name, UserRole(user.role), user.must_change_password)


INVALID_LOGIN = "Email or password is incorrect."


class AuthService:
    def __init__(self, session: Session, settings: Settings | None = None) -> None:
        self.session = session
        self.settings = settings or get_settings()
        self.audit = AuditRepository(session)

    # ---- sessions ------------------------------------------------------------------------------

    def login(self, email: str, password: str, *, user_agent: str | None) -> tuple[str, CurrentUser]:
        """Returns (session token, user). Wrong email and wrong password give the same answer."""
        email = email.strip().lower()
        user = self.session.scalars(select(User).where(User.email == email)).first()
        now = utcnow()
        locked = user is not None and user.locked_until is not None and _aware(user.locked_until) > now
        valid = verify_password(password, user.password_hash if user else None)
        if user is None or not user.is_active or locked or not valid:
            if user is not None and not locked and not valid:
                user.failed_login_count += 1
                if user.failed_login_count >= self.settings.login_max_failures:
                    user.locked_until = now + timedelta(minutes=self.settings.login_lockout_minutes)
                    user.failed_login_count = 0
                    self.audit.record(actor=email, action="auth.locked", entity_type="user", entity_id=str(user.id))
            self.audit.record(
                actor=email[:255],
                action="auth.login_failed",
                entity_type="user",
                entity_id=str(user.id) if user else None,
                details={"reason": "locked" if locked else "inactive" if user and not user.is_active else "invalid"},
            )
            self.session.commit()
            if locked:
                raise NotAuthenticated(
                    "Too many failed sign-ins. Try again later or ask an administrator.", reason="locked"
                )
            raise NotAuthenticated(INVALID_LOGIN, reason="invalid_credentials")

        token = new_session_token()
        self.session.add(
            UserSession(
                user_id=user.id,
                token_hash=token_hash(token),
                expires_at=now + timedelta(hours=self.settings.session_ttl_hours),
                last_seen_at=now,
                user_agent=(user_agent or "")[:300] or None,
            )
        )
        user.failed_login_count = 0
        user.locked_until = None
        user.last_login_at = now
        self.audit.record(actor=user.email, action="auth.login", entity_type="user", entity_id=str(user.id))
        self.session.execute(delete(UserSession).where(UserSession.expires_at < now))  # housekeeping
        self.session.commit()
        return token, _current(user)

    def user_for_token(self, token: str | None) -> CurrentUser | None:
        if not token:
            return None
        row = self.session.scalars(select(UserSession).where(UserSession.token_hash == token_hash(token))).first()
        if row is None:
            return None
        now = utcnow()
        idle_limit = now - timedelta(minutes=self.settings.session_idle_minutes)
        user = self.session.get(User, row.user_id)
        if _aware(row.expires_at) <= now or _aware(row.last_seen_at) < idle_limit or user is None or not user.is_active:
            self.session.delete(row)
            self.session.commit()
            return None
        if now - _aware(row.last_seen_at) > timedelta(minutes=1):
            row.last_seen_at = now
            self.session.commit()
        return _current(user)

    def logout(self, token: str | None, actor: CurrentUser) -> None:
        if token:
            self.session.execute(delete(UserSession).where(UserSession.token_hash == token_hash(token)))
        self.audit.record(actor=actor.email, action="auth.logout", entity_type="user", entity_id=str(actor.id))
        self.session.commit()

    def change_own_password(self, actor: CurrentUser, current: str, new: str, *, keep_token: str | None) -> None:
        user = self._user(actor.id)
        if not verify_password(current, user.password_hash):
            raise InvalidFieldError("current_password", "The current password is incorrect.")
        self._set_password(user, new, must_change=False)
        # Sign out everywhere else.
        stmt = delete(UserSession).where(UserSession.user_id == user.id)
        if keep_token:
            stmt = stmt.where(UserSession.token_hash != token_hash(keep_token))
        self.session.execute(stmt)
        self.audit.record(actor=user.email, action="auth.password_changed", entity_type="user", entity_id=str(user.id))
        self.session.commit()

    # ---- administration ------------------------------------------------------------------------

    def _user(self, user_id: uuid.UUID) -> User:
        user = self.session.get(User, user_id)
        if user is None:
            raise NotFoundError("User not found", user_id=user_id)
        return user

    def _set_password(self, user: User, password: str, *, must_change: bool) -> None:
        problem = password_problem(password, email=user.email)
        if problem:
            raise InvalidFieldError("password", problem)
        user.password_hash = hash_password(password)
        user.password_changed_at = utcnow()
        user.must_change_password = must_change
        user.failed_login_count = 0
        user.locked_until = None

    def list_users(self) -> list[User]:
        return list(self.session.scalars(select(User).order_by(func.lower(User.full_name), User.email)).all())

    def create_user(
        self, *, email: str, full_name: str, role: UserRole, password: str, actor: str, must_change: bool = True
    ) -> User:
        email = email.strip().lower()
        if self.session.scalars(select(User).where(User.email == email)).first():
            raise ConflictError("A user with this email already exists.", reason="duplicate_email")
        user = User(email=email, full_name=full_name.strip(), role=role, is_active=True)
        self._set_password(user, password, must_change=must_change)
        self.session.add(user)
        self.session.flush()
        self.audit.record(
            actor=actor, action="user.created", entity_type="user", entity_id=str(user.id), details={"role": role}
        )
        self.session.commit()
        return user

    def _active_admins(self) -> int:
        return (
            self.session.scalar(
                select(func.count()).select_from(User).where(User.role == UserRole.ADMIN, User.is_active.is_(True))
            )
            or 0
        )

    def update_user(self, user_id: uuid.UUID, changes: dict, *, actor: CurrentUser) -> User:
        user = self._user(user_id)
        losing_admin = (
            user.role == UserRole.ADMIN
            and user.is_active
            and (changes.get("role", user.role) != UserRole.ADMIN or changes.get("is_active", True) is False)
        )
        if losing_admin and self._active_admins() <= 1:
            raise ConflictError("At least one active administrator must remain.", reason="last_admin")
        if user.id == actor.id and changes.get("is_active") is False:
            raise ConflictError("You cannot deactivate your own account.", reason="self_deactivate")
        for key, value in changes.items():
            setattr(user, key, value)
        if changes.get("is_active") is False:
            self.session.execute(delete(UserSession).where(UserSession.user_id == user.id))
        self.audit.record(
            actor=actor.email,
            action="user.updated",
            entity_type="user",
            entity_id=str(user.id),
            details={k: str(v) for k, v in changes.items()},
        )
        self.session.commit()
        return user

    def reset_password(self, user_id: uuid.UUID, password: str, *, actor: CurrentUser) -> User:
        user = self._user(user_id)
        self._set_password(user, password, must_change=user.id != actor.id)
        self.session.execute(delete(UserSession).where(UserSession.user_id == user.id))
        self.audit.record(actor=actor.email, action="user.password_reset", entity_type="user", entity_id=str(user.id))
        self.session.commit()
        return user
