import psycopg2
from fastapi import FastAPI, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from psycopg2.extras import RealDictCursor

from .config import ConfigurationError
from .database import check_database_readiness, database_connection
from .schemas import EntryCreate, EntryResponse, SummaryResponse


app = FastAPI()


@app.exception_handler(ConfigurationError)
def configuration_error_handler(request: Request, error: ConfigurationError):
    """A misconfigured deployment is a server error, not a retryable outage."""
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "Database configuration is invalid."},
    )


@app.exception_handler(psycopg2.OperationalError)
def database_unavailable_handler(request: Request, error: psycopg2.OperationalError):
    """Connection failures are transient: clients may safely retry later."""
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={"detail": "Database is temporarily unavailable."},
    )


@app.exception_handler(psycopg2.Error)
def database_error_handler(request: Request, error: psycopg2.Error):
    """Other database errors are unexpected and need investigation."""
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "Database operation failed."},
    )


@app.get("/health")
def health_check():
    return {"status": "ok"}


@app.get("/ready")
def readiness_check():
    """Readiness: only send traffic to this app when the database is reachable."""
    check_database_readiness()
    return {"status": "ready"}


@app.post(
    "/entries",
    response_model=EntryResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_entry(entry: EntryCreate):
    with database_connection() as connection:
        with connection.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute(
                """
                INSERT INTO entries (amount, type, description, date)
                VALUES (%s, %s, %s, %s)
                RETURNING id, amount, type, description, date, created_at;
                """,
                (
                    entry.amount,
                    entry.type,
                    entry.description,
                    entry.date,
                ),
            )
            saved_entry = cursor.fetchone()

    return EntryResponse(**saved_entry)


@app.get("/entries", response_model=list[EntryResponse])
def get_entries():
    with database_connection() as connection:
        with connection.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute("""
                SELECT id, amount, type, description, date, created_at
                FROM entries
                ORDER BY date DESC, id DESC;
            """)
            entries = cursor.fetchall()

    return [EntryResponse(**entry) for entry in entries]


@app.put("/entries/{entry_id}", response_model=EntryResponse)
def update_entry(entry_id: int, entry: EntryCreate):
    with database_connection() as connection:
        with connection.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute(
                """
                UPDATE entries
                SET amount = %s,
                    type = %s,
                    description = %s,
                    date = %s
                WHERE id = %s
                RETURNING id, amount, type, description, date, created_at;
                """,
                (
                    entry.amount,
                    entry.type,
                    entry.description,
                    entry.date,
                    entry_id,
                ),
            )
            updated_entry = cursor.fetchone()

        if updated_entry is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Entry not found.",
            )

    return EntryResponse(**updated_entry)


@app.delete("/entries/{entry_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_entry(entry_id: int):
    with database_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                DELETE FROM entries
                WHERE id = %s
                RETURNING id;
                """,
                (entry_id,),
            )
            deleted_entry = cursor.fetchone()

        if deleted_entry is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Entry not found.",
            )

    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.get("/summary", response_model=SummaryResponse)
def get_summary():
    with database_connection() as connection:
        with connection.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute(
                """
                SELECT
                    COALESCE(SUM(amount) FILTER (WHERE type = 'income'), 0) AS total_income,
                    COALESCE(SUM(amount) FILTER (WHERE type = 'expense'), 0) AS total_expenses
                FROM entries;
                """
            )
            summary = cursor.fetchone()

    summary["balance"] = summary["total_income"] - summary["total_expenses"]
    return SummaryResponse(**summary)
