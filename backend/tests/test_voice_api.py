"""The "Where is this voice from?" game: recording, rounds, marks and points."""

import uuid
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.api import accounts, voice
from app.api.voice import points_for
from app.config import MEDIA_DIR
from app.db.session import SessionLocal
from app.main import app
from app.models import ScoreEvent, User, VoiceRecording
from tests.test_lexicon_api import pytestmark  # noqa: F401  (skip without data)

AUDIO = b"\x1aE\xdf\xa3fake-webm"
KYIV = (30.52, 50.45)
LVIV = (24.03, 49.84)


@pytest.fixture(autouse=True)
def setup() -> Iterator[None]:
    voice._recent.clear()
    yield
    with SessionLocal() as session:
        for recording in session.scalars(
            select(VoiceRecording).join(User).where(User.email.like("test-%@example.org"))
        ):
            (MEDIA_DIR / recording.audio).unlink(missing_ok=True)
        session.execute(delete(User).where(User.email.like("test-%@example.org")))
        session.commit()


def new_member() -> TestClient:
    accounts._attempts.clear()
    browser = TestClient(app)
    response = browser.post(
        "/api/auth/register",
        json={
            "email": f"test-{uuid.uuid4().hex[:10]}@example.org",
            "password": "secret123",
            "name": "Мовець",
        },
    )
    assert response.status_code == 201
    return browser


def settlement(client: TestClient, q: str) -> int:
    return client.get("/api/settlements", params={"q": q}).json()[0]["id"]


def record(member: TestClient, **fields: str) -> int:
    data = {
        "language": "ukr",
        "scene": "football",
        "duration_s": "30",
        "consent": "true",
        "adult": "true",
        **fields,
    }
    response = member.post(
        "/api/voice/recordings",
        data=data,
        files={"audio": ("voice.webm", AUDIO, "audio/webm")},
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_points_come_in_steps_stretched_by_the_language() -> None:
    assert points_for(30, "ukr", True) == 110
    assert points_for(120, "ukr", False) == 50
    assert points_for(1200, "ukr", False) == 0
    # 300 km in the US is judged like ~86 km in Ukraine
    assert points_for(300, "eng", False) == 75


def test_a_player_marks_a_recording_once_and_learns_the_answer() -> None:
    speaker = new_member()
    recording_id = record(speaker, settlement_id=str(settlement(speaker, "Львів")))
    voter = "guest-browser-voice-1"

    # Before the mark: no place in the round nor on the recording's page
    round_ = (
        TestClient(app).get("/api/voice/round", params={"language": "ukr", "voter": voter}).json()
    )
    assert recording_id in [c["id"] for c in round_["cards"]]
    assert "lng" not in round_["cards"][0]
    page = (
        TestClient(app).get(f"/api/voice/recordings/{recording_id}", params={"voter": voter}).json()
    )
    assert page["answer"] is None

    # A mark in Kyiv: ~470 km, right country
    guess = {"recording_id": recording_id, "voter": voter, "lng": KYIV[0], "lat": KYIV[1]}
    result = TestClient(app).post("/api/voice/guesses", json=guess).json()
    assert 400 < result["mark"]["distance_km"] < 500
    assert result["mark"]["points"] == 25 + 10
    assert result["answer"]["place_names"]["uk"] == "Львів"
    assert not result["repeated"]

    # A second mark changes nothing, and the recording leaves the player's rounds
    again = {**guess, "lng": LVIV[0], "lat": LVIV[1]}
    result = TestClient(app).post("/api/voice/guesses", json=again).json()
    assert result["repeated"] and result["mark"]["points"] == 35
    round_ = (
        TestClient(app).get("/api/voice/round", params={"language": "ukr", "voter": voter}).json()
    )
    assert recording_id not in [c["id"] for c in round_["cards"]]


def test_members_collect_points_and_never_guess_their_own_recordings() -> None:
    speaker = new_member()
    recording_id = record(speaker, region="UA-46")  # only the oblast: its seat, Lviv

    own = {"recording_id": recording_id, "voter": "speaker-browser", "lng": 24.0, "lat": 49.8}
    assert speaker.post("/api/voice/guesses", json=own).status_code == 403
    round_ = speaker.get("/api/voice/round", params={"language": "ukr", "voter": "x" * 8})
    assert recording_id not in [c["id"] for c in round_.json()["cards"]]

    player = new_member()
    result = player.post("/api/voice/guesses", json={**own, "voter": "player-browser"}).json()
    assert result["mark"]["points"] == 110
    assert result["answer"]["place_names"]["uk"] == "Львівська область"
    assert player.get("/api/voice/score").json() == {"total": 110, "by_language": {"ukr": 110}}
    with SessionLocal() as session:
        assert session.scalar(select(ScoreEvent.points).where(ScoreEvent.ref_id == recording_id))

    page = speaker.get(f"/api/voice/recordings/{recording_id}", params={"voter": "x" * 8}).json()
    assert page["mine"] and page["guesses"] == 1 and page["answer"] is not None


def test_recording_needs_a_member_consent_and_a_place() -> None:
    guest = TestClient(app)
    response = guest.post(
        "/api/voice/recordings",
        data={
            "language": "ukr",
            "scene": "football",
            "duration_s": "30",
            "consent": "true",
            "adult": "true",
            "region": "UA-46",
        },
        files={"audio": ("voice.webm", AUDIO, "audio/webm")},
    )
    assert response.status_code == 401

    member = new_member()
    base = {"language": "ukr", "scene": "football", "duration_s": "30", "consent": "true"}
    files = {"audio": ("voice.webm", AUDIO, "audio/webm")}
    no_age = member.post(
        "/api/voice/recordings", data={**base, "adult": "false", "region": "UA-46"}, files=files
    )
    assert no_age.status_code == 422
    nowhere = member.post("/api/voice/recordings", data={**base, "adult": "true"}, files=files)
    assert nowhere.status_code == 422


def test_deleting_a_recording_or_the_account_deletes_the_file() -> None:
    speaker = new_member()
    first = record(speaker, region="UA-46")
    second = record(speaker, region="UA-46", scene="market")
    with SessionLocal() as session:
        files = [MEDIA_DIR / session.get(VoiceRecording, i).audio for i in (first, second)]
    assert all(f.exists() for f in files)

    assert speaker.delete(f"/api/voice/recordings/{first}").status_code == 204
    assert not files[0].exists()
    assert [r["id"] for r in speaker.get("/api/voice/mine").json()] == [second]

    assert speaker.delete("/api/auth/me").status_code == 204
    assert not files[1].exists()
    with SessionLocal() as session:
        assert session.get(VoiceRecording, second) is None
