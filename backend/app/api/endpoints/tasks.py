from typing import Optional
from fastapi import APIRouter, HTTPException, Query
from datetime import datetime
from backend.app.core.logger import logger
from backend.app.schemas.task import TaskCreate, TaskUpdate, Status
from backend.app.repositories.task_repository import task_db
from backend.app.api.endpoints.emails import resolve_owned_email

router = APIRouter(prefix="/api/tasks", tags=["Tasks Database"])

@router.get("")
def get_tasks(
    status_filter: Optional[Status] = Query(None, alias="status"),
    owner_filter: Optional[str] = Query(None, alias="owner", max_length=120)
):
    """Retrieve all tasks from PostgreSQL database."""
    try:
        tasks = task_db.get_all_tasks(status=status_filter, owner=owner_filter)
        return {"tasks": tasks, "count": len(tasks)}
    except Exception as e:
        logger.error('Database error in get_tasks')
        raise HTTPException(status_code=503, detail="Tasks are temporarily unavailable. Please retry.") from None

@router.post("")
def create_task_endpoint(task: TaskCreate):
    """Create task manually in database."""
    try:
        if task.email_id:
            resolve_owned_email(task.email_id)
        due_dt = datetime.fromisoformat(task.due_date.replace("Z", "+00:00")) if task.due_date else None

        created = task_db.create_task(
            title=task.title,
            description=task.description,
            owner=task.owner,
            due_date=due_dt,
            priority=task.priority or "medium",
            status=task.status or "pending",
            email_id=task.email_id
        )
        return {"task": created}
    except HTTPException:
        raise
    except Exception as e:
        logger.error('Error creating task')
        raise HTTPException(status_code=500, detail="Could not create task.")

@router.put("/{task_id}")
def update_task_endpoint(task_id: int, updates: TaskUpdate):
    """Update task by ID."""
    try:
        update_data = updates.model_dump(exclude_unset=True)
        if "due_date" in update_data and update_data["due_date"]:
            update_data["due_date"] = datetime.fromisoformat(update_data["due_date"].replace("Z", "+00:00"))

        updated = task_db.update_task(task_id, **update_data)
        if not updated:
            raise HTTPException(status_code=404, detail="Task not found")
        return {"task": updated}
    except HTTPException:
        raise
    except Exception as e:
        logger.error('Error updating task')
        raise HTTPException(status_code=500, detail="Could not update task.")

@router.delete("/{task_id}")
def delete_task_endpoint(task_id: int):
    """Delete task by ID."""
    try:
        success = task_db.delete_task(task_id)
        if not success:
            raise HTTPException(status_code=404, detail="Task not found")
        return {"status": "deleted", "id": task_id}
    except HTTPException:
        raise
    except Exception as e:
        logger.error('Error deleting task')
        raise HTTPException(status_code=500, detail="Could not delete task.")

