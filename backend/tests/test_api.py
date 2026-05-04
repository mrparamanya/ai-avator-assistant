from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.main import app


client = TestClient(app)


def test_health_returns_ok():
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert "groq_configured" in response.json()


def test_livekit_token_requires_configuration():
    app.dependency_overrides[get_settings] = lambda: Settings(
        livekit_url="",
        livekit_api_key="",
        livekit_api_secret="",
    )
    response = client.post(
        "/livekit/token",
        json={"room_name": "demo", "identity": "user-1"},
    )
    app.dependency_overrides.clear()

    assert response.status_code == 400
    assert "LiveKit is not configured" in response.json()["detail"]


def test_session_interrupt_endpoint():
    response = client.post("/sessions/test-session/interrupt")

    assert response.status_code == 200
    assert response.json()["session_id"] == "test-session"
    assert response.json()["interrupted"] is True


def test_session_memory_can_be_read_and_cleared():
    response = client.get("/sessions/test-session/memory")
    assert response.status_code == 200
    assert response.json()["session_id"] == "test-session"

    delete_response = client.delete("/sessions/test-session/memory")
    assert delete_response.status_code == 200
    assert delete_response.json()["messages"] == []
