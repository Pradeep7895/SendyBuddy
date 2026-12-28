from datetime import datetime
from typing import List, Optional, Dict, Any
from sqlalchemy.orm import Session
from backend.app.core.logger import logger
from backend.app.core.account_context import current_account
from backend.app.database.session import db_manager
from backend.app.models.task import TaskModel
from backend.app.core.exceptions import RepositoryUnavailableError

class TaskDatabase:
    """
    TaskDatabase class implementing CRUD operations for tasks in PostgreSQL.
    Uses the application database session.
    """
    def __init__(self, manager=None):
        self.manager = manager or db_manager

    @property
    def is_connected(self) -> bool:
        return self.manager.is_connected

    @property
    def using_fallback(self) -> bool:
        return self.manager.using_fallback

    def get_session(self) -> Session:
        return self.manager.get_session()

    def create_task(
        self,
        title: str,
        description: Optional[str] = None,
        owner: Optional[str] = None,
        due_date: Optional[datetime] = None,
        priority: str = "medium",
        status: str = "pending",
        email_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """Creates a new task in database."""
        account_id = current_account().subject
        session = self.get_session()
        try:
            task = TaskModel(
                account_id=account_id,
                title=title,
                description=description,
                owner=owner,
                due_date=due_date,
                priority=priority.lower() if priority else "medium",
                status=status.lower() if status else "pending",
                email_id=email_id
            )
            session.add(task)
            session.commit()
            session.refresh(task)
            logger.info('Task created successfully')
            return task.to_dict()
        except Exception as e:
            session.rollback()
            logger.error('Error creating task')
            raise
        finally:
            session.close()

    def get_all_tasks(
        self,
        status: Optional[str] = None,
        owner: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """Retrieves all tasks with optional filtering by status and owner."""
        account_id = current_account().subject
        session = self.get_session()
        try:
            query = session.query(TaskModel).filter(TaskModel.account_id == account_id)
            if status:
                query = query.filter(TaskModel.status == status.lower())
            if owner:
                query = query.filter(TaskModel.owner.ilike(f"%{owner}%"))
            tasks = query.order_by(TaskModel.created_at.desc()).all()
            return [t.to_dict() for t in tasks]
        except Exception as e:
            logger.error('Error fetching tasks')
            raise RepositoryUnavailableError("Tasks are temporarily unavailable.") from None
        finally:
            session.close()

    def get_task_by_id(self, task_id: int) -> Optional[Dict[str, Any]]:
        """Retrieves a single task by its ID."""
        account_id = current_account().subject
        session = self.get_session()
        try:
            task = session.query(TaskModel).filter(TaskModel.account_id == account_id).filter(TaskModel.id == task_id).first()
            return task.to_dict() if task else None
        except Exception as e:
            logger.error('Error retrieving')
            raise RepositoryUnavailableError("Task could not be retrieved.") from None
        finally:
            session.close()

    def update_task(self, task_id: int, **update_fields) -> Optional[Dict[str, Any]]:
        """Updates task fields: title, description, owner, due_date, priority, status."""
        account_id = current_account().subject
        session = self.get_session()
        try:
            task = session.query(TaskModel).filter(TaskModel.account_id == account_id).filter(TaskModel.id == task_id).first()
            if not task:
                logger.warning('Operation failed')
                return None

            for key, value in update_fields.items():
                if key in {"title", "description", "owner", "due_date", "priority", "status"} and (value is not None or key in {"description", "owner", "due_date"}):
                    setattr(task, key, value)

            session.commit()
            session.refresh(task)
            return task.to_dict()
        except Exception as e:
            session.rollback()
            logger.error('Error updating')
            raise
        finally:
            session.close()

    def delete_task(self, task_id: int) -> bool:
        """Deletes a task by ID."""
        account_id = current_account().subject
        session = self.get_session()
        try:
            task = session.query(TaskModel).filter(TaskModel.account_id == account_id).filter(TaskModel.id == task_id).first()
            if not task:
                logger.warning('Operation failed')
                return False

            session.delete(task)
            session.commit()
            return True
        except Exception as e:
            session.rollback()
            logger.error('Error deleting')
            raise RepositoryUnavailableError("Task could not be deleted.") from None
        finally:
            session.close()

# Alias for clean architecture
TaskRepository = TaskDatabase

# Singleton instance
task_db = TaskDatabase()

