import re
from backend.app.services.operations import complete, digest, reserve
from fastapi import APIRouter, HTTPException, Query, status
from backend.app.core.logger import logger
from backend.app.schemas.email import (
    ProcessEmailRequest,
    ComposeDraftRequest,
    SendEmailRequest,
    TrashEmailsRequest,
    RestoreEmailsRequest,
    DeleteEmailsRequest
)
from backend.app.services.gmail_service import get_gmail_service
from backend.app.services.email_processor import email_processor
from backend.app.services.action_approval import register_proposals
from backend.app.agents.smart_reply_generator import smart_reply_generator
from backend.app.repositories.email_repository import email_db

router = APIRouter(prefix="/api", tags=["Emails & AI Processing"])

def get_folder_emails_combined(folder: str, limit: int = 100, force_refresh: bool = False):
    """
    Unified single source of truth for fetching folder emails.
    Merges database-stored emails with Gmail API,
    guaranteeing that folder counts and mailbox lists are 100% synchronized.
    """
    deleted_ids = set()
    try:
        deleted_ids = email_db.get_deleted_email_ids()
    except Exception as ex_d:
        logger.warning('Error reading deleted email IDs')

    def is_deleted(item: dict) -> bool:
        if not deleted_ids:
            return False
        eid = str(item.get("id") or "")
        mid = str(item.get("message_id_header") or "")
        db_id = str(item.get("db_id") or "")
        return eid in deleted_ids or mid in deleted_ids or f"db-{db_id}" in deleted_ids

    # 1. Fetch from database (recent user/AI sent messages, drafts, etc.)
    db_emails = email_db.get_emails_by_folder(folder=folder, limit=limit)

    # 2. Fetch from Gmail API with TTL caching
    service_emails = get_gmail_service().fetch_emails(folder=folder, max_results=limit, force_refresh=force_refresh)

    # 3. Combine: database records take priority at the top
    seen_ids = set()
    combined_emails = []

    for e in db_emails:
        if is_deleted(e):
            continue
        ident = e.get("id") or e.get("message_id_header")
        if ident not in seen_ids:
            seen_ids.add(ident)
            combined_emails.append(e)

    for e in service_emails:
        if is_deleted(e):
            continue
        ident = e.get("id") or e.get("message_id_header")
        if ident not in seen_ids:
            seen_ids.add(ident)
            combined_emails.append(e)

    return combined_emails[:limit]

@router.get("/emails")
async def get_emails(
    folder: str = Query("inbox", pattern="^(inbox|sent|drafts|spam|trash)$"),
    limit: int = Query(50, ge=1, le=100),
    refresh: bool = Query(False)
):
    """Fetch emails by folder: merges database-stored emails with Gmail API."""
    try:
        emails = get_folder_emails_combined(folder=folder, limit=limit, force_refresh=refresh)
        return {"folder": folder, "emails": emails, "count": len(emails)}
    except Exception as e:
        logger.error('Failed to fetch emails for folder')
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to fetch emails."
        )

def resolve_owned_email(email_id: str):
    """Resolve an ID only within the authenticated mailbox and database partition."""
    if email_id.startswith("db-") or email_id.isdigit():
        local_id = email_id.removeprefix("db-")
        record = email_db.get_email_by_id(int(local_id)) if local_id.isdigit() else None
        if record:
            record["has_full_body"] = True
            return record
        if email_id.startswith("db-"):
            raise HTTPException(status_code=404, detail="Email not found.")

    gmail = get_gmail_service()
    full_email = gmail.get_email_full(email_id)
    if full_email:
        return {**full_email, "has_full_body": True}
    for folder in ["inbox", "sent", "drafts", "spam", "trash"]:
        for item in gmail._folder_cache.get(folder, {}).get("emails", []):
            if item.get("id") == email_id:
                return item
    raise HTTPException(status_code=404, detail="Email not found.")


@router.get("/emails/{email_id}")
async def get_email_detail_endpoint(email_id: str):
    return {"email": resolve_owned_email(email_id)}


@router.get("/folder-counts")
async def get_folder_counts_endpoint():
    """Returns message counts across all mailboxes, identically matching the email lists."""
    try:
        folders = ["inbox", "sent", "drafts", "spam", "trash"]
        counts = {}
        for f in folders:
            folder_emails = get_folder_emails_combined(folder=f, limit=50)
            counts[f] = len(folder_emails)
        return {"counts": counts}
    except Exception as e:
        logger.error('Error calculating folder counts')
        raise HTTPException(503, "Mailbox counts are unavailable.") from None

