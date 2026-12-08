import os
import uuid
from urllib.parse import quote

import pytest
import requests

API = os.environ.get("API_URL", "http://localhost:8000")
EVENT_ID = 1  # wydarzenie z danych startowych (init.sql)
MISSING_ID = 999999


def unique_email():
    return f"test-{uuid.uuid4().hex[:8]}@example.com"


def create_registration(name="Test Testowy", user="pytest"):
    response = requests.post(
        f"{API}/api/events/{EVENT_ID}/registrations",
        json={"name": name, "email": unique_email()},
        headers={"X-User": user},
    )
    assert response.status_code == 201
    return response.json()


# ---------- /health ----------

def test_health():
    response = requests.get(f"{API}/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


# ---------- GET /api/events ----------

def test_get_events_returns_list():
    response = requests.get(f"{API}/api/events")
    assert response.status_code == 200
    events = response.json()
    assert isinstance(events, list)
    assert len(events) >= 1
    assert {"id", "title", "starts_at", "city", "capacity"} <= events[0].keys()


# ---------- GET /api/events/{id} ----------

def test_get_event():
    response = requests.get(f"{API}/api/events/{EVENT_ID}")
    assert response.status_code == 200
    assert response.json()["id"] == EVENT_ID


def test_get_event_not_found():
    response = requests.get(f"{API}/api/events/{MISSING_ID}")
    assert response.status_code == 404
    assert response.json() == {"detail": "Nie znaleziono wydarzenia"}


def test_get_event_invalid_id():
    response = requests.get(f"{API}/api/events/abc")
    assert response.status_code == 400


# ---------- POST /api/events/{id}/registrations ----------

def test_create_registration():
    email = unique_email()
    response = requests.post(
        f"{API}/api/events/{EVENT_ID}/registrations",
        json={"name": "Anna Nowak", "email": email},
    )
    assert response.status_code == 201
    data = response.json()
    assert isinstance(data["id"], int)
    assert data["event_id"] == EVENT_ID
    assert data["name"] == "Anna Nowak"
    assert data["email"] == email


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"name": "Anna Nowak"},
        {"email": "anna@example.com"},
        {"name": "   ", "email": "anna@example.com"},
        {"name": "Anna Nowak", "email": "to-nie-jest-email"},
        {"name": "A" * 101, "email": "anna@example.com"},
    ],
)
def test_create_registration_invalid_data(payload):
    response = requests.post(
        f"{API}/api/events/{EVENT_ID}/registrations",
        json=payload,
    )
    assert response.status_code == 400
    assert response.json() == {"detail": "Nieprawidłowe dane wejściowe"}


def test_create_registration_invalid_json():
    response = requests.post(
        f"{API}/api/events/{EVENT_ID}/registrations",
        data="to nie jest json",
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 400


def test_create_registration_event_not_found():
    response = requests.post(
        f"{API}/api/events/{MISSING_ID}/registrations",
        json={"name": "Anna Nowak", "email": unique_email()},
    )
    assert response.status_code == 404
    assert response.json() == {"detail": "Nie znaleziono wydarzenia"}


# ---------- PATCH /api/registrations/{id} ----------

def test_update_registration():
    registration = create_registration()
    new_email = unique_email()
    response = requests.patch(
        f"{API}/api/registrations/{registration['id']}",
        json={"email": new_email},
    )
    assert response.status_code == 200
    assert response.json()["email"] == new_email
    assert response.json()["name"] == registration["name"]


@pytest.mark.parametrize(
    "payload",
    [{}, {"name": ""}, {"email": "zly-email"}],
)
def test_update_registration_invalid_data(payload):
    registration = create_registration()
    response = requests.patch(
        f"{API}/api/registrations/{registration['id']}",
        json=payload,
    )
    assert response.status_code == 400


def test_update_registration_not_found():
    response = requests.patch(
        f"{API}/api/registrations/{MISSING_ID}",
        json={"name": "Nowe Imię"},
    )
    assert response.status_code == 404
    assert response.json() == {"detail": "Nie znaleziono zapisu"}


def test_update_cancelled_registration():
    registration = create_registration()
    requests.delete(f"{API}/api/registrations/{registration['id']}")
    response = requests.patch(
        f"{API}/api/registrations/{registration['id']}",
        json={"name": "Nowe Imię"},
    )
    assert response.status_code == 404


# ---------- DELETE /api/registrations/{id} ----------

def test_delete_registration():
    registration = create_registration()
    response = requests.delete(f"{API}/api/registrations/{registration['id']}")
    assert response.status_code == 200
    assert response.json() == {"message": "Zapis anulowany"}


def test_delete_registration_not_found():
    response = requests.delete(f"{API}/api/registrations/{MISSING_ID}")
    assert response.status_code == 404
    assert response.json() == {"detail": "Nie znaleziono zapisu"}


def test_delete_registration_twice():
    registration = create_registration()
    requests.delete(f"{API}/api/registrations/{registration['id']}")
    response = requests.delete(f"{API}/api/registrations/{registration['id']}")
    assert response.status_code == 404


# ---------- GET /api/registrations/{id}/history (zmiana od klienta) ----------

def test_history_not_found():
    response = requests.get(f"{API}/api/registrations/{MISSING_ID}/history")
    assert response.status_code == 404
    assert response.json() == {"detail": "Nie znaleziono zapisu"}


def test_history_records_every_change():
    registration = create_registration(name="Jan Testowy", user="dodajacy")
    reg_id = registration["id"]

    response = requests.patch(
        f"{API}/api/registrations/{reg_id}",
        json={"name": "Jan Zmieniony"},
        headers={"X-User": "edytujacy"},
    )
    assert response.status_code == 200

    response = requests.delete(
        f"{API}/api/registrations/{reg_id}",
        headers={"X-User": "anulujacy"},
    )
    assert response.status_code == 200

    response = requests.get(f"{API}/api/registrations/{reg_id}/history")
    assert response.status_code == 200
    history = response.json()

    assert [e["action"] for e in history] == ["created", "updated", "cancelled"]
    assert [e["changed_by"] for e in history] == ["dodajacy", "edytujacy", "anulujacy"]
    assert history[0]["name"] == "Jan Testowy"
    assert history[1]["name"] == "Jan Zmieniony"
    assert all(e["changed_at"] for e in history)


def test_history_default_user_is_anonim():
    response = requests.post(
        f"{API}/api/events/{EVENT_ID}/registrations",
        json={"name": "Bez Nagłówka", "email": unique_email()},
    )
    reg_id = response.json()["id"]

    history = requests.get(f"{API}/api/registrations/{reg_id}/history").json()
    assert history[0]["changed_by"] == "anonim"


def test_history_polish_characters_in_user():
    registration = create_registration(user=quote("Michał Żółw"))
    history = requests.get(
        f"{API}/api/registrations/{registration['id']}/history"
    ).json()
    assert history[0]["changed_by"] == "Michał Żółw"