"""
Tasks endpoints — full CRUD + bulk complete + stats helper.
Updated for Standalone App (JWT uses User Primary Key).
"""
from datetime import datetime, timezone
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.security import get_current_user_id
from app.db.session import get_db
from app.models.models import Priority, Task, TaskStatus, TaskWhen, User
from app.schemas.schemas import (
    TaskCreateRequest,
    TaskListResponse,
    TaskResponse,
    TaskUpdateRequest,
)
from app.services.streak import update_streak

router = APIRouter()

# ─── Helpers ─────────────────────────────────────────────────────────────────
async def _get_user(user_id: int, db: AsyncSession) -> User:
    """Получает пользователя по Primary Key (ID из JWT)."""
    user = await db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return user

async def _get_task(task_id: int, user_id: int, db: AsyncSession) -> Task:
    """Получает задачу только если она принадлежит пользователю."""
    result = await db.execute(
        select(Task).where(Task.id == task_id, Task.user_id == user_id)
    )
    task = result.scalar_one_or_none()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    return task

# ─── List ───────────────────────────────────────────────────────────────────
@router.get("", response_model=TaskListResponse, summary="List tasks")
async def list_tasks(
    when: Optional[TaskWhen]      = Query(None),
    priority: Optional[Priority]  = Query(None),
    status_: Optional[TaskStatus] = Query(None, alias="status"),
    category: Optional[str]       = Query(None),
    limit: int                    = Query(100, le=200),
    offset: int                   = Query(0),
    user_id: int                  = Depends(get_current_user_id), # Теперь это Primary Key
    db: AsyncSession              = Depends(get_db),
):
    # Проверяем существование пользователя (опционально, но безопасно)
    user = await _get_user(user_id, db)

    q = select(Task).where(Task.user_id == user.id)
    if when:      q = q.where(Task.when == when)
    if priority:  q = q.where(Task.priority == priority)
    if status_:   q = q.where(Task.status == status_)
    if category:  q = q.where(Task.category == category)

    # total count
    count_q = select(func.count()).select_from(q.subquery())
    total = (await db.execute(count_q)).scalar_one()

    # done count
    done_q = select(func.count()).select_from(
        q.where(Task.status == TaskStatus.done).subquery()
    )
    done_count = (await db.execute(done_q)).scalar_one()

    q = q.order_by(Task.created_at.desc()).limit(limit).offset(offset)
    items = (await db.execute(q)).scalars().all()

    return TaskListResponse(
        items=[TaskResponse.model_validate(t) for t in items],
        total=total,
        done_count=done_count,
    )

# ─── Create ─────────────────────────────────────────────────────────────────
@router.post("", response_model=TaskResponse, status_code=status.HTTP_201_CREATED, summary="Create task")
async def create_task(
    body: TaskCreateRequest,
    user_id: int     = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    user = await _get_user(user_id, db)
    task = Task(user_id=user.id, **body.model_dump())
    db.add(task)
    await db.flush()
    return TaskResponse.model_validate(task)

# ─── Get one ─────────────────────────────────────────────────────────────────
@router.get("/{task_id}", response_model=TaskResponse, summary="Get task by ID")
async def get_task(
    task_id: int,
    user_id: int = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    user = await _get_user(user_id, db)
    task = await _get_task(task_id, user.id, db)
    return TaskResponse.model_validate(task)

# ─── Update ──────────────────────────────────────────────────────────────────
@router.patch("/{task_id}", response_model=TaskResponse, summary="Update task")
async def update_task(
    task_id: int,
    body: TaskUpdateRequest,
    user_id: int = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    user = await _get_user(user_id, db)
    task = await _get_task(task_id, user.id, db)
    update_data = body.model_dump(exclude_unset=True)

    # When marking as done, record timestamp and update streak
    if update_data.get("status") == TaskStatus.done and task.status != TaskStatus.done:
        task.completed_at = datetime.now(timezone.utc)
        await update_streak(user, db)

    for field, value in update_data.items():
        setattr(task, field, value)

    return TaskResponse.model_validate(task)

# ─── Delete ──────────────────────────────────────────────────────────────────
@router.delete("/{task_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete task")
async def delete_task(
    task_id: int,
    user_id: int = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    user = await _get_user(user_id, db)
    task = await _get_task(task_id, user.id, db)
    await db.delete(task)

# ─── Bulk complete ───────────────────────────────────────────────────────────
@router.post("/bulk/complete", summary="Mark multiple tasks as done")
async def bulk_complete(
    task_ids: list[int],
    user_id: int = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    user = await _get_user(user_id, db)
    now = datetime.now(timezone.utc)
    updated = 0
    
    for tid in task_ids:
        result = await db.execute(
            select(Task).where(Task.id == tid, Task.user_id == user.id)
        )
        task = result.scalar_one_or_none()
        if task and task.status != TaskStatus.done:
            task.status = TaskStatus.done
            task.completed_at = now
            updated += 1
            
    if updated:
        await update_streak(user, db)

    return {"updated": updated}