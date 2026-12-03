import hashlib
import json
import os
from pathlib import Path
import re
import shutil
from time import perf_counter
from uuid import UUID

from flask import Flask, jsonify, render_template, request, send_from_directory

from dotenv import load_dotenv

from transcription import OpenAITranscriber
from languages import LANGUAGE_CATALOG
from audio_pipeline import AudioTurnComparator


def _is_valid_session_id(session_id):
    try:
        return str(UUID(session_id)) == session_id.lower()
    except (ValueError, AttributeError):
        return False


def _is_valid_evaluation(value):
    if not isinstance(value, dict):
        return False
    if value.get("branch_order") not in (
        {"A": "chained", "B": "native"},
        {"A": "native", "B": "chained"},
    ):
        return False
    ratings = value.get("ratings")
    dimensions = {"relevance", "persona_consistency", "voice_naturalness"}
    if not isinstance(ratings, dict) or set(ratings) != {"A", "B"}:
        return False
    for branch in ratings.values():
        if not isinstance(branch, dict) or set(branch) != dimensions:
            return False
        if any(type(rating) is not int or not 1 <= rating <= 5 for rating in branch.values()):
            return False
    flags = value.get("normalization_flags")
    expected_flags = {"browser", "dedicated", "audio_native_diagnostic"}
    if not isinstance(flags, dict) or set(flags) != expected_flags:
        return False
    if any(type(flag) is not bool for flag in flags.values()):
        return False
    return isinstance(value.get("notes", ""), str)


