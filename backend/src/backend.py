import os
from urllib.parse import unquote

import psycopg
from psycopg.rows import dict_row
from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class RegistrationCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=100)
    email: str = Field(max_length=255, pattern=EMAIL_PATTERN)


class RegistrationUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str | None = Field(default=None, min_length=1, max_length=100)
    email: str | None = Field(default=None, max_length=255, pattern=EMAIL_PATTERN)


app = FastAPI()


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request, exc):
    return JSONResponse(
        status_code=400,
        content={"detail": "Nieprawidłowe dane wejściowe"},
    )


app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Content-Type", "X-User"],
)


def get_connection():
    return psycopg.connect(
        host=os.environ.get("POSTGRES_HOST", "db"),
        dbname=os.environ["POSTGRES_DB"],
        user=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
        row_factory=dict_row,
    )


def user_name(x_user):
    name = unquote(x_user or "").strip()
    return name[:100] or "anonim"


def add_history(conn, registration, action, x_user):
    conn.execute(
        """
        INSERT INTO registration_history
            (registration_id, action, changed_by, name, email)
        VALUES (%s, %s, %s, %s, %s)
        """,
        (
            registration["id"],
            action,
            user_name(x_user),
            registration["name"],
            registration["email"],
        ),
    )


@app.get("/api/events")
def get_events():
    with get_connection() as conn:
        return conn.execute("""
            SELECT id, title, description, starts_at, location, address, city, capacity
            FROM events
            ORDER BY starts_at
        """).fetchall()


@app.get("/api/events/{event_id}")
def get_event(event_id: int):
    with get_connection() as conn:
        event = conn.execute(
            """
            SELECT id, title, description, starts_at,
                   location, address, city, capacity
            FROM events
            WHERE id = %s
            """,
            (event_id,),
        ).fetchone()

    if event is None:
        raise HTTPException(status_code=404, detail="Nie znaleziono wydarzenia")
    return event


@app.post("/api/events/{event_id}/registrations", status_code=201)
def create_registration(
    event_id: int,
    data: RegistrationCreate,
    x_user: str | None = Header(default=None),
):
    with get_connection() as conn:
        event = conn.execute(
            "SELECT id FROM events WHERE id = %s",
            (event_id,),
        ).fetchone()

        if event is None:
            raise HTTPException(status_code=404, detail="Nie znaleziono wydarzenia")

        registration = conn.execute(
            """
            INSERT INTO registrations (event_id, name, email)
            VALUES (%s, %s, %s)
            RETURNING id, event_id, name, email
            """,
            (event_id, data.name, data.email),
        ).fetchone()

        add_history(conn, registration, "created", x_user)

    return registration


@app.patch("/api/registrations/{registration_id}")
def update_registration(
    registration_id: int,
    data: RegistrationUpdate,
    x_user: str | None = Header(default=None),
):
    if data.name is None and data.email is None:
        raise HTTPException(status_code=400, detail="Nieprawidłowe dane wejściowe")

    with get_connection() as conn:
        registration = conn.execute(
            """
            UPDATE registrations
            SET name = COALESCE(%s, name),
                email = COALESCE(%s, email)
            WHERE id = %s AND cancelled_at IS NULL
            RETURNING id, event_id, name, email
            """,
            (data.name, data.email, registration_id),
        ).fetchone()

        if registration is None:
            raise HTTPException(status_code=404, detail="Nie znaleziono zapisu")

        add_history(conn, registration, "updated", x_user)

    return registration


@app.delete("/api/registrations/{registration_id}")
def delete_registration(
    registration_id: int,
    x_user: str | None = Header(default=None),
):
    with get_connection() as conn:
        registration = conn.execute(
            """
            UPDATE registrations
            SET cancelled_at = now()
            WHERE id = %s AND cancelled_at IS NULL
            RETURNING id, event_id, name, email
            """,
            (registration_id,),
        ).fetchone()

        if registration is None:
            raise HTTPException(status_code=404, detail="Nie znaleziono zapisu")

        add_history(conn, registration, "cancelled", x_user)

    return {"message": "Zapis anulowany"}


@app.get("/api/registrations/{registration_id}/history")
def get_registration_history(registration_id: int):
    with get_connection() as conn:
        registration = conn.execute(
            "SELECT id FROM registrations WHERE id = %s",
            (registration_id,),
        ).fetchone()

        if registration is None:
            raise HTTPException(status_code=404, detail="Nie znaleziono zapisu")

        return conn.execute(
            """
            SELECT id, action, changed_by, changed_at, name, email
            FROM registration_history
            WHERE registration_id = %s
            ORDER BY changed_at, id
            """,
            (registration_id,),
        ).fetchall()


@app.get("/health")
def health():
    return {"status": "ok"}