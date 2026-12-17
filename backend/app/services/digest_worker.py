import logging
from collections import defaultdict
from datetime import date
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.company import Company, CompanyMembership, CompanyRole
from app.models.events import DigestDelivery
from app.models.project import BoardColumn
from app.models.task import Task
from app.models.user import User
from app.security import utc_now

logger = logging.getLogger("teamboard.digest")


def run_digest_cycle(db: Session, target_date: date | None = None) -> int:
    """Send daily due-task digests to the log at most once per (company, user, day)."""
    digest_day = target_date or date.today()

    # Fetch tasks due on or before digest_day that are not in a "Done" column
    rows = db.execute(
        select(Task, BoardColumn.name, Company.name)
        .join(BoardColumn, BoardColumn.id == Task.column_id)
        .join(Company, Company.id == Task.company_id)
        .where(Task.due_date.is_not(None), Task.due_date <= digest_day)
    ).all()

    grouped: dict[tuple[UUID, UUID], list[tuple[Task, str]]] = defaultdict(list)

    # Preload company owners for unassigned due tasks
    company_owners: dict[UUID, list[UUID]] = defaultdict(list)
    owner_rows = db.execute(
        select(CompanyMembership.company_id, CompanyMembership.user_id).where(
            CompanyMembership.role == CompanyRole.OWNER
        )
    ).all()
    for cid, uid in owner_rows:
        company_owners[cid].append(uid)

    for task, col_name, company_name in rows:
        if col_name.strip().lower() == "done":
            continue
        if task.assignee_id is not None:
            grouped[(task.company_id, task.assignee_id)].append((task, company_name))
        else:
            for owner_id in company_owners.get(task.company_id, []):
                grouped[(task.company_id, owner_id)].append((task, company_name))

    sent_count = 0
    for (company_id, user_id), items in grouped.items():
        user = db.get(User, user_id)
        if user is None:
            continue

        # Savepoint + unique constraint guarantees idempotency across retries and workers
        try:
            with db.begin_nested():
                db.add(
                    DigestDelivery(
                        company_id=company_id,
                        user_id=user_id,
                        digest_date=digest_day,
                        task_count=len(items),
                        sent_at=utc_now(),
                    )
                )
                db.flush()
        except IntegrityError:
            continue

        company_name = items[0][1]
        titles = ", ".join(f"'{t.title}' (due {t.due_date})" for t, _ in items[:5])
        summary = (
            f"[TeamBoard Digest] date={digest_day.isoformat()} to={user.email} "
            f"company='{company_name}' count={len(items)} tasks=[{titles}]"
        )
        logger.info(summary)
        print(summary, flush=True)
        sent_count += 1

    db.commit()
    return sent_count
