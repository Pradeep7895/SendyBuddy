from threading import RLock
from backend.app.core.provider_lock import serialized
import os
import time
import base64
import json
from copy import deepcopy
from email.mime.text import MIMEText
from email.mime.application import MIMEApplication
from email.mime.multipart import MIMEMultipart
from typing import List, Dict, Any, Optional
from google_auth_oauthlib.flow import Flow
from google.auth.transport.requests import Request
from google.oauth2 import id_token
from googleapiclient.errors import HttpError
from backend.app.core.config import settings
from backend.app.core.logger import logger
from backend.app.core.account_context import current_account

SCOPES = [
    "openid",
    "https://www.googleapis.com/auth/userinfo.email",
    "https://www.googleapis.com/auth/userinfo.profile",
    "https://www.googleapis.com/auth/gmail.modify",
    "https://www.googleapis.com/auth/calendar.events.owned",
    "https://www.googleapis.com/auth/calendar.freebusy",
]


class GooglePermissionsError(ValueError):
    """Google did not grant the permissions required by the workspace."""

class GmailAPI:
    """
    GmailAPI class handling OAuth2 authentication, fetching emails,
    sending replies, and using verified in-memory OAuth credentials.
    """
    def __init__(self):
        self.provider_lock = RLock()
        self.credentials_file = settings.CREDENTIALS_FILE
        self.redirect_uri = settings.REDIRECT_URI
        self.creds = None
        self.service = None
        self.is_authenticated = False
        self.active_session_id = None
        self.active_google_subject = None
        self._folder_cache: Dict[str, Dict[str, Any]] = {}
        self._cache_ttl: float = 60.0  # 60s in-memory TTL
        self._full_email_cache: Dict[str, Dict[str, Any]] = {}
        self._full_cache_max_bytes = 8 * 1024 * 1024
        self._full_cache_max_entries = 100

    @serialized
    def invalidate_cache(self, folder: Optional[str] = None):
        """Invalidates in-memory mailbox cache for a specific folder or all folders."""
        self._full_email_cache.clear()
        if folder:
            self._folder_cache.pop(folder.lower(), None)
            logger.info('Invalidated in-memory cache for folder')
        else:
            self._folder_cache.clear()
            logger.info("Invalidated all in-memory mailbox caches.")

    @serialized
    def logout(self):
        """Clears local authentication credentials and logs the user out."""
        self.is_authenticated = False
        self.creds = None
        self.service = None
        self.invalidate_cache()
        self.active_session_id = None
        self.active_google_subject = None
        self._full_email_cache.clear()

    @serialized
    def get_user_profile(self) -> Dict[str, Any]:
        """Fetches the authenticated user's profile details."""
        if not self.is_authenticated or not self.service:
            return {"authenticated": False}

        display_name = ""

        # 1. Try to fetch profile from Gmail API
        try:
            profile = self.service.users().getProfile(userId="me").execute()
            email_address = profile.get("emailAddress")
        except Exception:
            logger.warning('Could not retrieve Gmail profile')
            return {'authenticated': False}
        if not email_address:
            return {'authenticated': False}

        # 2. Try to retrieve display name from sendAs settings
        try:
            send_as_res = self.service.users().settings().sendAs().list(userId="me").execute()
            for sa in send_as_res.get("sendAs", []):
                if sa.get("isPrimary") and sa.get("displayName"):
                    display_name = sa.get("displayName")
                    break
        except Exception:
            pass

        # 3. Derive clean display name if missing
        if not display_name and "@" in email_address:
            import re
            username = email_address.split("@")[0]
            clean_user = re.sub(r'\d+$', '', username)
            if '.' in clean_user or '_' in clean_user or '-' in clean_user:
                parts = re.split(r'[._-]', clean_user)
                display_name = ' '.join(p.capitalize() for p in parts if p)
            else:
                match = re.match(r'^([a-z]+?)(chaudhary|kumar|singh|sharma|patel|gupta|smith|johnson|williams|brown|jones)$', clean_user, re.I)
                if match:
                    display_name = f"{match.group(1).capitalize()} {match.group(2).capitalize()}"
                else:
                    display_name = clean_user.capitalize()

        display_name = display_name or email_address

        # 4. Generate Initials
        parts = display_name.split()
        initials = "".join([p[0].upper() for p in parts[:2]]) if parts else email_address[:2].upper()

        return {
            "authenticated": True,
            "email": email_address,
            "name": display_name,
            "initials": initials,
            "avatar": None,  # Render initials locally without sharing names with third parties.
            "status": "connected"
        }


    def _oauth_flow(self, state: str, code_verifier: str) -> Flow:
        creds_path = self.credentials_file
        if not os.path.exists(creds_path):
            raise FileNotFoundError("Google OAuth credentials are missing.")
        return Flow.from_client_secrets_file(
            creds_path,
            scopes=SCOPES,
            state=state,
            redirect_uri=self.redirect_uri,
            code_verifier=code_verifier,
            autogenerate_code_verifier=False,
        )

    def get_auth_url(self, state: str, code_verifier: str, nonce: str) -> str:
        """Create a consent URL with a browser-bound state, PKCE and OIDC nonce."""
        flow = self._oauth_flow(state, code_verifier)
        auth_url, _ = flow.authorization_url(
            state=state, nonce=nonce, prompt="consent",
            access_type="offline"
        )
        return auth_url

    def exchange_oauth_code(self, code: str, state: str, code_verifier: str, nonce: str):
        """Exchange the code and verify Google's identity before changing any connection."""
        flow = self._oauth_flow(state, code_verifier)
        try:
            token = flow.fetch_token(code=code, timeout=15)
        except Warning as warning:
            if getattr(warning, "new_scope", None) is None:
                raise
            raise GooglePermissionsError() from None
        # Also validate explicit grants when oauthlib is configured to relax its check.
        granted = token.get("scope")
        if isinstance(granted, str):
            granted = granted.split()
        if granted is not None and set(granted) != set(SCOPES):
            raise GooglePermissionsError()
        credentials = flow.credentials
        if not credentials.id_token:
            raise ValueError("Google did not return a verified identity token.")
        claims = id_token.verify_oauth2_token(
            credentials.id_token, Request(), audience=credentials.client_id,
            clock_skew_in_seconds=5,
        )
        if (
            claims.get("nonce") != nonce
            or claims.get("email_verified") is not True
            or not claims.get("sub")
            or not claims.get("email")
        ):
            raise ValueError("Google identity verification failed.")
        return credentials, claims

    def activate_credentials(self, credentials, service, session_id: str, google_subject: str):
        """Bind the single connected Gmail account to the authenticated session."""
        self.invalidate_cache()
        self._full_email_cache.clear()
        self.creds = credentials
        self.service = service
        self.active_session_id = session_id
        self.active_google_subject = google_subject
        self.is_authenticated = True

    @serialized
    def get_folder_counts(self) -> Dict[str, int]:
        """Returns accurate message counts for mailboxes directly from Gmail labels API (1 quota unit per label)."""
        if not self.is_authenticated or not self.service:
            raise RuntimeError("Gmail connection is unavailable.")
        mapping = {
            "inbox": "INBOX",
            "sent": "SENT",
            "drafts": "DRAFT",
            "spam": "SPAM",
            "trash": "TRASH"
        }
        counts = {}
        for folder, label_id in mapping.items():
            try:
                lbl = self.service.users().labels().get(userId="me", id=label_id).execute()
                counts[folder] = int(lbl["messagesTotal"])
            except Exception as e:
                logger.warning('Could not get count for label')
                raise RuntimeError("Gmail counts unavailable.") from None
        return counts

    @serialized
    def get_email_full(self, email_id: str) -> Optional[Dict[str, Any]]:
        """Fetches a single email with full format and raw body on demand."""
        if not self.is_authenticated or not self.service:
            raise RuntimeError("Gmail connection is unavailable.")
        now = time.monotonic()
        self._full_email_cache = {key: value for key, value in self._full_email_cache.items()
                                  if now - value['timestamp'] < self._cache_ttl}
        if email_id in self._full_email_cache:
            entry = self._full_email_cache.pop(email_id)
            self._full_email_cache[email_id] = entry
            return deepcopy(entry['message'])
        try:
            msg = self.service.users().messages().get(
                userId="me",
                id=email_id,
                format="full"
            ).execute()
            parsed = self._parse_message_payload(msg, "inbox")
            size = len(json.dumps(parsed, ensure_ascii=True).encode('utf-8'))
            if size <= self._full_cache_max_bytes:
                while self._full_email_cache and (
                    len(self._full_email_cache) >= self._full_cache_max_entries
                    or sum(v['size'] for v in self._full_email_cache.values()) + size > self._full_cache_max_bytes
                ):
                    self._full_email_cache.pop(next(iter(self._full_email_cache)))
                self._full_email_cache[email_id] = {'message': deepcopy(parsed), 'timestamp': now, 'size': size}
            return parsed
        except HttpError as exc:
            if exc.resp.status == 404:
                return None
            raise RuntimeError("Gmail message could not be retrieved.") from None

    def fetch_emails(self, folder: str = "inbox", max_results: int = 15, force_refresh: bool = False) -> List[Dict[str, Any]]:
        return self.fetch_page(folder, max_results, force_refresh)[0]

    @serialized
    def fetch_page(self, folder, max_results, force_refresh=False, token=None):
        if not self.is_authenticated or not self.service:
            raise RuntimeError("Gmail connection is unavailable.")

        folder_key = folder.lower()
        if force_refresh:
            self.invalidate_cache(folder_key)

        # Check in-memory TTL cache (0ms instant return if within 60s)
        if not token and not force_refresh and folder_key in self._folder_cache:
            entry = self._folder_cache[folder_key]
            elapsed = time.time() - entry["timestamp"]
            if elapsed < self._cache_ttl and entry.get("limit") == max_results:
                return entry["emails"], entry["next"]

        folder_mapping = {
            "inbox": "INBOX",
            "sent": "SENT",
            "drafts": "DRAFT",
            "spam": "SPAM",
            "trash": "TRASH"
        }
        label_id = folder_mapping.get(folder_key, "INBOX")

        try:
            effective_max = min(max_results or 15, 100)
            response = self.service.users().messages().list(
                userId="me",
                labelIds=[label_id],
                maxResults=effective_max,
                includeSpamTrash=folder_key in ("spam", "trash"),
                **({"pageToken": token} if token else {})
            ).execute()

            messages_meta = response.get("messages", [])
            emails = []

            for meta in messages_meta:
                try:
                    msg = self.service.users().messages().get(
                        userId="me",
                        id=meta["id"],
                        format="metadata",
                        metadataHeaders=["From", "To", "Subject", "Date", "Message-ID"]
                    ).execute()
                    parsed_email = self._parse_message_payload(msg, folder)
                    emails.append(parsed_email)
                except HttpError as exc:
                    if exc.resp.status != 404:
                        raise

            # Filter out permanently deleted IDs
            try:
                from backend.app.repositories.email_repository import email_db
                deleted_ids = email_db.get_deleted_email_ids()
                if deleted_ids:
                    emails = [
                        e for e in emails 
                        if str(e.get("id")) not in deleted_ids 
                        and str(e.get("message_id_header")) not in deleted_ids
                    ]
            except Exception as ex_del:
                logger.warning('Failed to filter deleted IDs in fetch_emails')

            next_token = response.get("nextPageToken")
            if not token:
                self._folder_cache[folder_key] = {
                    "emails": emails, "limit": max_results,
                    "timestamp": time.time(), "next": next_token,
                }
            return emails, next_token

        except Exception:
            raise RuntimeError("Gmail messages could not be retrieved.") from None

    def _parse_message_payload(self, msg: Dict[str, Any], folder: str) -> Dict[str, Any]:
        msg_id = msg.get("id")
        thread_id = msg.get("threadId")
        snippet = msg.get("snippet", "")
        payload = msg.get("payload", {})
        headers = {h["name"].lower(): h["value"] for h in payload.get("headers", [])}

        subject = headers.get("subject", "(No Subject)")
        sender = headers.get("from", "Unknown Sender")
        to = headers.get("to", "me")
        date_str = headers.get("date", "")
        message_id_header = headers.get("message-id", "")

        body_plain, body_html = self._extract_body(payload)
        full_body = body_plain or body_html or snippet
        preview = (full_body.replace("\n", " ")[:200] + "...") if len(full_body) > 200 else full_body

        return {
            "id": msg_id,
            "thread_id": thread_id,
            "folder": folder,
            "subject": subject,
            "sender": sender,
            "to": to,
            "date": date_str,
            "message_id_header": message_id_header,
            "snippet": snippet,
            "body": full_body,
            "body_html": body_html,
            "preview": preview
        }

    def _extract_body(self, payload: Dict[str, Any]) -> tuple[str, str]:
        plain = ""
        html = ""

        if "parts" in payload:
            for part in payload["parts"]:
                mime_type = part.get("mimeType")
                data = part.get("body", {}).get("data")
                if data:
                    decoded = base64.urlsafe_b64decode(data).decode("utf-8", errors="replace")
                    if mime_type == "text/plain":
                        plain += decoded
                    elif mime_type == "text/html":
                        html += decoded
                if "parts" in part:
                    sub_plain, sub_html = self._extract_body(part)
                    plain += sub_plain
                    html += sub_html
        else:
            data = payload.get("body", {}).get("data")
            if data:
                decoded = base64.urlsafe_b64decode(data).decode("utf-8", errors="replace")
                if payload.get("mimeType") == "text/html":
                    html = decoded
                else:
                    plain = decoded

        return plain.strip(), html.strip()

    @serialized
    def send_replies(
        self,
        to: str,
        subject: str,
        body: str,
        in_reply_to: Optional[str] = None,
        thread_id: Optional[str] = None,
        cc: Optional[str] = None,
        bcc: Optional[str] = None,
        attachments=None,
        outbound_message_id=None
    ) -> Dict[str, Any]:
        """Sends reply to an existing email thread via Gmail API."""
        if not self.is_authenticated or not self.service:
            raise RuntimeError("Gmail connection is unavailable.")

        try:
            reply_subject = subject if not in_reply_to or subject.lower().startswith("re:") else f"Re: {subject}"
            msg = MIMEMultipart()
            msg["To"] = to
            if cc:
                msg["Cc"] = cc
            if bcc:
                msg["Bcc"] = bcc
            msg["Subject"] = reply_subject
            if outbound_message_id:
                msg['Message-ID'] = outbound_message_id
            if in_reply_to:
                msg["In-Reply-To"] = in_reply_to
                msg["References"] = in_reply_to

            msg.attach(MIMEText(body, "plain"))
            for attachment in attachments or []:
                part = MIMEApplication(attachment.decoded())
                part.add_header("Content-Disposition", "attachment", filename=attachment.name)
                msg.attach(part)
            raw = base64.urlsafe_b64encode(msg.as_bytes()).decode("utf-8")

            body_payload: Dict[str, Any] = {"raw": raw}
            if thread_id:
                body_payload["threadId"] = thread_id

            sent_msg = self.service.users().messages().send(
                userId="me",
                body=body_payload
            ).execute()

            if not sent_msg.get("id"):
                raise RuntimeError("Gmail did not confirm delivery.")
            self.invalidate_cache("sent")
            logger.info('Reply successfully sent')
            return {
                "status": "sent",
                "message_id": sent_msg.get("id"),
                "thread_id": sent_msg.get("threadId"),
                "mode": "live"
            }

        except HttpError as e:
            logger.error('Gmail API error sending reply')
            raise
        except Exception as e:
            logger.error('Unexpected error sending reply')
            raise

    @serialized
    def find_sent_message(self, message_id):
        if not self.is_authenticated or not self.service:
            raise RuntimeError('Gmail connection is unavailable.')
        messages = self.service.users().messages()
        page = messages.list(userId='me', q='in:anywhere rfc822msgid:' + message_id,
                             includeSpamTrash=True, maxResults=2).execute()
        candidates = page.get('messages', [])
        if len(candidates) > 1 or page.get('nextPageToken'):
            raise RuntimeError('Multiple provider messages require manual review.')
        if not candidates:
            return None
        item = messages.get(userId='me', id=candidates[0]['id'], format='metadata',
                            metadataHeaders=['Message-ID']).execute()
        headers = {h['name'].lower(): h['value'].strip() for h in item.get('payload', {}).get('headers', [])}
        if 'SENT' not in item.get('labelIds', []) or headers.get('message-id') != message_id:
            return None
        return {'message_id': item['id'], 'thread_id': item.get('threadId')}

    def send_email(
        self,
        to: str,
        subject: str,
        body: str,
        cc: Optional[str] = None,
        bcc: Optional[str] = None,
        attachments=None
    ) -> Dict[str, Any]:
        """Sends a freshly composed email."""
        return self.send_replies(to=to, subject=subject, body=body, cc=cc, bcc=bcc, attachments=attachments)

    @serialized
    def _update_trash(self, email_id: str, restore: bool) -> dict:
        if not self.is_authenticated or not self.service:
            raise RuntimeError("Gmail connection is unavailable.")
        messages = self.service.users().messages()
        operation = messages.untrash if restore else messages.trash
        try:
            result = operation(userId="me", id=email_id).execute()
            if result.get('id') != email_id:
                raise RuntimeError('Gmail did not confirm the mailbox change.')
            actual = messages.get(userId='me', id=email_id, format='minimal').execute()
            labels = actual.get('labelIds')
            if (actual.get('id') != email_id or not isinstance(labels, list)
                    or (('TRASH' in labels) == restore)):
                raise RuntimeError('Gmail labels have not confirmed the change. Refresh before retrying.')
            folders = [name.lower() for name in ('TRASH', 'INBOX', 'SENT', 'DRAFT', 'SPAM') if name in labels]
            folders = ['drafts' if f == 'draft' else f for f in folders] or ['archive']
            return {'email_id': email_id, 'folders': folders, 'labels': labels}
        finally:
            # Even a lost response may have changed Gmail.
            self.invalidate_cache()

    def trash_email(self, email_id: str) -> bool:
        return self._update_trash(email_id, restore=False)

    def untrash_email(self, email_id: str) -> dict:
        return self._update_trash(email_id, restore=True)

def get_gmail_service() -> GmailAPI:
    return current_account().gmail


# OAuth initiation and code exchange are stateless. Connected clients are session-specific.
oauth_gmail = GmailAPI()

