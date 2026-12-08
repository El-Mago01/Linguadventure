import base64
from types import SimpleNamespace

from audio_pipeline import AudioTurnComparator, convert_to_wav


class RecordingCompletions:
    def __init__(self):
        self.requests = []

    def create(self, **request):
        self.requests.append(request)
        content = request["messages"][-1]["content"]
        has_input_audio = isinstance(content, list) and any(
            part.get("type") == "input_audio" for part in content
        )
        wants_audio = "audio" in request.get("modalities", [])

        if has_input_audio and wants_audio:
            message = SimpleNamespace(
                content=None,
                audio=SimpleNamespace(
                    data=base64.b64encode(b"native-audio").decode("ascii"),
                    transcript="Native persona reply",
                ),
            )
        elif has_input_audio:
            message = SimpleNamespace(
                content="Audio model diagnostic transcript",
                audio=None,
            )
        elif wants_audio:
            prompt = content
            if "Browser persona reply" in prompt:
                audio_bytes = b"browser-chain-audio"
                transcript = "Browser persona reply"
            elif "Local persona reply" in prompt:
                audio_bytes = b"local-chain-audio"
                transcript = "Local persona reply"
            else:
                audio_bytes = b"audio-transcript-chain-audio"
                transcript = "Audio transcript persona reply"
            message = SimpleNamespace(
                content=None,
                audio=SimpleNamespace(
                    data=base64.b64encode(audio_bytes).decode("ascii"),
                    transcript=transcript,
                ),
            )
        else:
            message = SimpleNamespace(
                content={
                    "Browser heard words": "Browser persona reply",
                    "The book on the table is": "Local persona reply",
                }.get(content, "Audio transcript persona reply"),
                audio=None,
            )

        return SimpleNamespace(
            choices=[SimpleNamespace(message=message)],
            usage=SimpleNamespace(model_dump=lambda: {"total_tokens": 12}),
        )


class RoleSensitiveCompletions(RecordingCompletions):
    def create(self, **request):
        content = request["messages"][-1]["content"]
        has_input_audio = isinstance(content, list) and any(
            part.get("type") == "input_audio" for part in content
        )
        wants_audio = "audio" in request.get("modalities", [])
        if has_input_audio and not wants_audio:
            self.requests.append(request)
            user_has_instruction = any(
                part.get("type") == "text" for part in content
            )
            has_system_instruction = any(
                message.get("role") == "system"
                and "Return only" in message.get("content", "")
                and "Do not answer" in message.get("content", "")
                and "Preserve fillers" in message.get("content", "")
                for message in request["messages"]
            )
            transcript = (
                "Audio model diagnostic transcript"
                if has_system_instruction and not user_has_instruction
                else "Please provide the audio you want transcribed."
            )
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(content=transcript, audio=None)
                    )
                ],
                usage=SimpleNamespace(model_dump=lambda: {"total_tokens": 12}),
            )
        return super().create(**request)


def test_audio_transcript_track_does_not_answer_the_transcription_instruction(
    tmp_path,
):
    source = tmp_path / "turn-1.webm"
    source.write_bytes(b"student recording")
    completions = RoleSensitiveCompletions()
    client = SimpleNamespace(chat=SimpleNamespace(completions=completions))

    def convert(_source_path, wav_path):
        wav_path.write_bytes(b"normalized wav")

    comparator = AudioTurnComparator(
        transcriber=lambda _path, _locale: {
            "status": "ok",
            "text": "The book on the table is",
            "model": "faster-whisper/small",
            "latency_ms": {"total": 1, "warm_total": 1},
        },
        client=client,
        converter=convert,
        track_orderer=lambda _seed, tracks: list(tracks),
        config={
            "text_model": "text-model",
            "audio_model": "audio-model",
            "audio_voice": "alloy",
        },
    )

    result = comparator(
        audio_path=source,
        locale="en-US",
        browser_transcript="Browser heard words",
        artifact_directory=tmp_path,
        artifact_prefix="turn-1",
    )

    assert (
        result["transcripts"]["audio_model"]["text"]
        == "Audio model diagnostic transcript"
    )