@router.post("/process")
async def process_email_endpoint(payload: ProcessEmailRequest):
    """
    Analyze email and register reviewable proposals without executing them.
    """
    try:
        email_to_process = payload.email_data
        supplied_id = str(email_to_process.get("id")) if email_to_process and email_to_process.get("id") else None
        if payload.email_id and supplied_id and payload.email_id != supplied_id:
            raise HTTPException(status_code=400, detail="Email identifiers do not match.")
        requested_id = payload.email_id or supplied_id
        if requested_id:
            email_to_process = resolve_owned_email(requested_id)
        if not email_to_process:
            raise HTTPException(status_code=400, detail="Either email_id or email_data must be provided.")
        if not requested_id:
            # An ad-hoc input has no verified mailbox thread or message identity.
            email_to_process = {k: v for k, v in email_to_process.items()
                                if k not in {"thread_id", "message_id_header"}}

        result = email_processor.process_email(
            email_data=email_to_process,
            auto_send=payload.auto_send
        )
        result["actions"]["proposals"] = register_proposals(
            result["email_id"], result["actions"]["proposals"]
        )
        return result

    except HTTPException:
        raise
    except Exception as e:
        logger.error('Processing error')
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error processing email."
        )

@router.post("/compose")
async def compose_email_endpoint(payload: ComposeDraftRequest):
    """Generate AI draft email based on subject, optional context notes, and length preference."""
    try:
        res = smart_reply_generator.compose_draft_from_subject(
            subject=payload.subject,
            recipient=payload.recipient,
            notes=payload.notes,
            length=payload.length or "medium"
        )
        return res
    except Exception as e:
        logger.error('Error drafting email')
        raise HTTPException(status_code=500, detail="Draft error.")

@router.post("/send")
async def send_email_endpoint(payload: SendEmailRequest):
    """
    Send composed email via Gmail API and persist to database in Sent folder.
    Guarantees that the email is saved in the database before returning success.
    """
    # 0. Validate recipient email(s) before attempting Gmail API dispatch
    raw_recipients = [r.strip() for r in re.split(r'[,;]', payload.to) if r.strip()]
    if not raw_recipients:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Recipient email address cannot be empty."
        )
    email_regex = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    for recipient in raw_recipients:
        if not email_regex.match(recipient):
            if "@" not in recipient:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Invalid recipient address. Check commas and dots."
                )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid email address format."
            )

    # Validate CC if provided
    if payload.cc:
        for c in [addr.strip() for addr in re.split(r'[,;]', payload.cc) if addr.strip()]:
            if not email_regex.match(c):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Invalid CC email address format."
                )

    # Validate BCC if provided
    if payload.bcc:
        for b in [addr.strip() for addr in re.split(r'[,;]', payload.bcc) if addr.strip()]:
            if not email_regex.match(b):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Invalid BCC email address format."
                )

    content = payload.model_dump(exclude={"request_id"})
    key, previous = reserve("send", payload.request_id or digest(content), content)
    if previous:
        return {**previous, "email": email_db.get_email_by_id(previous["db_id"])}
    try:
        dispatch_result = get_gmail_service().send_replies(
            to=payload.to,
            subject=payload.subject,
            body=payload.body,
            in_reply_to=payload.in_reply_to,
            thread_id=payload.thread_id,
            cc=payload.cc,
            bcc=payload.bcc,
            attachments=payload.attachments,
        )

        if dispatch_result.get("mode") != "live" or not dispatch_result.get("message_id"):
            raise RuntimeError("Unconfirmed Gmail delivery.")
        saved_email = email_db.create_email(
            recipient=payload.to,
            subject=payload.subject,
            body=payload.body,
            sender="me",
            folder="sent",
            status="sent",
            thread_id=payload.thread_id or dispatch_result.get("thread_id"),
            message_id=dispatch_result.get("message_id"),
            in_reply_to=payload.in_reply_to
        )

        get_gmail_service().invalidate_cache("sent")
        get_gmail_service().invalidate_cache("inbox")
        response = {
            "status": "sent",
            "message_id": dispatch_result.get("message_id") or saved_email.get("message_id"),
            "thread_id": dispatch_result.get("thread_id") or saved_email.get("thread_id"),
            "email": saved_email,
            "mode": dispatch_result.get("mode", "live")
        }
        complete(key, {"status": "sent", "message_id": response["message_id"],
                       "thread_id": response["thread_id"], "mode": "live", "db_id": saved_email["db_id"]})
        return response
    except Exception:
        raise HTTPException(502, "Delivery or local saving could not be confirmed. Check Gmail Sent before retrying.") from None


def handle_trash_email(email_id: str) -> bool:
    record = resolve_owned_email(email_id)
    if record.get("db_id") is not None:
        if not email_db.update_email_folder(record["db_id"], "trash"):
            raise HTTPException(status_code=404, detail="Email not found.")
        return True
    try:
        confirmed = get_gmail_service().trash_email(email_id)
    except Exception:
        confirmed = False
    if not confirmed:
        raise HTTPException(502, "Gmail did not confirm the change. Refresh the mailbox.")
    return True


@router.post("/emails/{email_id}/trash")
async def trash_email_endpoint(email_id: str):
    """Move a single email to Trash."""
    try:
        handle_trash_email(email_id)
        return {"status": "success", "message": f"Email '{email_id}' moved to trash.", "email_id": email_id}
    except HTTPException:
        raise
    except Exception as e:
        logger.error('Error moving email')
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to move email to trash."
        )

