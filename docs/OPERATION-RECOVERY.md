# Recovering interrupted sends and approvals

Delivery status lists the most recent 50 send operations and 50 AI action records
for the signed-in Google account, including records from earlier sign-ins.
The screen does not send emails, invitations or create tasks during verification.

## Email sending

Before calling Gmail, the server commits an account-owned operation and a guard
for the exact message content, including attachments. A different request ID from
another tab cannot bypass an unresolved guard. The operation moves from pending
to dispatching before Gmail is called. Confirmed means Gmail acknowledged sending;
it does not prove recipient delivery.

Every new operation supplies its own Message-ID header. Check Gmail outcome
searches for that exact header and requires a SENT label. Missing results, search
errors and drafts never authorize a resend. Gmail indexing delays or later message
deletion can leave the outcome unknown. Check Gmail manually in that situation.

An operation still pending can be marked failed using an atomic status change:
dispatch has not started. A new attempt is then permitted. Once dispatch starts,
uncertainty blocks retries. Sending an identical message after confirmed sending
requires explicit confirmation to send another copy. A repeated request with the
same operation ID returns the original result.

A local receipt failure does not turn acknowledged sending into failure. The
response and status history indicate that Gmail confirmed sending while the local
copy is unavailable. A database outage while recording Gmail's acknowledgement
leaves a recoverable dispatching or unknown operation.

## Meeting and task approvals

Meeting dispatch stores the original event ID before calling Calendar. Outcome
checks retrieve that ID and accept only a matching confirmed event. Missing or
cancelled events remain unresolved; verification never inserts another event.
Approving a repeated proposal for the same email and start instant is blocked.

Task insertion, its duplicate-prevention record and the completed approval status
commit together. Task identity includes the source email, normalized title, owner
and deadline. Equivalent timezone offsets represent the same deadline. Distinct
owners or deadlines can produce separate tasks with the same title.

Recovery serializes with execution through a database row update. If execution
never recorded an effect, recovery marks the action failed; the user can analyze
the email again and review a fresh proposal. A new session can inspect or reconcile
old account-owned actions, but cannot approve an old session's pending proposal.

## Limits and verification

Old OperationClaim records remain reserved. They lack the provider correlation
metadata needed for automatic recovery and require manual outcome verification.
The new content guards apply to operations created by this version; historical
claims cannot reliably identify the same content under a different old request ID.

AI action payloads and history expire after 30 days or manual history deletion.
Minimal effect and send guards remain to prevent duplicate side effects. Expired
action history therefore cannot be recovered through the action-history screen.
Backups and complete account erasure remain separate readiness requirements.

Tests use temporary SQLite and mocked Google services, including lost responses,
database write failure, fresh database connections, sign-out/sign-in, account
isolation and duplicate requests. Live Google header preservation, full browser
reload/two-tab tests and PostgreSQL concurrency remain outstanding verification.
