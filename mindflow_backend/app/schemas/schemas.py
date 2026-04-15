from datetime import datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict, field_validator
from app.models.models import Priority, TaskStatus, TaskWhen

class ORMBase(BaseModel):
    model_config = ConfigDict(from_attributes=True)

# ─── Auth Schemas ────────────────────────────────────────────────────────────
class RegisterRequest(BaseModel):
    email: str
    password: str
    first_name: Optional[str] = None

class LoginRequest(BaseModel):
    email: str
    password: str

class OAuthTokenRequest(BaseModel):
    provider: str  # "google" or "apple"
    token: str     # ID Token

class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: "UserResponse"

class UserResponse(ORMBase):
    id: int
    email: str
    first_name: str
    last_name: Optional[str] = None
    username: Optional[str] = None
    streak_days: int
    notifications_enabled: bool
    notification_hour: int
    created_at: datetime

# ─── Task Schemas ────────────────────────────────────────────────────────────
class TaskCreateRequest(BaseModel):
    title: str
    description: Optional[str] = None
    priority: Priority = Priority.medium
    when: TaskWhen = TaskWhen.today
    category: str = "Личное"
    due_date: Optional[datetime] = None

    @field_validator("title")
    @classmethod
    def title_not_empty(cls, v):
        if not v.strip(): raise ValueError("Title cannot be empty")
        return v.strip()

class TaskUpdateRequest(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    priority: Optional[Priority] = None
    status: Optional[TaskStatus] = None
    when: Optional[TaskWhen] = None
    category: Optional[str] = None
    due_date: Optional[datetime] = None

class TaskResponse(ORMBase):
    id: int
    title: str
    description: Optional[str]
    priority: Priority
    status: TaskStatus
    when: TaskWhen
    category: str
    due_date: Optional[datetime]
    created_at: datetime
    completed_at: Optional[datetime]

class TaskListResponse(BaseModel):
    items: list[TaskResponse]
    total: int
    done_count: int