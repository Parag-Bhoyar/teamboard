# TeamBoard — Software Requirements Specification (SRS)

**Source**: Training Assignment 2: Build "TeamBoard", a Multi-Company Task Tracker  
**Goal**: Build a multi-tenant web application where companies manage projects and tasks on a shared Kanban board, and teammates see each other's changes live—with strict tenant isolation ("nobody sees data they should not") and zero silent data loss ("nobody's work gets silently lost").

---

## 1. Constraints & Engineering Rules

| ID | Constraint | Requirement |
|---|---|---|
| CON-1 | **Tech Stack** | Frontend: React or Next.js with TypeScript (`React + Vite + TypeScript`). Backend: Python (`FastAPI`). Database: `PostgreSQL`. |
| CON-2 | **Single-Command Startup** | The entire stack (database, backend, frontend) must start via `docker compose up`. |
| CON-3 | **No Managed Auth/Admin** | Firebase, Supabase, and ready-made admin or auth SaaS products are strictly prohibited. UI component libraries and ORMs (e.g., SQLAlchemy + Alembic) are permitted. |
| CON-4 | **Synthetic Data Only** | Only made-up/synthetic data may be used for seeds, demos, and tests. |
| CON-5 | **Code Explainability** | Every line of code must be clean, modular, and explainable/modifiable during a live review. |
| CON-6 | **Git Workflow** | Work on feature branches, open **one pull request per milestone**, and avoid single giant commits. |

---

## 2. Functional Requirements

### 2.1 Milestone 1 — Accounts, Multi-Tenancy & Permissions
| ID | Requirement | Details |
|---|---|---|
| FR-1.1 | **Account Lifecycle** | Users can sign up, sign in, sign out, and complete password reset (reset link printed to the server log). |
| FR-1.2 | **Multi-Company Membership** | A single user can belong to multiple companies with an independent role in each: `owner`, `member`, or `viewer`. |
| FR-1.3 | **Single-Use Expiring Invites** | Company owners can generate invite links with an expiration timestamp (`expires_at`) that can be redeemed **at most once**. |
| FR-1.4 | **Session Security** | Sessions must use `HttpOnly`, `SameSite` cookies (with `Secure` configurable for HTTPS) backed by server-side revocable tokens. |
| FR-1.5 | **Password Hashing** | Passwords must be hashed with a strong memory-hard algorithm (`Argon2id`). |
| FR-1.6 | **Brute-Force Protection** | Repeated failed sign-in attempts must be rate-limited (e.g., HTTP `429` after 5 consecutive failures per IP/email window). |

### 2.2 Milestone 2 — Projects, Tasks & Kanban Board
| ID | Requirement | Details |
|---|---|---|
| FR-2.1 | **Projects & Columns** | Companies own projects containing ordered board columns (default: `To Do`, `In Progress`, `Done`) plus custom columns. |
| FR-2.2 | **Task Fields** | Tasks support: `title`, `description`, `assignee`, `due_date`, `priority` (`low`, `medium`, `high`, `urgent`), `comments`, and `file_attachments`. |
| FR-2.3 | **Drag-and-Drop Reordering** | Users can drag and drop tasks across columns and reorder within a column. Ordering persists in PostgreSQL across page reloads. |
| FR-2.4 | **URL-Synced Search & Filters** | Search query (`q`) and filters (`priority`, `assignee_id`, `due_before`, etc.) are persisted in URL query parameters. |
| FR-2.5 | **Activity History** | Every task creation, edit, move, comment, and attachment records an audit entry showing *who* changed *what* (`old` → `new`) and *when*. |
| FR-2.6 | **50,000-Task Scale & Pagination** | Provide a synthetic seed script generating 50,000 tasks. All list endpoints and board columns load in pages, never all at once. |

