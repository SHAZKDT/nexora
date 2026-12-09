from typing import Literal

from pydantic import BaseModel

CheckStatus = Literal["ok", "degraded", "down"]


class ComponentStatus(BaseModel):
    status: CheckStatus
    detail: str | None = None


class SystemStatus(BaseModel):
    status: CheckStatus
    version: str
    environment: str
    components: dict[str, ComponentStatus]


class TaskSubmitted(BaseModel):
    task_id: str


class TaskState(BaseModel):
    task_id: str
    state: str
    result: dict | None = None
