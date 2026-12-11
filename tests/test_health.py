import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.main import app


client = TestClient(app)


def test_health_check() -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_health_check_database_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def failing_execute(self: Session, statement) -> None:
        raise SQLAlchemyError("Simulated database failure")
    monkeypatch.setattr(Session, "execute", failing_execute)
    response = client.get("/health")
    assert response.status_code == 503
    assert response.json() == {"detail": "Database unavailable"}
