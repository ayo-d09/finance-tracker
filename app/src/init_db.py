"""Database schema initialization.

Keep CREATE_TABLE_SQL as the canonical schema for now. When we introduce Alembic
in a later milestone, this module can be retired or used only by simple local/dev
workflows.
"""

from __future__ import annotations

from .database import database_connection

CREATE_TABLE_SQL = """
    CREATE TABLE IF NOT EXISTS entries (
        id SERIAL PRIMARY KEY,
        amount NUMERIC(12, 2) NOT NULL CHECK (amount > 0),
        type VARCHAR(10) NOT NULL CHECK (type IN ('income', 'expense')),
        description VARCHAR(500) NOT NULL,
        date DATE NOT NULL,
        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
"""


def create_tables():
    with database_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(CREATE_TABLE_SQL)

    print("Entries table created successfully.")


if __name__ == "__main__":
    create_tables()