def create_app(config=None):
    load_dotenv(Path(__file__).parent / ".env")
    app = Flask(__name__)
    app.config.from_mapping(
        MAX_CONTENT_LENGTH=25 * 1024 * 1024,
        RECORDINGS_ROOT=Path(__file__).parent / "recordings",
        TRANSCRIBER=OpenAITranscriber(),
        TURN_COMPARATOR=None,
    )
    if config:
        app.config.update(config)
    if not app.config.get("TESTING") and app.config["TURN_COMPARATOR"] is None:
        app.config["TURN_COMPARATOR"] = AudioTurnComparator(
            transcriber=app.config["TRANSCRIBER"],
            config={
                "text_model": os.getenv("TEXT_MODEL", "gpt-4.1-mini"),
                "audio_model": os.getenv("AUDIO_MODEL", "gpt-audio-mini"),
                "audio_voice": os.getenv("AUDIO_VOICE", "alloy"),
            },
        )

    @app.errorhandler(413)
    def upload_too_large(_error):
        return jsonify(error="Audio upload is too large"), 413

    @app.get("/")
    def index():
        return render_template("index.html", languages=LANGUAGE_CATALOG)

    @app.post("/api/turns")
    def create_turn():
        for required_field in (
            "session_id",
            "turn_id",
            "language",
            "browser_transcript",
        ):
            if required_field not in request.form:
                return jsonify(error=f"Missing required field: {required_field}"), 400

        session_id = request.form["session_id"]
        turn_id = request.form["turn_id"]
        language = request.form["language"]
        browser_transcript = request.form["browser_transcript"]
        test_case_id = request.form.get("test_case_id")
        manual_reference = request.form.get("manual_reference", "")

        if not _is_valid_session_id(session_id):
            return jsonify(error="Invalid session_id"), 400
        if not re.fullmatch(r"turn-[1-9][0-9]*", turn_id):
            return jsonify(error="Invalid turn_id"), 400
        if language not in LANGUAGE_CATALOG:
            return jsonify(error="Unsupported language"), 400
        if test_case_id is not None:
            if test_case_id not in LANGUAGE_CATALOG[language]["test_cases"]:
                return jsonify(error="Unsupported test_case_id"), 400
            if not manual_reference.strip():
                return jsonify(error="Manual reference is required"), 400
        audio = request.files.get("audio")
        audio_extensions = {
            "audio/webm": "webm",
            "audio/ogg": "ogg",
            "audio/mp4": "m4a",
            "audio/wav": "wav",
            "audio/x-wav": "wav",
        }
        if audio is None or audio.mimetype not in audio_extensions:
            return jsonify(error="Unsupported audio type"), 400
        try:
            browser_alternatives = json.loads(
                request.form.get("browser_alternatives", "[]")
            )
            browser_confidence = float(request.form.get("browser_confidence", 0))
            if not isinstance(browser_alternatives, list):
                raise ValueError
            if not 0 <= browser_confidence <= 1:
                raise ValueError
        except (json.JSONDecodeError, TypeError, ValueError):
            return jsonify(error="Invalid browser diagnostics"), 400

        session_directory = Path(app.config["RECORDINGS_ROOT"]) / session_id
        audio_extension = audio_extensions[audio.mimetype]
        audio_path = session_directory / f"{turn_id}.{audio_extension}"
        metadata_path = session_directory / f"{turn_id}.json"
        possible_evidence = [metadata_path]
        possible_evidence.extend(
            session_directory / f"{turn_id}.{extension}"
            for extension in set(audio_extensions.values())
        )
        if any(path.exists() for path in possible_evidence):
            return jsonify(error="Turn already exists"), 409

        session_directory.mkdir(parents=True, exist_ok=True)
        audio.save(audio_path)

        comparison = None
        if app.config["TURN_COMPARATOR"] is not None:
            try:
                comparison = app.config["TURN_COMPARATOR"](
                    audio_path=audio_path,
                    locale=language,
                    persona_prompt=LANGUAGE_CATALOG[language]["persona_prompt"],
                    artifact_directory=session_directory,
                    artifact_prefix=turn_id,
                )
                dedicated = comparison["transcripts"]["dedicated"]
                provider = {
                    "status": dedicated["status"],
                    "latency_ms": dedicated.get("latency_ms", 0),
                }
                if dedicated["status"] == "ok":
                    provider["transcript"] = dedicated["text"]
                else:
                    provider["message"] = dedicated.get(
                        "message", "Dedicated transcription failed"
                    )
            except Exception as error:
                comparison = {"status": "error", "message": str(error)}
                started_at = perf_counter()
                try:
                    provider_transcript = app.config["TRANSCRIBER"](
                        audio_path, language
                    )
                    provider = {"status": "ok", "transcript": provider_transcript}
                except Exception as transcription_error:
                    provider = {"status": "error", "message": str(transcription_error)}
                provider["latency_ms"] = round((perf_counter() - started_at) * 1000)
        else:
            started_at = perf_counter()
            try:
                provider_transcript = app.config["TRANSCRIBER"](audio_path, language)
                provider = {"status": "ok", "transcript": provider_transcript}
            except Exception as error:
                provider = {"status": "error", "message": str(error)}
            provider["latency_ms"] = round((perf_counter() - started_at) * 1000)

        checksum = hashlib.sha256(browser_transcript.encode("utf-8")).hexdigest()
        metadata = {
            "session_id": session_id,
            "turn_id": turn_id,
            "language": language,
            "test_case_id": test_case_id,
            "manual_reference": manual_reference,
            "browser_transcript": browser_transcript,
            "browser_alternatives": browser_alternatives,
            "browser_confidence": browser_confidence,
            "recorded_at": request.form.get("recorded_at"),
            "browser": {"user_agent": request.user_agent.string},
            "browser_utf8_sha256": checksum,
            "recording": f"{session_id}/{turn_id}.{audio_extension}",
            "provider": provider,
        }
        if comparison is not None:
            metadata["comparison"] = comparison
        with metadata_path.open("w", encoding="utf-8") as file:
            json.dump(metadata, file, ensure_ascii=False, indent=2)

        return jsonify(metadata), 201

    @app.get("/api/sessions/<session_id>/artifacts/<artifact_name>")
    def get_artifact(session_id, artifact_name):
        if not _is_valid_session_id(session_id):
            return jsonify(error="Invalid session_id"), 400
        if not re.fullmatch(
            r"turn-[1-9][0-9]*-(?:normalized|chained|native)\.wav", artifact_name
        ):
            return jsonify(error="Artifact not found"), 404
        session_directory = Path(app.config["RECORDINGS_ROOT"]) / session_id
        if not (session_directory / artifact_name).is_file():
            return jsonify(error="Artifact not found"), 404
        return send_from_directory(session_directory, artifact_name)

    @app.put("/api/sessions/<session_id>/turns/<turn_id>/evaluation")
    def put_evaluation(session_id, turn_id):
        if not _is_valid_session_id(session_id):
            return jsonify(error="Invalid session_id"), 400
        if not re.fullmatch(r"turn-[1-9][0-9]*", turn_id):
            return jsonify(error="Invalid turn_id"), 400
        evaluation = request.get_json(silent=True)
        if not _is_valid_evaluation(evaluation):
            return jsonify(error="Invalid evaluation"), 400

        metadata_path = (
            Path(app.config["RECORDINGS_ROOT"]) / session_id / f"{turn_id}.json"
        )
        if not metadata_path.is_file():
            return jsonify(error="Turn not found"), 404
        with metadata_path.open(encoding="utf-8") as file:
            metadata = json.load(file)
        metadata["evaluation"] = evaluation
        temporary_path = metadata_path.with_suffix(".json.tmp")
        with temporary_path.open("w", encoding="utf-8") as file:
            json.dump(metadata, file, ensure_ascii=False, indent=2)
        temporary_path.replace(metadata_path)
        return jsonify(evaluation=evaluation)

    @app.delete("/api/sessions/<session_id>")
    def delete_session(session_id):
        if not _is_valid_session_id(session_id):
            return jsonify(error="Invalid session_id"), 400

        session_directory = Path(app.config["RECORDINGS_ROOT"]) / session_id
        if not session_directory.is_dir():
            return jsonify(error="Session not found"), 404
        shutil.rmtree(session_directory)
        return jsonify(deleted=session_id)

    return app


app = create_app()


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5050, debug=True, use_reloader=True)
