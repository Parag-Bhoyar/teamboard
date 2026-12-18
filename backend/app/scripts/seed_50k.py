"""Seed 50,000 synthetic tasks for performance and pagination verification.

Usage:
    python -m app.scripts.seed_50k
"""
import random
import uuid
from datetime import date, timedelta

from sqlalchemy import select

from app.db import SessionLocal
from app.models.company import Company, CompanyMembership, CompanyRole
from app.models.project import BoardColumn, Project
from app.models.task import Task, TaskPriority
from app.models.user import User
from app.security import hash_password, utc_now

TOPICS = [
    "Authentication",
    "Billing",
    "Search Index",
    "Board Drag",
    "Notifications",
    "Audit Log",
    "Accessibility",
    "Export",
    "Webhook",
    "Onboarding",
]
VERBS = ["Fix", "Build", "Optimize", "Review", "Refactor", "Test", "Document", "Harden"]


def seed_50k(total_tasks: int = 50_000) -> dict[str, str]:
    rng = random.Random(42)
    now = utc_now()

    with SessionLocal() as db:
        existing_demo = db.scalar(select(User).where(User.email == "demo.owner@northstar.example.com"))
        if existing_demo is None:
            owner = User(
                email="demo.owner@northstar.example.com",
                password_hash=hash_password("DemoPass123!"),
                display_name="Demo Owner",
                created_at=now,
            )
            member = User(
                email="demo.member@northstar.example.com",
                password_hash=hash_password("DemoPass123!"),
                display_name="Demo Member",
                created_at=now,
            )
            viewer = User(
                email="demo.viewer@northstar.example.com",
                password_hash=hash_password("DemoPass123!"),
                display_name="Demo Viewer",
                created_at=now,
            )
            db.add_all([owner, member, viewer])
            db.flush()
        else:
            owner = existing_demo
            member = db.scalar(select(User).where(User.email == "demo.member@northstar.example.com")) or owner
            viewer = db.scalar(select(User).where(User.email == "demo.viewer@northstar.example.com")) or owner

        company = Company(name="Northstar Synthetic Labs", created_at=now)
        db.add(company)
        db.flush()

        db.add_all(
            [
                CompanyMembership(company_id=company.id, user_id=owner.id, role=CompanyRole.OWNER, created_at=now),
                CompanyMembership(company_id=company.id, user_id=member.id, role=CompanyRole.MEMBER, created_at=now),
                CompanyMembership(company_id=company.id, user_id=viewer.id, role=CompanyRole.VIEWER, created_at=now),
            ]
        )

        project = Project(
            company_id=company.id,
            name="50k Scale Benchmark Board",
            description="Synthetic dataset for pagination and sub-300ms search verification.",
            created_at=now,
        )
        db.add(project)
        db.flush()

        cols = [
            BoardColumn(company_id=company.id, project_id=project.id, name="To Do", position=1000.0),
            BoardColumn(company_id=company.id, project_id=project.id, name="In Progress", position=2000.0),
            BoardColumn(company_id=company.id, project_id=project.id, name="Done", position=3000.0),
        ]
        db.add_all(cols)
        db.commit()

        assignees = [owner.id, member.id, None]
        priorities = [TaskPriority.LOW, TaskPriority.MEDIUM, TaskPriority.HIGH, TaskPriority.URGENT]
        batch_size = 5000
        today = date.today()

        for offset in range(0, total_tasks, batch_size):
            rows = []
            end = min(offset + batch_size, total_tasks)
            for i in range(offset, end):
                col = cols[i % len(cols)]
                topic = TOPICS[i % len(TOPICS)]
                verb = VERBS[(i // len(TOPICS)) % len(VERBS)]
                keyword = "needle_latency_target" if i % 2500 == 0 else f"batch_{i // 100}"
                rows.append(
                    {
                        "id": uuid.uuid4(),
                        "company_id": company.id,
                        "project_id": project.id,
                        "column_id": col.id,
                        "assignee_id": rng.choice(assignees),
                        "title": f"{verb} {topic} #{i + 1}",
                        "description": f"Synthetic work item {i + 1} covering {topic} ({keyword}).",
                        "priority": priorities[i % len(priorities)],
                        "due_date": today + timedelta(days=(i % 30) - 5),
                        "position": float((i + 1) * 1000),
                        "version": 1,
                        "created_at": now,
                        "updated_at": now,
                    }
                )
            db.bulk_insert_mappings(Task, rows)
            db.commit()
            print(f"Inserted {end}/{total_tasks} synthetic tasks...", flush=True)

        return {
            "company_id": str(company.id),
            "project_id": str(project.id),
            "owner_email": owner.email,
        }


if __name__ == "__main__":
    info = seed_50k()
    print("Seed complete:", info)
