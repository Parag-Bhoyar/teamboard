# TeamBoard — Multi-Company Task Tracker

TeamBoard is a multi-tenant Kanban task tracker built with **React + TypeScript (Vite)**, **FastAPI (Python)**, and **PostgreSQL**, packaged to run with a single `docker compose up`.

---

## How to Run

### 1. Start the full stack
```bash
cp .env.example .env
docker compose up --build
```
- Frontend: `http://localhost:5173`
- Backend API & OpenAPI docs: `http://localhost:8000/docs`
- PostgreSQL: `localhost:5432`

### 2. Run backend tests
```bash
docker compose exec backend pytest -v
```

### 3. Seed 50,000 synthetic tasks & run `EXPLAIN ANALYZE` search benchmark
```bash
docker compose exec backend python -m app.scripts.seed_50k
docker compose exec backend python -m app.scripts.benchmark_search
```
`benchmark_search.py` measures and prints PostgreSQL `EXPLAIN (ANALYZE, BUFFERS)` query plans **before** and **after** the `pg_trgm` GIN and composite `(company_id, project_id, column_id, position, id)` B-tree indexes. Captured query plans (`64.21 ms` → `1.44 ms`) are saved in [docs/search-query-plan.md](docs/search-query-plan.md).

### 4. Run end-to-end browser tests (Playwright)
```bash
cd frontend
npm install
npx playwright install chromium
npm run test:e2e
```

---

## Architecture Diagram

```mermaid
flowchart LR
    B1["Browser A (React + TS)"] -->|HttpOnly Cookie Auth| API["FastAPI Backend"]
    B2["Browser B (React + TS)"] -->|HttpOnly Cookie Auth| API
    B1 <-->|WebSocket + Catch-up /events| API
    B2 <-->|WebSocket + Catch-up /events| API
    API -->|SQLAlchemy 2.0 + Alembic| PG["PostgreSQL 16"]
    Worker["Async Digest Loop"] -->|Idempotent Ledger| PG
    API -->|Company-Scoped Disk Store| FS["/app/uploads"]
```

---

## Database Schema Summary

- **Auth & Rate Limiting**: `users`, `sessions` (SHA-256 hashed opaque tokens), `password_reset_tokens` (single-use expiring), `auth_attempts` (persistent brute-force rate limit log).
- **Multi-Tenancy & Permissions**: `companies`, `company_memberships` (`owner | member | viewer`), `invites` (single-use, expiring).
- **Board & Collaboration**: `projects`, `columns`, `tasks` (`version` optimistic lock + `position` float ordering), `comments`, `attachments`, `activity_logs`.
- **Live Sync & Background Jobs**: `board_events` (`seq` monotonic event log for reconnect replay), `digest_deliveries` (`UNIQUE(company_id, user_id, digest_date)` idempotency constraint).

---

## Key Design Decisions

1. **Tenant Isolation on Every Endpoint**: All tenant routes live under `/api/companies/{company_id}/...` and pass through centralized FastAPI dependencies (`require_company_member`, `require_role`). Nested IDs (`project_id`, `column_id`, `task_id`, `assignee_id`) are always verified against `company_id`.
2. **No Silent Overwrites (Optimistic Locking)**: Every task update and move carries `version`. Concurrent edits trigger `409 Conflict` with the latest server task state so the user is warned and chooses how to proceed.
3. **Resilient Live Sync & Immediate Eviction**: Every mutation persists a `board_events` row in the same DB transaction before broadcasting. Removing a member immediately closes all active WebSockets for `(user_id, company_id)` with close code `4003`. On disconnect, clients show a status badge, reconnect with backoff, and replay missed events via `?since_seq=...`.
4. **Idempotent Digest Worker**: Daily due-task digests log to stdout and enforce a unique constraint `(company_id, user_id, digest_date)` inside a savepoint so a digest is never emitted twice.
5. **AI Meeting Notes With Human Review**: `/ai/meeting-notes` returns suggested tasks (via Gemini/OpenAI when configured, or a deterministic local parser fallback) without persisting anything until the user edits and clicks approve.

---

## What Is Broken or Missing (Honest List)

1. **Single-Process WebSocket Fan-out**: `RealtimeManager` broadcasts within the running FastAPI process. Scaling to multiple backend replicas would require wiring PostgreSQL `LISTEN/NOTIFY` or Redis Pub/Sub across workers.
2. **Local Disk Attachment Storage**: Attachments are stored in a Docker volume (`/app/uploads`); multi-node production deployments would need S3-compatible object storage.
3. **No Dedicated Board Pagination for Columns With Huge Counts**: Tasks load in pages of 25 per column with "Load more", and search filters narrow results server-side, but jumping directly to page N inside a single Kanban column (vs list view) is linear via "Load more".
4. **Email & Password Reset Delivery**: Per assignment rules, password reset links and due-task digests write to server logs rather than sending real SMTP mail.
5. **CSRF Token Header**: Cookies use `HttpOnly` + `SameSite=Lax` + strict CORS, which protects standard modern browsers, though adding an explicit double-submit CSRF token would harden legacy cross-site edge cases.
