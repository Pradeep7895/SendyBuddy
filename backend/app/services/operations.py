import hashlib
import json

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError

from backend.app.core.account_context import current_account
from backend.app.database.session import db_manager
from backend.app.models.ai_action import OperationClaim


def digest(value):
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def reserve(kind, identity, payload):
    key = digest([current_account().subject, kind, identity])
    fingerprint = digest(payload)
    with db_manager.get_session() as db:
        db.add(OperationClaim(key=key, fingerprint=fingerprint))
        try:
            db.commit()
            return key, None
        except IntegrityError:
            db.rollback()
            previous = db.get(OperationClaim, key)
            if previous is None or previous.fingerprint != fingerprint:
                raise HTTPException(409, "Operation key already used for different content.") from None
            if previous.result is None:
                raise HTTPException(409, "Operation already attempted. Check its outcome before retrying.") from None
            return key, previous.result


def complete(key, result):
    with db_manager.get_session() as db:
        db.get(OperationClaim, key).result = result
        db.commit()
