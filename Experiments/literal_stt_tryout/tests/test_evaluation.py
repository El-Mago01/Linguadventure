import json

import pytest

from app import create_app


SESSION_ID = "d252555d-27c4-4dc5-a694-7746c71c1ca4"


@pytest.fixture
def client_with_turn(tmp_path):
    session_directory = tmp_path / SESSION_ID
    session_directory.mkdir()
    (session_directory / "turn-1.json").write_text(
        json.dumps({"session_id": SESSION_ID, "turn_id": "turn-1"}),
        encoding="utf-8",
    )
    app = create_app({"TESTING": True, "RECORDINGS_ROOT": tmp_path})
    return app.test_client(), session_directory


def valid_evaluation():
    return {
        "branch_order": {"A": "chained", "B": "native"},
        "ratings": {
            "A": {
                "relevance": 4,
                "persona_consistency": 5,
                "voice_naturalness": 3,
            },
            "B": {
                "relevance": 5,
                "persona_consistency": 4,
                "voice_naturalness": 5,
            },
        },
        "normalization_flags": {
            "browser": True,
            "dedicated": False,
            "audio_native_diagnostic": False,
        },
        "notes": "B sounded less synthetic.",
    }


def test_evaluation_put_is_idempotent_and_persists_in_turn_metadata(client_with_turn):
    client, session_directory = client_with_turn
    evaluation = valid_evaluation()

    first = client.put(
        f"/api/sessions/{SESSION_ID}/turns/turn-1/evaluation", json=evaluation
    )
    second = client.put(
        f"/api/sessions/{SESSION_ID}/turns/turn-1/evaluation", json=evaluation
    )

    assert first.status_code == 200
    assert second.status_code == 200
    assert second.get_json() == {"evaluation": evaluation}
    metadata = json.loads(
        (session_directory / "turn-1.json").read_text(encoding="utf-8")
    )
    assert metadata["evaluation"] == evaluation


@pytest.mark.parametrize(
    "mutate",
    [
        lambda value: value["ratings"]["A"].update(relevance=6),
        lambda value: value.update(branch_order={"A": "native", "B": "native"}),
        lambda value: value["normalization_flags"].update(browser="yes"),
    ],
)
def test_evaluation_rejects_invalid_blinded_rating_payload(client_with_turn, mutate):
    client, _session_directory = client_with_turn
    evaluation = valid_evaluation()
    mutate(evaluation)

    response = client.put(
        f"/api/sessions/{SESSION_ID}/turns/turn-1/evaluation", json=evaluation
    )

    assert response.status_code == 400
    assert response.get_json() == {"error": "Invalid evaluation"}


def test_generated_audio_artifact_can_be_replayed_but_other_files_cannot(
    client_with_turn,
):
    client, session_directory = client_with_turn
    (session_directory / "turn-1-native.wav").write_bytes(b"RIFFgenerated-audio")

    audio = client.get(
        f"/api/sessions/{SESSION_ID}/artifacts/turn-1-native.wav"
    )
    metadata = client.get(f"/api/sessions/{SESSION_ID}/artifacts/turn-1.json")

    assert audio.status_code == 200
    assert audio.data == b"RIFFgenerated-audio"
    assert audio.content_type == "audio/x-wav"
    assert metadata.status_code == 404
