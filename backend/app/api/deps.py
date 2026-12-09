from fastapi import Request


def get_actor(request: Request) -> str:
    """Identity recorded in audit logs.

    Authentication is introduced in a later phase; until then every request is "anonymous".
    Keeping this as a dependency means routes won't change when real identities arrive.
    """
    return getattr(request.state, "actor", None) or "anonymous"
