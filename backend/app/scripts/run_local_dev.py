"""Local dev runner fallback when Docker/PostgreSQL is not installed on the host."""
import os

os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///./teamboard_local.db")

import uvicorn

from app.db import Base, engine
import app.models  # noqa: F401


def main() -> None:
    Base.metadata.create_all(bind=engine)
    uvicorn.run("app.main:app", host="127.0.0.1", port=8000, reload=False)


if __name__ == "__main__":
    main()
