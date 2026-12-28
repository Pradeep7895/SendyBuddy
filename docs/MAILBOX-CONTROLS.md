# Verified mailbox changes (SB-12)

Trash, restore and local deletion return one outcome per distinct requested ID.
A batch can be `success`, `partial` or `failed` while returning HTTP 200 because
the result body describes each operation. Individual outcomes are `confirmed`,
`unconfirmed` or `rejected`. Only unconfirmed, retryable IDs appear in the retry
list. Unauthorized/missing messages remain rejected without disclosing another
account's data. Single-item routes preserve their HTTP error behavior.

The frontend retains messages until a confirmed response, updates only confirmed
rows, refreshes provider counts and presents failures with a targeted retry button.
It does not guess count changes or insert restored messages into an assumed folder.
An unknown network outcome asks the user to refresh before explicitly retrying.
The actions are idempotent mailbox changes; no send or booking is performed.

Restore uses Gmail's native untrash behavior. A separate minimal-message read must
confirm the message ID and absence of TRASH. The response contains the actual
labels and locations, including Sent, multiple labels or Archive. A delayed label
read is unconfirmed and invalidates caches. The former `target_folder=inbox`
contract is rejected; use `target_folder=original` or omit it.

Gmail permanent deletion and empty-trash remain unavailable under the existing
limited OAuth permissions. Open Gmail Trash is visible for provider-managed
deletion. Local deletion requires an explicit server capability and a local record
already in Trash. Its confirmation says **Delete local copy** and explains that
Gmail originals remain unchanged. A mixed local/Gmail batch reports each result;
the UI never offers one permanent-delete button for a mixed selection.

Verification covers partial batches, repeated IDs, account boundaries, local Sent
restore, actual Gmail labels, delayed label confirmation, and mixed deletion.
The optional `checks/mailbox_browser.cjs` check uses Playwright/Chrome and a built
frontend with intercepted synthetic APIs. It verifies pending rows stay visible,
only the failed item is retried, mixed-selection controls and displayed restore
locations. It contacts neither the real backend nor Gmail. Live Google behavior
remains part of SB-18 verification.
