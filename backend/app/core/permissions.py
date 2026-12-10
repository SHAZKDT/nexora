"""Who may do what. One table, checked for every API request (app.api.deps.authorize).

Roles (app.models.enums.UserRole):
- sales: research companies and work on opportunities.
- manager: also the ICP, our products, recalculation, deleting companies and the organization profile.
- admin: also user management.

Every signed-in user may read. Every non-GET route must appear in ROUTE_PERMISSIONS; a test fails
when one is missing, and an unlisted route is refused.
"""

import enum

from app.models.enums import UserRole


class Permission(enum.StrEnum):
    READ = "read"
    RESEARCH = "research"  # companies, imports, crawls, AI research, opportunity discovery, review
    MANAGE_ICP = "manage_icp"  # ICP versions, products, recalculation
    DELETE_COMPANIES = "delete_companies"
    MANAGE_SETTINGS = "manage_settings"  # organization profile, worker ping
    MANAGE_USERS = "manage_users"


ROLE_PERMISSIONS: dict[UserRole, frozenset[Permission]] = {
    UserRole.SALES: frozenset({Permission.READ, Permission.RESEARCH}),
    UserRole.MANAGER: frozenset(
        {
            Permission.READ,
            Permission.RESEARCH,
            Permission.MANAGE_ICP,
            Permission.DELETE_COMPANIES,
            Permission.MANAGE_SETTINGS,
        }
    ),
    UserRole.ADMIN: frozenset(Permission),
}

P = Permission
ROUTE_PERMISSIONS: dict[tuple[str, str], Permission] = {
    # companies and websites
    ("POST", "/api/companies"): P.RESEARCH,
    ("PATCH", "/api/companies/{company_id}"): P.RESEARCH,
    ("DELETE", "/api/companies/{company_id}"): P.DELETE_COMPANIES,
    ("POST", "/api/companies/bulk"): P.RESEARCH,
    ("POST", "/api/companies/{company_id}/websites"): P.RESEARCH,
    ("PATCH", "/api/companies/{company_id}/websites/{website_id}"): P.RESEARCH,
    ("DELETE", "/api/companies/{company_id}/websites/{website_id}"): P.RESEARCH,
    # imports, crawling, research, opportunities
    ("POST", "/api/imports"): P.RESEARCH,
    ("POST", "/api/imports/{import_id}/confirm"): P.RESEARCH,
    ("POST", "/api/companies/{company_id}/crawl"): P.RESEARCH,
    ("POST", "/api/crawl-jobs/{job_id}/cancel"): P.RESEARCH,
    ("POST", "/api/companies/{company_id}/research"): P.RESEARCH,
    ("POST", "/api/companies/{company_id}/opportunities/discover"): P.RESEARCH,
    ("PATCH", "/api/opportunities/{opportunity_id}"): P.RESEARCH,
    ("POST", "/api/opportunities/{opportunity_id}/review"): P.RESEARCH,
    ("POST", "/api/companies/{company_id}/qualify"): P.RESEARCH,
    # ICP and products
    ("POST", "/api/icp"): P.MANAGE_ICP,
    ("POST", "/api/icp/{icp_id}/activate"): P.MANAGE_ICP,
    ("POST", "/api/products"): P.MANAGE_ICP,
    ("PATCH", "/api/products/{product_id}"): P.MANAGE_ICP,
    ("DELETE", "/api/products/{product_id}"): P.MANAGE_ICP,
    ("POST", "/api/qualifications/recalculate"): P.MANAGE_ICP,
    # settings and system
    ("PUT", "/api/settings/organization"): P.MANAGE_SETTINGS,
    ("POST", "/api/system/worker-ping"): P.MANAGE_SETTINGS,
    # users
    ("GET", "/api/users"): P.MANAGE_USERS,
    ("POST", "/api/users"): P.MANAGE_USERS,
    ("PATCH", "/api/users/{user_id}"): P.MANAGE_USERS,
    ("POST", "/api/users/{user_id}/password"): P.MANAGE_USERS,
    # signed-in users act on their own account
    ("POST", "/api/auth/logout"): P.READ,
    ("POST", "/api/auth/password"): P.READ,
}

# Reachable without signing in.
PUBLIC_ROUTES = frozenset({("POST", "/api/auth/login")})


def permissions_for(role: UserRole | str) -> frozenset[Permission]:
    return ROLE_PERMISSIONS.get(UserRole(role), frozenset())


def required_permission(method: str, path: str) -> Permission | None:
    """The permission a route needs; None means unlisted (refused unless it is a GET)."""
    if (method, path) in ROUTE_PERMISSIONS:
        return ROUTE_PERMISSIONS[(method, path)]
    return Permission.READ if method in {"GET", "HEAD"} else None
