import wave
from types import SimpleNamespace

import pytest

from transcription import LocalWhisperTranscriber, OpenAITranscriber


def test_faster_whisper_can_decode_a_normalized_wav(tmp_path):
    from faster_whisper.audio import decode_audio

    audio_path = tmp_path / "normalized.wav"
    with wave.open(str(audio_path), "wb") as audio_file:
        audio_file.setnchannels(1)
        audio_file.setsampwidth(2)
        audio_file.setframerate(16000)
        audio_file.writeframes(b"\x00\x00" * 1600)

    samples = decode_audio(str(audio_path), sampling_rate=16000)

    assert samples.dtype.name == "float32"
    assert len(samples) == 1600


def test_local_whisper_transcriber_reuses_the_model_and_reports_cold_start(tmp_path):
    audio_path = tmp_path / "turn-1.wav"
    audio_path.write_bytes(b"normalized speech")
    load_count = 0
    requests = []

    class Segment:
        def __init__(self, text):
            self.text = text

    class Model:
        def transcribe(self, path, **options):
            requests.append((path, options))
            return iter([Segment(" I goed"), Segment(" there yesterday.")]), SimpleNamespace(
                language="en", language_probability=0.93
            )

    def load_model(**options):
        nonlocal load_count
        load_count += 1
        assert options == {
            "model_size_or_path": "small",
            "device": "cpu",
            "compute_type": "int8",
            "cpu_threads": 8,
        }
        return Model()

    transcriber = LocalWhisperTranscriber(model_loader=load_model)

    first = transcriber(audio_path, "en-US")
    second = transcriber(audio_path, "en-US")

    assert first["text"] == " I goed there yesterday."
    assert first["model"] == "faster-whisper/small"
    assert first["detected_language"] == "en"
    assert first["language_probability"] == 0.93
    assert first["cold_start"] is True
    assert second["cold_start"] is False
    assert first["latency_ms"]["load"] >= 0
    assert second["latency_ms"]["load"] == 0
    assert load_count == 1
    assert requests == [
        (
            str(audio_path),
            {
                "language": "en",
                "task": "transcribe",
                "beam_size": 5,
                "condition_on_previous_text": False,
                "vad_filter": False,
            },
        ),
        (
            str(audio_path),
            {
                "language": "en",
                "task": "transcribe",
                "beam_size": 5,
                "condition_on_previous_text": False,
                "vad_filter": False,
            },
        ),
    ]


def test_openai_transcriber_requests_literal_transcription_in_selected_language(tmp_path):
    audio_path = tmp_path / "turn-1.webm"
    audio_path.write_bytes(b"recorded speech")

    class RecordingTranscriptions:
        def create(self, **request):
            self.request = request
            return SimpleNamespace(text="um I I goed there")

    transcriptions = RecordingTranscriptions()
    client = SimpleNamespace(audio=SimpleNamespace(transcriptions=transcriptions))

    transcript = OpenAITranscriber(client=client)(audio_path, "en-US")

    assert transcript == "um I I goed there"
    assert transcriptions.request["model"] == "gpt-transcribe"
    assert transcriptions.request["languages"] == ["en"]
    assert transcriptions.request["response_format"] == "json"
    assert "fillers" in transcriptions.request["prompt"]
    assert "Do not correct grammar" in transcriptions.request["prompt"]
    assert transcriptions.request["file"].closed


def test_openai_transcriber_uses_portuguese_instructions_for_portuguese_audio(tmp_path):
    audio_path = tmp_path / "turn-1.webm"
    audio_path.write_bytes(b"fala gravada")

    class RecordingTranscriptions:
        def create(self, **request):
            self.request = request
            return SimpleNamespace(text="eu eu foi ontem")

    transcriptions = RecordingTranscriptions()
    client = SimpleNamespace(audio=SimpleNamespace(transcriptions=transcriptions))

    OpenAITranscriber(client=client)(audio_path, "pt-BR")

    assert transcriptions.request["languages"] == ["pt"]
    assert "Preserve hesitações" in transcriptions.request["prompt"]
    assert "Não corrija a gramática" in transcriptions.request["prompt"]


@pytest.mark.parametrize(
    ("locale", "expected_iso_code", "literal_instruction"),
    [
        ("pl-PL", "pl", "Nie poprawiaj gramatyki"),
        ("pt-PT", "pt", "Não corrijas a gramática"),
        ("pt-BR", "pt", "Não corrija a gramática"),
        ("it-IT", "it", "Non correggere la grammatica"),
        ("en-US", "en", "Do not correct grammar"),
        ("nl-NL", "nl", "Corrigeer de grammatica"),
        ("es-ES", "es", "No corrijas la gramática"),
        ("de-DE", "de", "Korrigiere weder Grammatik"),
    ],
)
def test_transcriber_uses_the_selected_languages_literal_prompt(
    tmp_path, locale, expected_iso_code, literal_instruction
):
    audio_path = tmp_path / "turn-1.webm"
    audio_path.write_bytes(b"recorded speech")

    class RecordingTranscriptions:
        def create(self, **request):
            self.request = request
            return SimpleNamespace(text="literal result")

    transcriptions = RecordingTranscriptions()
    client = SimpleNamespace(audio=SimpleNamespace(transcriptions=transcriptions))

    OpenAITranscriber(client=client)(audio_path, locale)

    assert transcriptions.request["languages"] == [expected_iso_code]
    assert literal_instruction in transcriptions.request["prompt"]