def test_comparator_produces_four_labeled_pipelines_from_one_recording(tmp_path):
    source = tmp_path / "turn-1.webm"
    source.write_bytes(b"student recording")
    completions = RecordingCompletions()
    client = SimpleNamespace(chat=SimpleNamespace(completions=completions))

    def convert(source_path, wav_path):
        assert source_path == source
        wav_path.write_bytes(b"normalized wav")

    def transcribe(path, locale):
        assert path == tmp_path / "turn-1-normalized.wav"
        assert locale == "en-US"
        return {
            "status": "ok",
            "text": "The book on the table is",
            "model": "faster-whisper/small",
            "detected_language": "en",
            "language_probability": 0.9,
            "cold_start": True,
            "latency_ms": {
                "load": 120,
                "inference": 30,
                "total": 150,
                "warm_total": 30,
            },
        }

    comparator = AudioTurnComparator(
        transcriber=transcribe,
        client=client,
        converter=convert,
        track_orderer=lambda _seed, tracks: list(tracks),
        config={
            "text_model": "text-model",
            "audio_model": "audio-model",
            "audio_voice": "alloy",
        },
    )

    result = comparator(
        audio_path=source,
        locale="en-US",
        browser_transcript="Browser heard words",
        artifact_directory=tmp_path,
        artifact_prefix="turn-1",
    )

    assert result["schema_version"] == 2
    assert result["status"] == "ok"
    assert result["execution_order"] == [
        "browser_transcript_chain",
        "local_whisper_chain",
        "audio_transcript_chain",
        "direct_native",
    ]
    assert result["transcripts"]["local_whisper"]["text"] == "The book on the table is"
    assert (
        result["transcripts"]["audio_model"]["text"]
        == "Audio model diagnostic transcript"
    )
    browser_pipeline = result["pipelines"]["browser_transcript_chain"]
    assert browser_pipeline["persona_text"] == "Browser persona reply"
    assert browser_pipeline["latency_ms"]["transcription"] == 0
    assert browser_pipeline["timing_note"] == (
        "Browser STT completed live before submission; path latency excludes recognition time."
    )
    assert result["pipelines"]["local_whisper_chain"]["persona_text"] == "Local persona reply"
    assert (
        result["pipelines"]["audio_transcript_chain"]["persona_text"]
        == "Audio transcript persona reply"
    )
    assert result["pipelines"]["direct_native"]["persona_text"] == "Native persona reply"
    assert (tmp_path / result["normalized_audio"]).read_bytes() == b"normalized wav"
    assert (
        tmp_path / browser_pipeline["persona_audio"]
    ).read_bytes() == b"browser-chain-audio"
    assert (
        tmp_path / result["pipelines"]["local_whisper_chain"]["persona_audio"]
    ).read_bytes() == b"local-chain-audio"
    assert (
        tmp_path / result["pipelines"]["audio_transcript_chain"]["persona_audio"]
    ).read_bytes() == b"audio-transcript-chain-audio"
    assert (
        tmp_path / result["pipelines"]["direct_native"]["persona_audio"]
    ).read_bytes() == b"native-audio"
    assert isinstance(result["latency_ms"]["conversion"], int)
    assert result["pipelines"]["local_whisper_chain"]["latency_ms"]["cold_start"] == 120
    assert isinstance(
        result["pipelines"]["direct_native"]["latency_ms"]["observed_total"], int
    )
    expected_system = (
        "You are a friendly local conversation partner. Respond naturally to the "
        "learner in locale en-US. Answer only the learner's current message and do "
        "not introduce unrelated topics. Infer their intended meaning even when "
        "they make non-native mistakes. Do not act as a tutor or explicitly "
        "correct them."
    )
    persona_systems = [
        message["content"]
        for request in completions.requests
        for message in request["messages"]
        if message["role"] == "system"
        and "speech-to-text engine" not in message["content"]
    ]
    assert persona_systems == [expected_system] * 4
    completion_times = []
    for pipeline_name in result["execution_order"]:
        latency = result["pipelines"][pipeline_name]["latency_ms"]
        assert 0 <= latency["started_after"] <= latency["completed_after"]
        completion_times.append(latency["completed_after"])
    assert completion_times == sorted(completion_times)


def test_audio_conversion_uses_a_bounded_shell_free_ffmpeg_command(tmp_path):
    source = tmp_path / "turn.webm"
    destination = tmp_path / "turn-normalized.wav"
    source.write_bytes(b"source audio")
    calls = []

    def run(command, **options):
        calls.append((command, options))
        destination.write_bytes(b"wav audio")
        return SimpleNamespace(returncode=0)

    convert_to_wav(source, destination, runner=run)

    command, options = calls[0]
    assert command == [
        "ffmpeg",
        "-nostdin",
        "-y",
        "-i",
        str(source),
        "-ac",
        "1",
        "-ar",
        "16000",
        "-c:a",
        "pcm_s16le",
        str(destination),
    ]
    assert options == {"check": True, "capture_output": True, "timeout": 30}
    assert destination.read_bytes() == b"wav audio"


def test_failed_local_whisper_track_does_not_hide_the_two_audio_model_tracks(
    tmp_path,
):
    source = tmp_path / "turn-2.webm"
    source.write_bytes(b"student recording")
    completions = RecordingCompletions()
    client = SimpleNamespace(chat=SimpleNamespace(completions=completions))

    def convert(_source_path, wav_path):
        wav_path.write_bytes(b"normalized wav")

    def unavailable_whisper(_path, _locale):
        raise RuntimeError("local model could not load")

    comparator = AudioTurnComparator(
        transcriber=unavailable_whisper,
        client=client,
        converter=convert,
        track_orderer=lambda _seed, tracks: list(tracks),
        config={
            "text_model": "text-model",
            "audio_model": "audio-model",
            "audio_voice": "alloy",
        },
    )

    result = comparator(
        audio_path=source,
        locale="en-US",
        browser_transcript="Browser heard words",
        artifact_directory=tmp_path,
        artifact_prefix="turn-2",
    )

    assert result["status"] == "partial"
    failed_pipeline = result["pipelines"]["local_whisper_chain"]
    assert failed_pipeline["status"] == "error"
    assert failed_pipeline["message"] == "local model could not load"
    failed_latency = failed_pipeline["latency_ms"]
    assert failed_latency["started_after"] <= failed_latency["completed_after"]
    assert failed_latency["attempted_total"] >= 0
    assert result["transcripts"]["local_whisper"] == {
        "status": "error",
        "message": "local model could not load",
    }
    assert result["pipelines"]["audio_transcript_chain"]["status"] == "ok"
    assert result["pipelines"]["direct_native"]["status"] == "ok"
    assert result["pipelines"]["browser_transcript_chain"]["status"] == "ok"
