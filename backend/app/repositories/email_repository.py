from datetime import datetime, timezone
from typing import List, Optional, Dict, Any
from sqlalchemy.orm import Session
from sqlalchemy import func
from backend.app.core.logger import logger
from backend.app.core.account_context import current_account
from backend.app.database.session import db_manager
from backend.app.models.email import EmailModel, DeletedEmailModel

class EmailRepository:
    """
    EmailRepository manages CRUD operations and persistence for emails in PostgreSQL (or SQLite fallback).
    Guarantees that all outbound and inbound emails are persisted and queryable by folder.
    """
    def __init__(self, manager=None):
        self.manager = manager or db_manager

    @property
    def is_connected(self) -> bool:
        return self.manager.is_connected

    def get_session(self) -> Session:
        return self.manager.get_session()

    def create_email(
        self,
        recipient: str,
        subject: str,
        body: str,
        sender: str = "me",
        folder: str = "sent",
        status: str = "sent",
        thread_id: Optional[str] = None,
        message_id: Optional[str] = None,
        in_reply_to: Optional[str] = None,
        snippet: Optional[str] = None
    ) -> Dict[str, Any]:
        """Creates and stores an email in the database."""
        account_id = current_account().subject
        session = self.get_session()
        try:
            clean_body = body.strip() if body else ""
            clean_snippet = snippet or (clean_body.replace("\n", " ")[:150] + "..." if len(clean_body) > 150 else clean_body)
            clean_preview = clean_body.replace("\n", " ")[:200] + "..." if len(clean_body) > 200 else clean_body

            email = EmailModel(
                account_id=account_id,
                recipient=recipient.strip(),
                subject=subject.strip() if subject else "(No Subject)",
                body=clean_body,
                sender=sender.strip() if sender else "me",
                folder=folder.strip().lower(),
                status=status.strip().lower(),
                thread_id=thread_id,
                message_id=message_id,
                in_reply_to=in_reply_to,
                snippet=clean_snippet,
                preview=clean_preview,
                created_at=datetime.now(timezone.utc)
            )
            session.add(email)
            session.commit()
            session.refresh(email)
            logger.info('Email successfully saved to database')
            return email.to_dict()
        except Exception as e:
            session.rollback()
            logger.error('Failed to persist email to database')
            raise
        finally:
            session.close()

    def get_emails_by_folder(self, folder: str = "sent", limit: int = 50, *, local_only=False, before=None) -> List[Dict[str, Any]]:
        """Retrieves emails for a given folder ordered by creation date descending."""
        account_id = current_account().subject
        session = self.get_session()
        try:
            records = (
                session.query(EmailModel)
                .filter(EmailModel.account_id == account_id, func.lower(EmailModel.folder) == folder.strip().lower())
                .filter(EmailModel.message_id.is_(None) if local_only else True)
                .filter(EmailModel.id < before if before else True)
                .order_by(EmailModel.id.desc())
                .limit(limit)
                .all()
            )
            return [e.to_dict() for e in records]
        except Exception as e:
            logger.error('Error querying emails for folder')
            raise
        finally:
            session.close()

    def get_email_by_id(self, email_id: int) -> Optional[Dict[str, Any]]:
        """Retrieves an email by primary key."""
        account_id = current_account().subject
        session = self.get_session()
        try:
            record = session.query(EmailModel).filter(EmailModel.account_id == account_id, EmailModel.id == email_id).first()
            return record.to_dict() if record else None
        except Exception as e:
            logger.error('Error fetching email')
            return None
        finally:
            session.close()

    def get_folder_counts(self, *, local_only=False) -> Dict[str, int]:
        """Returns email count per folder from database."""
        account_id = current_account().subject
        session = self.get_session()
        counts: Dict[str, int] = {}
        try:
            results = (
                session.query(EmailModel.folder, func.count(EmailModel.id))
                .filter(EmailModel.account_id == account_id)
                .filter(EmailModel.message_id.is_(None) if local_only else True)
                .group_by(EmailModel.folder)
                .all()
            )
            for f, count in results:
                counts[f.lower()] = count
            return counts
        except Exception as e:
            logger.error('Error fetching folder counts')
            raise
        finally:
            session.close()

    def delete_email(self, email_id: int) -> bool:
        """Deletes an email by primary key."""
        account_id = current_account().subject
        session = self.get_session()
        try:
            record = session.query(EmailModel).filter(EmailModel.account_id == account_id, EmailModel.id == email_id).first()
            if record:
                session.delete(record)
                session.commit()
                return True
            return False
        except Exception as e:
            session.rollback()
            logger.error('Error deleting email')
            return False
        finally:
            session.close()

    def update_email_folder(self, email_id: int, new_folder: str) -> bool:
        """Moves an email to a new folder (e.g. 'trash') in the database."""
        account_id = current_account().subject
        session = self.get_session()
        try:
            record = session.query(EmailModel).filter(EmailModel.account_id == account_id, EmailModel.id == email_id).first()
            if record:
                record.folder = new_folder.strip().lower()
                session.commit()
                return True
            return False
        except Exception as e:
            session.rollback()
            logger.error('Error updating folder for email')
            return False
        finally:
            session.close()

    def restore_email(self, email_id: int, default_folder: str = "inbox") -> bool:
        """Restores an email from trash back to inbox (or sent if sender was 'me')."""
        account_id = current_account().subject
        session = self.get_session()
        try:
            record = session.query(EmailModel).filter(EmailModel.account_id == account_id, EmailModel.id == email_id).first()
            if record:
                target = default_folder
                if record.sender == "me" and default_folder == "inbox":
                    target = "sent"
                record.folder = target
                session.commit()
                return True
            return False
        except Exception as e:
            session.rollback()
            logger.error('Error restoring email')
            return False
        finally:
            session.close()

    def empty_trash(self) -> int:
        """Permanently deletes all emails currently in the trash folder."""
        account_id = current_account().subject
        session = self.get_session()
        try:
            count = session.query(EmailModel).filter(EmailModel.account_id == account_id, func.lower(EmailModel.folder) == "trash").delete(synchronize_session=False)
            session.commit()
            return count
        except Exception as e:
            session.rollback()
            logger.error('Error emptying database trash')
            return 0
        finally:
            session.close()

    def mark_email_deleted(self, email_ids: List[str]) -> None:
        """Records email IDs as permanently deleted in database."""
        if not email_ids:
            return
        account_id = current_account().subject
        session = self.get_session()
        try:
            for eid in email_ids:
                eid_clean = str(eid).strip()
                if not eid_clean:
                    continue
                exists = session.query(DeletedEmailModel).filter(DeletedEmailModel.account_id == account_id, DeletedEmailModel.email_id == eid_clean).first()
                if not exists:
                    session.add(DeletedEmailModel(account_id=account_id, email_id=eid_clean))
            session.commit()
        except Exception as e:
            session.rollback()
            logger.error('Error marking email IDs as deleted in database')
        finally:
            session.close()

    def get_deleted_email_ids(self) -> set:
        """Returns set of all permanently deleted email IDs."""
        account_id = current_account().subject
        session = self.get_session()
        try:
            records = session.query(DeletedEmailModel.email_id).filter(DeletedEmailModel.account_id == account_id).all()
            return {r[0] for r in records}
        except Exception as e:
            logger.error('Error retrieving deleted email IDs')
            return set()
        finally:
            session.close()

    def unmark_email_deleted(self, email_ids: List[str]) -> None:
        """Removes email IDs from deleted registry (e.g. when restored)."""
        if not email_ids:
            return
        account_id = current_account().subject
        session = self.get_session()
        try:
            session.query(DeletedEmailModel).filter(DeletedEmailModel.account_id == account_id, DeletedEmailModel.email_id.in_(email_ids)).delete(synchronize_session=False)
            session.commit()
        except Exception as e:
            session.rollback()
            logger.error('Error unmarking deleted email IDs')
        finally:
            session.close()

email_db = EmailRepository()


