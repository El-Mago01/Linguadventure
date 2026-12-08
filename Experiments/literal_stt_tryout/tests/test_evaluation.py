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
        "schema_version": 2,
        "ratings": {
            "browser_transcript_chain": {
                "relevance": 4,
                "persona_consistency": 4,
                "voice_naturalness": 3,
                "mistake_tolerance": 4,
            },
            "local_whisper_chain": {
                "relevance": 4,
                "persona_consistency": 5,
                "voice_naturalness": 3,
                "mistake_tolerance": 5,
            },
            "audio_transcript_chain": {
                "relevance": 3,
                "persona_consistency": 4,
                "voice_naturalness": 4,
                "mistake_tolerance": 3,
            },
            "direct_native": {
                "relevance": 5,
                "persona_consistency": 4,
                "voice_naturalness": 5,
                "mistake_tolerance": 4,
            },
        },
        "normalization_flags": {
            "browser": True,
            "local_whisper": False,
            "audio_model": False,
        },
        "notes": "The direct path handled the learner's mistake most naturally.",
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
        lambda value: value["ratings"]["local_whisper_chain"].update(relevance=6),
        lambda value: value["ratings"].update(unknown_pipeline={}),
        lambda value: value["normalization_flags"].update(browser="yes"),
    ],
)
def test_evaluation_rejects_invalid_four_pipeline_payload(client_with_turn, mutate):
    client, _session_directory = client_with_turn
    evaluation = valid_evaluation()
    mutate(evaluation)

    response = client.put(
        f"/api/sessions/{SESSION_ID}/turns/turn-1/evaluation", json=evaluation
    )

    assert response.status_code == 400
    assert response.get_json() == {"error": "Invalid evaluation"}


def test_evaluation_accepts_ratings_for_only_the_successful_pipelines(client_with_turn):
    client, _session_directory = client_with_turn
    evaluation = valid_evaluation()
    evaluation["ratings"] = {
        "direct_native": evaluation["ratings"]["direct_native"]
    }

    response = client.put(
        f"/api/sessions/{SESSION_ID}/turns/turn-1/evaluation", json=evaluation
    )

    assert response.status_code == 200
    assert response.get_json()["evaluation"] == evaluation


def test_legacy_blinded_evaluation_remains_read_write_compatible(client_with_turn):
    client, _session_directory = client_with_turn
    evaluation = {
        "branch_order": {"A": "chained", "B": "native"},
        "ratings": {
            branch: {
                "relevance": 4,
                "persona_consistency": 5,
                "voice_naturalness": 3,
            }
            for branch in ("A", "B")
        },
        "normalization_flags": {
            "browser": True,
            "dedicated": False,
            "audio_native_diagnostic": False,
        },
        "notes": "Legacy record",
    }

    response = client.put(
        f"/api/sessions/{SESSION_ID}/turns/turn-1/evaluation", json=evaluation
    )

    assert response.status_code == 200


def test_generated_audio_artifact_can_be_replayed_but_other_files_cannot(
    client_with_turn,
):
    client, session_directory = client_with_turn
    (session_directory / "turn-1-direct-native.wav").write_bytes(b"RIFFgenerated-audio")

    audio = client.get(
        f"/api/sessions/{SESSION_ID}/artifacts/turn-1-direct-native.wav"
    )
    metadata = client.get(f"/api/sessions/{SESSION_ID}/artifacts/turn-1.json")

    assert audio.status_code == 200
    assert audio.data == b"RIFFgenerated-audio"
    assert audio.content_type == "audio/x-wav"
    assert metadata.status_code == 404


def test_browser_timing_put_is_idempotent_and_preserves_server_timing(
    client_with_turn,
):
    client, session_directory = client_with_turn
    metadata_path = session_directory / "turn-1.json"
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    metadata["timing"] = {"server_processing_ms": 730}
    metadata_path.write_text(json.dumps(metadata), encoding="utf-8")
    timing = {
        "schema_version": 1,
        "fetch_to_headers_ms": 1200,
        "payload_decode_ms": 13,
    }
    url = f"/api/sessions/{SESSION_ID}/turns/turn-1/timing"

    first = client.put(url, json=timing)
    second = client.put(url, json=timing)

    expected = {**timing, "round_trip_to_payload_ms": 1213}
    assert first.status_code == 200
    assert second.get_json() == {"client_timing": expected}
    stored = json.loads(metadata_path.read_text(encoding="utf-8"))
    assert stored["timing"] == {
        "server_processing_ms": 730,
        "client": expected,
    }


@pytest.mark.parametrize(
    "timing",
    [
        {"schema_version": 1, "fetch_to_headers_ms": -1, "payload_decode_ms": 2},
        {"schema_version": 1, "fetch_to_headers_ms": True, "payload_decode_ms": 2},
        {"schema_version": 1, "fetch_to_headers_ms": 3_600_001, "payload_decode_ms": 2},
        {"schema_version": 1, "fetch_to_headers_ms": 10, "payload_decode_ms": 2, "extra": 1},
    ],
)
def test_browser_timing_rejects_invalid_measurements(client_with_turn, timing):
    client, _session_directory = client_with_turn

    response = client.put(
        f"/api/sessions/{SESSION_ID}/turns/turn-1/timing", json=timing
    )

    assert response.status_code == 400
    assert response.get_json() == {"error": "Invalid timing"}
