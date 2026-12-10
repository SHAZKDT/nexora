"""Administration commands.

Create the first administrator (there is no default account or password):

    docker compose exec backend python -m app.cli create-user --email you@example.com --name "Your Name" --role admin

The password is asked for interactively (or read from the NEXORA_NEW_PASSWORD environment variable
for scripted setups) and is never printed.
"""

import argparse
import getpass
import os
import sys

from app.db.session import get_sessionmaker
from app.models.enums import UserRole
from app.services.auth_service import AuthService
from app.services.errors import ServiceError


def _password() -> str:
    from_env = os.environ.get("NEXORA_NEW_PASSWORD")
    if from_env:
        return from_env
    first = getpass.getpass("Password (at least 12 characters): ")
    if first != getpass.getpass("Repeat the password: "):
        sys.exit("The passwords do not match.")
    return first


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create-user", help="Create a user who can sign in")
    create.add_argument("--email", required=True)
    create.add_argument("--name", required=True)
    create.add_argument("--role", choices=[r.value for r in UserRole], default=UserRole.SALES.value)
    reset = commands.add_parser("set-password", help="Set a user's password (e.g. a locked-out administrator)")
    reset.add_argument("--email", required=True)
    args = parser.parse_args(argv)

    with get_sessionmaker()() as session:
        service = AuthService(session)
        try:
            if args.command == "create-user":
                user = service.create_user(
                    email=args.email,
                    full_name=args.name,
                    role=UserRole(args.role),
                    password=_password(),
                    actor="cli",
                    must_change=False,
                )
                print(f"Created {user.role} {user.email}.")
            else:
                from sqlalchemy import select

                from app.models.user import User

                user = session.scalars(select(User).where(User.email == args.email.strip().lower())).first()
                if user is None:
                    sys.exit("No user with that email.")
                service._set_password(user, _password(), must_change=False)  # noqa: SLF001
                session.commit()
                print(f"Password set for {user.email}.")
        except ServiceError as exc:
            sys.exit(f"Error: {exc.message}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
