# Application readiness repair log

Hosting is deferred. This log follows findings SB-01 through SB-20 in the
production-readiness review. The application does not yet have a readiness sign-off.
Local tests cannot establish the absence of all bugs or security flaws.

| Finding | Current result | Remaining work |
| --- | --- | --- |
| SB-01 | Previously verified | Preserve mandatory CI and PR rules on main/dev |
| SB-02 | Deferred | Hosting and release/rollback evidence |
| SB-03 | External verification | Google production approval and policy evidence |
| SB-04 | Code controls implemented | Provider retention and data-use review |
| SB-05 | Open | Move local runtime secrets out of the synced checkout |
| SB-06 | PostgreSQL repair/drill verified locally | Production backup scheduling, key custody, scale and recovery targets |
| SB-07 | Code recovery implemented | Live Message-ID readback, browser checks and legacy claims |
| SB-08 | Code recovery implemented | PostgreSQL concurrency, live recovery and legacy claims |
| SB-09 | Fixed locally | Live scheduling verification is covered by SB-18 |
| SB-10 | Fixed locally | Database failures return 503 and preserve displayed tasks |
| SB-11 | Fixed locally | Bounded, expiring detail cache and refresh invalidation |
| SB-12 | Fixed locally, browser checked | Live Google mailbox verification is covered by SB-18 |
| SB-13 | Partially implemented | Backup reconciliation and complete account erasure |
| SB-14 | Code guard implemented | Host TLS, proxy and frontend headers verification |
| SB-15 | Open | Restart behavior and shared state before multiple workers |
| SB-16 | Open | Bounded provider work, pagination and load evidence |
| SB-17 | Health probes implemented | Metrics and delivered operational alerts |
| SB-18 | External verification | Controlled live Gmail and Calendar sign-off |
| SB-19 | Partial | Full browser regression suite and accessibility checks |
| SB-20 | Partial | Publish schedule, verify alerts and hash-verified locks |

The first repair batch includes AI privacy controls, timezone parsing, truthful
task errors, bounded message caching, local data retention, production configuration
validation and health probes. A message-switching race was also corrected.

External inference now requires installation approval and consent for each request.
Without consent, analysis uses local rules and drafting uses templates. Read
[AI data use](AI-DATA-USE.md) before enabling external inference.

The user selected 30-day local history retention with manual deletion. Cleanup
runs at startup and hourly. Read [retention](LOCAL-DATA-RETENTION.md) before
starting the updated backend against existing records.

The source changes were developed on fix/application-readiness and are promoted
through protected PRs into dev and main. No deployment is included. Tests use temporary SQLite and synthetic providers. They do
not touch the real mailbox or production credentials.

The second repair batch adds durable send outcomes and exact-content duplicate
guards, Calendar lookup by the original event ID, atomic task creation, improved
task identity and a Delivery status view. Read [operation recovery](OPERATION-RECOVERY.md)
for behavior and limitations. These two findings remain partial until their
remaining verification and historical-operation limitations are addressed.

The third repair batch covers [database recovery](DATABASE-RECOVERY.md) and
[mailbox controls](MAILBOX-CONTROLS.md). PostgreSQL 17.12 migration, rollback,
encrypted restore, record comparison, restore hold and restricted runtime checks
passed with synthetic data. Mailbox controls passed a Chrome browser check using
synthetic APIs. CI now includes the database drill in the existing Backend tests
job; GitHub runs it when the workflow is published.

Current local verification: 197 backend tests and 18 frontend tests passed; the
production frontend build passed. Current-lockfile dependency audits found no known
vulnerabilities in this Windows environment. A limited scan of 125 candidate text
files found no matches for the checked secret patterns. This is not a full secret
detector, historical scan, live Google sign-off or production readiness approval.
