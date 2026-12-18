"""Demonstrate PostgreSQL EXPLAIN ANALYZE before and after indexes on 50,000 tasks.

Usage:
    python -m app.scripts.benchmark_search
"""
import time

from sqlalchemy import text

from app.db import engine
from app.scripts.seed_50k import seed_50k

QUERY_SQL = """
EXPLAIN (ANALYZE, BUFFERS)
SELECT id, title, priority, position
FROM tasks
WHERE company_id = :cid
  AND project_id = :pid
  AND (title ILIKE :term OR description ILIKE :term)
ORDER BY position ASC, id ASC
LIMIT 25 OFFSET 0;
"""


def _run_explain(conn, cid: str, pid: str, label: str) -> float:
    start = time.perf_counter()
    rows = conn.execute(
        text(QUERY_SQL), {"cid": cid, "pid": pid, "term": "%needle_latency_target%"}
    ).fetchall()
    elapsed_ms = (time.perf_counter() - start) * 1000.0
    print(f"\n=== {label} (wall={elapsed_ms:.2f} ms) ===")
    for (line,) in rows:
        print(line)
    return elapsed_ms


def main() -> None:
    info = seed_50k(50_000)
    cid = info["company_id"]
    pid = info["project_id"]

    with engine.begin() as conn:
        # 1. Measure BEFORE indexes (drop search/board indexes temporarily)
        conn.execute(text("DROP INDEX IF EXISTS ix_tasks_title_trgm"))
        conn.execute(text("DROP INDEX IF EXISTS ix_tasks_description_trgm"))
        conn.execute(text("DROP INDEX IF EXISTS ix_tasks_board_order"))
        conn.execute(text("ANALYZE tasks"))
        before_ms = _run_explain(conn, cid, pid, "BEFORE INDEXES")

        # 2. Restore indexes and measure AFTER
        conn.execute(text("CREATE INDEX IF NOT EXISTS ix_tasks_title_trgm ON tasks USING gin (title gin_trgm_ops)"))
        conn.execute(text("CREATE INDEX IF NOT EXISTS ix_tasks_description_trgm ON tasks USING gin (description gin_trgm_ops)"))
        conn.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_tasks_board_order ON tasks (company_id, project_id, column_id, position, id)"
            )
        )
        conn.execute(text("ANALYZE tasks"))
        after_ms = _run_explain(conn, cid, pid, "AFTER INDEXES")

    print(f"\nSummary: before={before_ms:.2f} ms, after={after_ms:.2f} ms (target < 300 ms)")


if __name__ == "__main__":
    main()
