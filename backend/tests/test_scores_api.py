"""Points and achievements of the games, and the leaderboard."""

import uuid
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import update

from app.api import accounts
from app.db.session import SessionLocal
from app.main import app
from app.models import ScoreEvent, VoiceRecording
from app.scores import WEEK_POINTS
from tests.test_lexicon_api import pytestmark  # noqa: F401  (skip without data)
from tests.test_voice_api import record, setup  # noqa: F401  (cleans up test members)

LVIV = {"lng": 24.03, "lat": 49.84}


def member(name: str) -> TestClient:
    accounts._attempts.clear()
    browser = TestClient(app)
    response = browser.post(
        "/api/auth/register",
        json={
            "email": f"test-{uuid.uuid4().hex[:10]}@example.org",
            "password": "secret123",
            "name": name,
        },
    )
    assert response.status_code == 201
    return browser


def total(browser: TestClient) -> int:
    return browser.get("/api/scores/mine").json()["total"]


def test_a_speaker_earns_points_for_close_marks_and_a_week_in_the_game() -> None:
    speaker = member(f"Speaker {uuid.uuid4().hex[:6]}")
    created = speaker.post(
        "/api/voice/recordings",
        data={"language": "ukr", "scene": "rain", "duration_s": "20", "consent": "true",
              "adult": "true", "region": "UA-46"},
        files={"audio": ("voice.webm", b"\x1aE\xdf\xa3fake", "audio/webm")},
    ).json()
    assert "first_recording" in created["achievements"]
    for_achievements = 10 * len(created["achievements"])
    assert total(speaker) == for_achievements

    # A member's close mark gives the speaker a point; a guest's gives nothing
    TestClient(app).post(
        "/api/voice/guesses", json={"recording_id": created["id"], "voter": "guest-1234", **LVIV}
    )
    member("Player").post(
        "/api/voice/guesses", json={"recording_id": created["id"], "voter": "player-1", **LVIV}
    )
    assert total(speaker) == for_achievements + 1

    # A week in the game, not hidden
    with SessionLocal() as session:
        session.execute(
            update(VoiceRecording)
            .where(VoiceRecording.id == created["id"])
            .values(created_at=datetime.now(UTC) - timedelta(days=8))
        )
        session.commit()
    assert total(speaker) == for_achievements + 1 + WEEK_POINTS
    assert total(speaker) == for_achievements + 1 + WEEK_POINTS  # counted once

    # Deleting the recording takes its points back (not the achievements)
    speaker.delete(f"/api/voice/recordings/{created['id']}")
    assert total(speaker) == for_achievements


def test_the_leaderboard_ranks_members_by_week_and_hides_who_asks() -> None:
    tag = uuid.uuid4().hex[:6]
    first, second, hidden = (member(f"{n} {tag}") for n in ("Перша", "Друга", "Прихована"))
    ids = {}
    for name, browser in (("Перша", first), ("Друга", second), ("Прихована", hidden)):
        ids[name] = browser.get("/api/auth/me").json()["id"]
    now = datetime.now(UTC)
    with SessionLocal() as session:
        session.add_all([
            ScoreEvent(user_id=ids["Перша"], kind="guess", language="ukr", points=900_000,
                       created_at=now - timedelta(days=30)),
            ScoreEvent(user_id=ids["Перша"], kind="guess", language="ukr", points=5),
            ScoreEvent(user_id=ids["Друга"], kind="guess", language="pol", points=800_000),
            ScoreEvent(user_id=ids["Прихована"], kind="guess", language="pol", points=990_000),
        ])
        session.commit()
    hidden.put("/api/scores/visibility", json={"on_leaderboard": False})
    assert hidden.get("/api/scores/mine").json()["on_leaderboard"] is False

    def names(browser: TestClient, **params: str) -> list[tuple[str, bool]]:
        entries = browser.get("/api/scores/leaderboard", params=params).json()["entries"]
        return [(e["name"].split()[0], e["me"]) for e in entries if e["name"].endswith(tag)]

    assert names(first, period="all") == [("Перша", True), ("Друга", False)]
    assert names(first, period="week") == [("Друга", False), ("Перша", True)]
    assert names(second, period="all", language="pol") == [("Друга", True)]
