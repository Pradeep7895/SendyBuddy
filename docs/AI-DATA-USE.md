# External AI processing

External inference is disabled by default. Setting an API key alone does not enable it.
The installation owner must review the selected provider's retention, training and
Google-data-use terms before setting EXTERNAL_AI_ENABLED=true and adding the exact
HTTPS origin to EXTERNAL_AI_ALLOWED_ORIGINS. An empty allowlist disables inference.
Private configuration changes require restarting the backend.

Each analysis or compose request also needs explicit user consent. The browser names
the destination and the fields before asking. Cancel uses local rules and templates.
Consent is scoped to that request and is not saved across sessions or accounts.
The backend rejects coerced consent strings and enforces the same policy for both
the LangChain and OpenAI clients. Provider redirects are disabled.

| Feature | Data transmitted when approved |
| --- | --- |
| Classification | Subject and first 3,000 body characters |
| Entity extraction | First 3,000 characters of subject plus body and reference timestamp |
| Task extraction | Sender, first 3,000 body characters and reference timestamp |
| Reply draft | Subject, first 2,500 body characters, proposed meeting, tasks and clarification questions |
| Clarification refinement | Extracted clarification questions |
| Compose | Subject, recipient, context notes (up to 10,000 characters) and selected length |

Attachments, OAuth tokens and mailbox credentials are not supplied as prompt fields.
Sensitive text that a user includes in a body or notes remains part of that text.
Tracing remains disabled. Local mode still uses Google for mailbox and calendar
features. It makes no external model calls.

Provider policy approval is still an external review requirement. These controls
do not establish a provider's retention guarantees or Google launch eligibility.