### 2.3 Milestone 3 — Live Updates & Background Work
| ID | Requirement | Details |
|---|---|---|
| FR-3.1 | **Live Synchronization** | Board mutations (create, edit, move, delete, comments, attachments) appear on teammates' screens within **2 seconds** without page reload. |
| FR-3.2 | **Disconnect Handling & Replay** | The UI detects lost WebSocket connections, displays a connection status indicator, reconnects automatically, and fetches missed events using `since_seq`. |
| FR-3.3 | **Optimistic Drag with Rollback** | Dragging/moving updates the board immediately in the UI and cleanly rolls back with an error banner if the server rejects the mutation. |
| FR-3.4 | **Idempotent Due-Task Digest** | A background job logs an email digest of due/overdue tasks to server logs and guarantees the same digest is **never sent twice** per `(company, user, date)`. |
| FR-3.5 | **Restricted File Attachments** | Enforce maximum file size (`5 MB`) and allowed MIME types + magic-byte signatures (`PNG`, `JPEG`, `WEBP`, `PDF`, `TXT`, `CSV`). Only authenticated members of that company can download attachments. |

### 2.4 Milestone 4 — Ship It & AI Feature
| ID | Requirement | Details |
|---|---|---|
| FR-4.1 | **End-to-End Browser Tests** | Playwright tests covering sign up, invite redemption, task creation, and task move persistence across reload. |
| FR-4.2 | **UX States, Mobile & Keyboard** | Every screen implements loading, empty, and error states; functions on mobile viewports; and is operable via **keyboard only**. |
| FR-4.3 | **CI Pipeline** | Automated workflow runs backend tests, frontend build, and E2E tests on every pull request. |
| FR-4.4 | **AI Meeting Notes Extractor** | Paste meeting notes to extract suggested tasks. Nothing is saved until the user reviews, edits, and approves the suggestions. |

---

## 3. Non-Functional & Security Acceptance Criteria

| ID | Category | Acceptance Requirement | Verification Method |
|---|---|---|---|
| NFR-1 | **Cross-Tenant Isolation (IDOR)** | A user of Company A cannot read or mutate any resource of Company B, even by tampering with IDs in URLs or payloads. | Automated pytest suite covering **every endpoint** (`test_m1`, `test_m2`, `test_m3`, `test_m4`). |
| NFR-2 | **Viewer Read-Only Enforcement** | A `viewer` cannot create, edit, move, upload, comment, or delete anything, even via direct API calls. | Automated pytest assertions returning `403` on all mutating endpoints. |
| NFR-3 | **Search Latency (< 300 ms)** | Search responds in under `300 ms` on 50,000 seeded tasks. | `benchmark_search.py` printing PostgreSQL `EXPLAIN (ANALYZE, BUFFERS)` **before and after** `pg_trgm` GIN + composite B-tree indexes. |
| NFR-4 | **Concurrent Edit Protection** | Simultaneous edits to the same task never silently overwrite; the second user receives a conflict warning (`409 Conflict` via `version`). | Pytest conflict test + Task Detail conflict resolution UI. |
| NFR-5 | **XSS Prevention** | Task descriptions containing `<script>` tags render strictly as plain text and never execute. | React JSX text rendering + `X-Content-Type-Options: nosniff` + pytest & Playwright XSS check. |
| NFR-6 | **Instant Live-Update Revocation** | A removed company member stops receiving live WebSocket updates immediately. | Immediate server-side socket close (`4003`) on member removal + `test_m3` verification. |
| NFR-7 | **Restart Durability** | Restarting the backend during active use loses no saved changes. | All mutations & `board_events` persisted atomically in PostgreSQL; clients replay via `since_seq`. |

---

## 4. Deliverables & Checkpoints

- **Checkpoints**:
  1. Written design: screens, schema, permission enforcement (`docs/written-design.md`)
  2. Milestone 1 (`feat/m1-accounts-permissions`)
  3. Milestone 2 (`feat/m2-projects-tasks-board`)
  4. Milestone 3 (`feat/m3-realtime-background`)
  5. Milestone 4 & Final Demo (`feat/m4-ship-it`)
- **Final Deliverables**:
  - Git repository with feature branches and one PR per milestone
  - `README.md` with setup instructions, architecture diagram, schema summary, and design decisions
  - Honest **"What is broken or missing"** list
  - 30-minute live side-by-side two-browser demonstration
