import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.api.deps import SESSION_COOKIE, get_current_user
from app.core.config import get_settings
from app.db.session import get_db
from app.schemas.auth import (
    LoginRequest,
    Me,
    PasswordChange,
    PasswordReset,
    UserCreate,
    UserRead,
    UserUpdate,
)
from app.services.auth_service import AuthService, CurrentUser

router = APIRouter(tags=["sign-in and users"])

DbSession = Annotated[Session, Depends(get_db)]
User = Annotated[CurrentUser, Depends(get_current_user)]


def _me(user: CurrentUser) -> Me:
    return Me(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        must_change_password=user.must_change_password,
        permissions=user.permissions,
    )


def _secure_cookie() -> bool:
    settings = get_settings()
    return (
        settings.session_cookie_secure
        if settings.session_cookie_secure is not None
        else settings.environment == "production"
    )


@router.post("/auth/login", response_model=Me, responses={401: {"description": "Wrong email or password, or locked"}})
def login(body: LoginRequest, request: Request, response: Response, db: DbSession) -> Me:
    """Sign in. Sets an httpOnly session cookie."""
    token, user = AuthService(db).login(body.email, body.password, user_agent=request.headers.get("user-agent"))
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=get_settings().session_ttl_hours * 3600,
        httponly=True,
        secure=_secure_cookie(),
        samesite="lax",
        path="/",
    )
    return _me(user)


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, response: Response, db: DbSession, user: User) -> Response:
    AuthService(db).logout(request.cookies.get(SESSION_COOKIE), user)
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    response.delete_cookie(SESSION_COOKIE, path="/")
    return response


@router.get("/auth/me", response_model=Me)
def me(user: User) -> Me:
    """The signed-in user, their role and permissions."""
    return _me(user)


@router.post("/auth/password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(body: PasswordChange, request: Request, db: DbSession, user: User) -> Response:
    """Change your own password. Other sessions are signed out."""
    AuthService(db).change_own_password(
        user, body.current_password, body.new_password, keep_token=request.cookies.get(SESSION_COOKIE)
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---- user administration (administrators) ------------------------------------------------------


@router.get("/users", response_model=list[UserRead])
def list_users(db: DbSession) -> list[UserRead]:
    return [UserRead.model_validate(u) for u in AuthService(db).list_users()]


@router.post("/users", response_model=UserRead, status_code=status.HTTP_201_CREATED)
def create_user(body: UserCreate, db: DbSession, user: User) -> UserRead:
    """Create a user with a temporary password; they choose their own at first sign-in."""
    created = AuthService(db).create_user(
        email=body.email, full_name=body.full_name, role=body.role, password=body.password, actor=user.email
    )
    return UserRead.model_validate(created)


@router.patch("/users/{user_id}", response_model=UserRead)
def update_user(user_id: uuid.UUID, body: UserUpdate, db: DbSession, user: User) -> UserRead:
    """Change name, role or active state. Deactivating signs the user out everywhere."""
    changes = body.model_dump(exclude_unset=True, exclude_none=True)
    return UserRead.model_validate(AuthService(db).update_user(user_id, changes, actor=user))


@router.post("/users/{user_id}/password", response_model=UserRead)
def reset_password(user_id: uuid.UUID, body: PasswordReset, db: DbSession, user: User) -> UserRead:
    """Set a temporary password (the user must change it) and sign them out everywhere."""
    return UserRead.model_validate(AuthService(db).reset_password(user_id, body.password, actor=user))
