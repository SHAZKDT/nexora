"""Request identity and permissions.

Every API request (except signing in) needs a valid session cookie; `authorize`, applied to the
whole API router, checks the route against app.core.permissions. Routes receive the signed-in
user, or their email as `actor` for audit logs.
"""

import re
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session
from starlette.routing import compile_path

from app.core.permissions import PUBLIC_ROUTES, permissions_for, required_permission
from app.db.session import get_db
from app.services.auth_service import AuthService, CurrentUser, Forbidden, NotAuthenticated

SESSION_COOKIE = "nexora_session"
# Allowed while the user must still replace a password an administrator chose.
_PASSWORD_CHANGE_ROUTES = {("POST", "/api/auth/password"), ("POST", "/api/auth/logout")}


def get_optional_user(request: Request, db: Annotated[Session, Depends(get_db)]) -> CurrentUser | None:
    user = AuthService(db).user_for_token(request.cookies.get(SESSION_COOKIE))
    request.state.user = user
    return user


OptionalUser = Annotated[CurrentUser | None, Depends(get_optional_user)]


def get_current_user(user: OptionalUser) -> CurrentUser:
    if user is None:
        raise NotAuthenticated("Sign in to continue.", reason="not_signed_in")
    return user


def _route_table(app) -> list[tuple[str, re.Pattern[str], str]]:  # noqa: ANN001
    """(method, regex, template) for every API route, literal paths before parameterised ones."""
    table = getattr(app.state, "route_table", None)
    if table is None:
        table = [
            (method.upper(), compile_path(path)[0], path)
            for path, operations in app.openapi()["paths"].items()
            for method in operations
        ]
        table.sort(key=lambda row: row[2].count("{"))
        app.state.route_table = table
    return table


def _route_path(request: Request) -> str:
    """The route template (e.g. /api/companies/{company_id}) for this method and URL."""
    for method, regex, template in _route_table(request.app):
        if method == request.method and regex.match(request.url.path):
            return template
    return request.url.path


def authorize(request: Request, user: OptionalUser) -> None:
    """The signed-in user must hold the permission this route needs (unlisted writes are refused)."""
    path = _route_path(request)
    key = (request.method, path)
    if key in PUBLIC_ROUTES:
        return
    if user is None:
        raise NotAuthenticated("Sign in to continue.", reason="not_signed_in")
    needed = required_permission(request.method, path)
    if needed is None or needed not in permissions_for(user.role):
        raise Forbidden("Your role does not allow this action.", reason="forbidden", needed=str(needed))
    if user.must_change_password and request.method not in {"GET", "HEAD"} and key not in _PASSWORD_CHANGE_ROUTES:
        raise Forbidden("Choose a new password first.", reason="password_change_required")


def get_actor(user: Annotated[CurrentUser, Depends(get_current_user)]) -> str:
    """Identity recorded in audit logs: the signed-in user's email."""
    return user.email
