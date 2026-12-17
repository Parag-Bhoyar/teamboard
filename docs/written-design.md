# TeamBoard — Written Design (Checkpoint 0)

## 1. System Architecture

```mermaid
flowchart LR
    B1["Browser A (React + TS)"] -->|HTTPS / Cookie Auth| API["FastAPI Backend"]
    B2["Browser B (React + TS)"] -->|HTTPS / Cookie Auth| API
    B1 <-->|WebSocket / SSE| API
    B2 <-->|WebSocket / SSE| API
    API -->|SQLAlchemy + Alembic| PG["PostgreSQL"]
    API -->|LISTEN / NOTIFY| PG
    Worker["Background Digest Worker"] -->|Idempotent Queries & Locks| PG
    API -->|Local Volume /uploads| FS["Attachment Storage"]
```

- **Auth & Sessions**: Server-issued opaque random token (`secrets.token_urlsafe(32)`), stored as SHA-256 hash in `sessions` table, sent to browser in `HttpOnly`, `SameSite=Lax` cookie (`Secure` enabled when configured for HTTPS).
- **Real-time Engine**: WebSocket scoped per `(user_id, company_id, project_id)`. Mutations commit to PostgreSQL inside a transaction that also appends a row to `board_events` (`bigserial seq`) and notifies active subscribers via `pg_notify` + local connection manager. On reconnect, clients call `GET /api/companies/{cid}/projects/{pid}/events?since_seq=...` so nothing is missed even across a backend restart.
- **Immediate Revocation on Removal**: Removing a member deletes their `company_memberships` row and immediately severs active WebSocket connections for `(user_id, company_id)`.

## 2. Screens & Navigation Map

| Screen / Route | Purpose | Key States & Controls |
|---|---|---|
| `/login`, `/signup` | Authentication | Form validation, rate-limit error banner, loading spinner |
| `/forgot-password`, `/reset-password` | Password reset flow | Token validation, logs reset link to backend console |
| `/invite/:token` | Redeem single-use invite | Expired/used/wrong-account error states; creates membership |
| `/companies` | Company switcher & creation | Empty state, role badge (`owner` / `member` / `viewer`) |
| `/c/:companyId/settings/members` | Team & invites (`owner` only) | Invite link generator, member list, role change, remove member |
| `/c/:companyId/projects` | Project list & creation | Paginated project list, loading skeleton, empty state |
| `/c/:companyId/projects/:projectId/board` | Shared Kanban Board | Columns, drag-and-drop + keyboard move, URL-synced search & filters, live connection indicator, paginated column loading, AI Meeting Notes modal |
| `/c/:companyId/projects/:projectId/tasks/:taskId` | Task Detail Drawer / View | Title, plain-text description, assignee, due date, priority, version conflict modal, paginated comments, attachments, activity history |

## 3. PostgreSQL Schema

- `users (id, email, password_hash, display_name, created_at)`
- `sessions (id, user_id, token_hash, expires_at, created_at)`
- `password_reset_tokens (id, user_id, token_hash, expires_at, used_at, created_at)`
- `auth_attempts (id, key, succeeded, created_at)` — persistent login rate-limit tracking
- `companies (id, name, created_at)`
- `company_memberships (company_id, user_id, role, created_at)` — PK `(company_id, user_id)`
- `invites (id, company_id, token_hash, role, created_by, expires_at, used_at, used_by, created_at)`
- `projects (id, company_id, name, description, created_at)`
- `columns (id, company_id, project_id, name, position)`
- `tasks (id, company_id, project_id, column_id, assignee_id, title, description, priority, due_date, position, version, created_at, updated_at)`
- `comments (id, company_id, task_id, author_id, body, created_at)`
- `attachments (id, company_id, task_id, uploader_id, original_filename, storage_key, content_type, size_bytes, created_at)`
- `activity_logs (id, company_id, project_id, task_id, actor_id, action, changes, created_at)`
- `board_events (seq, company_id, project_id, event_type, payload, created_at)`
- `digest_deliveries (id, company_id, user_id, digest_date, task_count, sent_at)` — `UNIQUE (company_id, user_id, digest_date)`

## 4. Permission Enforcement

1. **Tenant-Scoped Routes**: Every company resource is mounted under `/api/companies/{company_id}/...`.
2. **Centralized Dependencies**:
   - `get_current_user`: Validates `HttpOnly` cookie session token hash against `sessions` (unexpired).
   - `require_company_member`: Loads `company_memberships` for `(company_id, user.id)`. Non-members always receive `403` (never leaking foreign tenant existence).
   - `require_role(roles)`: `viewer` is read-only (`GET`); `member` can create/edit/move tasks, comments, attachments; `owner` manages members, invites, roles, and project deletion.
3. **Nested IDOR Prevention**: Every DB lookup filters by `company_id` AND validates that referenced foreign keys (`project_id`, `column_id`, `assignee_id`) belong to the same `company_id`.
