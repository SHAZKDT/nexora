"""Domain errors raised by services and mapped to HTTP responses in app.main."""

import uuid


class ServiceError(Exception):
    status_code = 400

    def __init__(self, message: str, **extra: object) -> None:
        super().__init__(message)
        self.message = message
        self.extra = extra

    def to_detail(self) -> dict:
        return {
            "message": self.message,
            **{k: str(v) if isinstance(v, uuid.UUID) else v for k, v in self.extra.items()},
        }


class NotFoundError(ServiceError):
    status_code = 404


class ConflictError(ServiceError):
    status_code = 409


class InvalidFieldError(ServiceError):
    status_code = 422

    def __init__(self, field: str, message: str) -> None:
        super().__init__(message, field=field)