@router.post("/emails/trash")
async def trash_emails_batch_endpoint(payload: TrashEmailsRequest):
    """Move one or more emails to Trash."""
    try:
        ids_to_trash = []
        if payload.email_ids:
            ids_to_trash.extend(payload.email_ids)
        if payload.email_id and payload.email_id not in ids_to_trash:
            ids_to_trash.append(payload.email_id)

        if not ids_to_trash:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No email IDs provided to move to trash."
            )

        for eid in ids_to_trash:
            resolve_owned_email(eid)
        for eid in ids_to_trash:
            handle_trash_email(eid)

        return {
            "status": "success",
            "message": f"{len(ids_to_trash)} email(s) moved to trash.",
            "trashed_ids": ids_to_trash
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error('Error moving emails to trash')
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to move emails to trash."
        )

def handle_restore_email(email_id: str, target_folder: str = "inbox") -> bool:
    record = resolve_owned_email(email_id)
    if record.get("db_id") is not None:
        if not email_db.restore_email(record["db_id"], default_folder=target_folder):
            raise HTTPException(status_code=404, detail="Email not found.")
        return True
    try:
        confirmed = get_gmail_service().untrash_email(email_id, target_folder=target_folder)
    except Exception:
        confirmed = False
    if not confirmed:
        raise HTTPException(502, "Gmail did not confirm the change. Refresh the mailbox.")
    return True


def handle_delete_permanent(email_id: str) -> bool:
    record = resolve_owned_email(email_id)
    if record.get("db_id") is not None:
        if not email_db.delete_email(record["db_id"]):
            raise HTTPException(status_code=404, detail="Email not found.")
        email_db.mark_email_deleted([record["id"]])
        return True
    raise HTTPException(status_code=403, detail="Use Gmail Trash to permanently delete Gmail messages.")


@router.post("/emails/{email_id}/restore")
async def restore_email_endpoint(email_id: str, target_folder: str = "inbox"):
    """Restore a single email from Trash back to Inbox / target folder."""
    try:
        handle_restore_email(email_id, target_folder)
        return {
            "status": "success",
            "message": f"Email '{email_id}' restored to {target_folder}.",
            "email_id": email_id,
            "folder": target_folder
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error('Error restoring email')
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to restore email."
        )

@router.post("/emails/restore")
async def restore_emails_batch_endpoint(payload: RestoreEmailsRequest):
    """Restore one or more emails from Trash."""
    try:
        ids_to_restore = []
        if payload.email_ids:
            ids_to_restore.extend(payload.email_ids)
        if payload.email_id and payload.email_id not in ids_to_restore:
            ids_to_restore.append(payload.email_id)

        if not ids_to_restore:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No email IDs provided to restore."
            )

        target = payload.target_folder or "inbox"
        for eid in ids_to_restore:
            resolve_owned_email(eid)
        for eid in ids_to_restore:
            handle_restore_email(eid, target)

        return {
            "status": "success",
            "message": f"{len(ids_to_restore)} email(s) restored to {target}.",
            "restored_ids": ids_to_restore,
            "target_folder": target
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error('Error restoring emails')
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to restore emails."
        )

@router.delete("/emails/{email_id}")
@router.post("/emails/{email_id}/delete-permanent")
async def delete_email_permanent_endpoint(email_id: str):
    """Permanently delete an email."""
    try:
        handle_delete_permanent(email_id)
        return {
            "status": "success",
            "message": f"Email '{email_id}' permanently deleted.",
            "email_id": email_id
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error('Error deleting email')
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to permanently delete email."
        )

@router.post("/emails/delete-permanent")
async def delete_emails_permanent_batch_endpoint(payload: DeleteEmailsRequest):
    """Permanently delete selected emails."""
    try:
        ids_to_delete = []
        if payload.email_ids:
            ids_to_delete.extend(payload.email_ids)
        if payload.email_id and payload.email_id not in ids_to_delete:
            ids_to_delete.append(payload.email_id)

        if not ids_to_delete:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No email IDs provided for permanent deletion."
            )

        for eid in ids_to_delete:
            if resolve_owned_email(eid).get("db_id") is None:
                raise HTTPException(status_code=403, detail="Use Gmail Trash to permanently delete Gmail messages.")
        for eid in ids_to_delete:
            handle_delete_permanent(eid)

        return {
            "status": "success",
            "message": f"{len(ids_to_delete)} email(s) permanently deleted.",
            "deleted_ids": ids_to_delete
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error('Error permanently deleting emails')
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to permanently delete emails."
        )

@router.delete("/emails/trash/empty")
@router.post("/emails/trash/empty")
async def empty_trash_endpoint():
    raise HTTPException(status_code=403, detail="Open Gmail Trash to empty your mailbox trash.")
