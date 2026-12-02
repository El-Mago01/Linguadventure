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
            message = SimpleNamespace(
                content=None,
                audio=SimpleNamespace(
                    data=base64.b64encode(b"chained-audio").decode("ascii"),
                    transcript="Chained persona reply",
                ),
            )
        else:
            message = SimpleNamespace(content="Chained persona reply", audio=None)

        return SimpleNamespace(
            choices=[SimpleNamespace(message=message)],
            usage=SimpleNamespace(model_dump=lambda: {"total_tokens": 12}),
        )


def test_comparator_produces_both_audio_architectures_from_one_recording(tmp_path):
    source = tmp_path / "turn-1.webm"
    source.write_bytes(b"student recording")
    completions = RecordingCompletions()
    client = SimpleNamespace(chat=SimpleNamespace(completions=completions))

    def convert(source_path, wav_path):
        assert source_path == source
        wav_path.write_bytes(b"normalized wav")

    comparator = AudioTurnComparator(
        transcriber=lambda _path, _locale: "The book on the table is",
        client=client,
        converter=convert,
        config={
            "text_model": "text-model",
            "audio_model": "audio-model",
            "audio_voice": "alloy",
        },
    )

    result = comparator(
        audio_path=source,
        locale="en-US",
        persona_prompt="Ask naturally about the learner's backpack.",
        artifact_directory=tmp_path,
        artifact_prefix="turn-1",
    )

    assert result["status"] == "ok"
    assert result["transcripts"]["dedicated"]["text"] == "The book on the table is"
    assert (
        result["transcripts"]["audio_native_diagnostic"]["text"]
        == "Audio model diagnostic transcript"
    )
    assert result["pipelines"]["chained"]["persona_text"] == "Chained persona reply"
    assert result["pipelines"]["chained"]["persona_audio_transcript"] == "Chained persona reply"
    assert result["pipelines"]["native"]["persona_text"] == "Native persona reply"
    assert (tmp_path / result["normalized_audio"]).read_bytes() == b"normalized wav"
    assert (
        tmp_path / result["pipelines"]["chained"]["persona_audio"]
    ).read_bytes() == b"chained-audio"
    assert (
        tmp_path / result["pipelines"]["native"]["persona_audio"]
    ).read_bytes() == b"native-audio"
    assert all(
        isinstance(value, int)
        for value in result["pipelines"]["chained"]["latency_ms"].values()
    )
    assert isinstance(result["latency_ms"]["conversion"], int)
    assert isinstance(result["pipelines"]["native"]["latency_ms"]["conversion"], int)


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
