from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.src.main import app

pytestmark = pytest.mark.integration

client = TestClient(app)


def unique_description(prefix: str) -> str:
    return f"{prefix} {uuid4()}"


def delete_by_id(db_connection, entry_id: int) -> None:
    with db_connection.cursor() as cursor:
        cursor.execute("DELETE FROM entries WHERE id = %s", (entry_id,))
    db_connection.commit()


def delete_by_description(db_connection, description: str) -> None:
    with db_connection.cursor() as cursor:
        cursor.execute("DELETE FROM entries WHERE description = %s", (description,))
    db_connection.commit()


def test_create_and_retrieve_entry(db_connection):
    description = unique_description("create-retrieve")

    payload = {
        "amount": 2500,
        "type": "expense",
        "description": description,
        "date": "2026-11-13",
    }

    try:
        create_response = client.post("/entries", json=payload)
        assert create_response.status_code == 201

        created_entry = create_response.json()
        assert created_entry["amount"] == "2500.00"
        assert created_entry["type"] == "expense"
        assert created_entry["description"] == description

        get_response = client.get("/entries")
        assert get_response.status_code == 200
        assert any(entry["id"] == created_entry["id"] for entry in get_response.json())
    finally:
        delete_by_description(db_connection, description)


def test_update_entry(db_connection):
    description = unique_description("update-original")
    updated_description = unique_description("update-updated")
    created_id = None

    try:
        create_response = client.post(
            "/entries",
            json={
                "amount": 2500,
                "type": "expense",
                "description": description,
                "date": "2026-11-13",
            },
        )
        assert create_response.status_code == 201
        created_id = create_response.json()["id"]

        update_response = client.put(
            f"/entries/{created_id}",
            json={
                "amount": 3000,
                "type": "income",
                "description": updated_description,
                "date": "2026-11-14",
            },
        )
        assert update_response.status_code == 200
        updated_entry = update_response.json()
        assert updated_entry["amount"] == "3000.00"
        assert updated_entry["type"] == "income"
        assert updated_entry["description"] == updated_description
        assert updated_entry["date"] == "2026-11-14"
    finally:
        if created_id is not None:
            delete_by_id(db_connection, created_id)
        delete_by_description(db_connection, updated_description)


def test_update_nonexistent_entry(db_connection):
    description = unique_description("update-nonexistent")
    create_response = client.post(
        "/entries",
        json={
            "amount": 10,
            "type": "expense",
            "description": description,
            "date": "2026-11-14",
        },
    )
    assert create_response.status_code == 201
    missing_id = create_response.json()["id"]

    try:
        delete_by_id(db_connection, missing_id)
        response = client.put(
            f"/entries/{missing_id}",
            json={
                "amount": 3000,
                "type": "income",
                "description": unique_description("should-not-exist"),
                "date": "2026-11-14",
            },
        )
        assert response.status_code == 404
        assert response.json() == {"detail": "Entry not found."}
    finally:
        delete_by_id(db_connection, missing_id)


def test_delete_entry(db_connection):
    description = unique_description("delete")
    payload = {
        "amount": 2500,
        "type": "expense",
        "description": description,
        "date": "2026-11-16",
    }

    create_response = client.post("/entries", json=payload)
    assert create_response.status_code == 201
    entry_id = create_response.json()["id"]

    try:
        delete_response = client.delete(f"/entries/{entry_id}")
        assert delete_response.status_code == 204
        assert delete_response.content == b""

        get_response = client.get("/entries")
        remaining_ids = [entry["id"] for entry in get_response.json()]
        assert entry_id not in remaining_ids
    finally:
        delete_by_id(db_connection, entry_id)


def test_delete_nonexistent_entry(db_connection):
    description = unique_description("delete-nonexistent")
    create_response = client.post(
        "/entries",
        json={
            "amount": 10,
            "type": "expense",
            "description": description,
            "date": "2026-11-16",
        },
    )
    assert create_response.status_code == 201
    missing_id = create_response.json()["id"]

    try:
        delete_by_id(db_connection, missing_id)
        response = client.delete(f"/entries/{missing_id}")
        assert response.status_code == 404
        assert response.json() == {"detail": "Entry not found."}
    finally:
        delete_by_id(db_connection, missing_id)


def test_get_summary(db_connection):
    created_ids = []
    baseline_response = client.get("/summary")
    assert baseline_response.status_code == 200
    baseline = baseline_response.json()

    try:
        for payload in (
            {
                "amount": 10000,
                "type": "income",
                "description": unique_description("summary-income"),
                "date": "2026-11-16",
            },
            {
                "amount": 3000,
                "type": "expense",
                "description": unique_description("summary-expense"),
                "date": "2026-11-16",
            },
        ):
            response = client.post("/entries", json=payload)
            assert response.status_code == 201
            created_ids.append(response.json()["id"])

        response = client.get("/summary")
        assert response.status_code == 200
        summary = response.json()

        assert Decimal(summary["total_income"]) == (
            Decimal(baseline["total_income"]) + Decimal("10000.00")
        )
        assert Decimal(summary["total_expenses"]) == (
            Decimal(baseline["total_expenses"]) + Decimal("3000.00")
        )
        assert Decimal(summary["balance"]) == (
            Decimal(baseline["balance"]) + Decimal("7000.00")
        )
    finally:
        for entry_id in created_ids:
            delete_by_id(db_connection, entry_id)
