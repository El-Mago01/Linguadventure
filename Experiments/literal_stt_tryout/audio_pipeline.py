import base64
import subprocess
from time import perf_counter

from openai import OpenAI

from languages import get_language

MODEL = "gpt-transcribe"
# MODEL = "gpt-audio-1.5"

class AudioTurnComparator:
    def __init__(self, transcriber, client=None, converter=None, config=None):
        self.transcriber = transcriber
        self.client = client
        self.converter = converter
        self.config = config or {}

    def __call__(
        self,
        audio_path,
        locale,
        persona_prompt,
        artifact_directory,
        artifact_prefix,
    ):
        client = self.client or OpenAI()
        artifact_directory.mkdir(parents=True, exist_ok=True)
        normalized_name = f"{artifact_prefix}-normalized.wav"
        normalized_path = artifact_directory / normalized_name
        result = {
            "status": "error",
            "latency_ms": {},
            "normalized_audio": normalized_name,
            "transcripts": {
                "dedicated": {"status": "error"},
                "audio_native_diagnostic": {"status": "error"},
            },
            "pipelines": {
                "chained": {"status": "error"},
                "native": {"status": "error"},
            },
        }

        conversion_error = None
        conversion_started = perf_counter()
        try:
            converter = self.converter or convert_to_wav
            converter(audio_path, normalized_path)
        except Exception as error:
            conversion_error = str(error)
            result["normalized_audio"] = None
        conversion_latency = _elapsed_ms(conversion_started)
        result["latency_ms"]["conversion"] = conversion_latency

        stt_started = perf_counter()
        try:
            transcript = self.transcriber(audio_path, locale)
            stt_latency = _elapsed_ms(stt_started)
            result["transcripts"]["dedicated"] = {
                "status": "ok",
                "text": transcript,
                "model": MODEL,
                "latency_ms": stt_latency,
            }
        except Exception as error:
            transcript = None
            stt_latency = _elapsed_ms(stt_started)
            result["transcripts"]["dedicated"] = {
                "status": "error",
                "message": str(error),
                "model": MODEL,
                "latency_ms": stt_latency,
            }

        if normalized_path.exists():
            audio_data = base64.b64encode(normalized_path.read_bytes()).decode("ascii")
            diagnostic_started = perf_counter()
            try:
                language = get_language(locale)
                diagnostic = client.chat.completions.create(
                    model=self.config["audio_model"],
                    modalities=["text"],
                    messages=[
                        {
                            "role": "user",
                            "content": [
                                {"type": "text", "text": language["literal_prompt"]},
                                {
                                    "type": "input_audio",
                                    "input_audio": {"data": audio_data, "format": "wav"},
                                },
                            ],
                        }
                    ],
                    store=False,
                )
                result["transcripts"]["audio_native_diagnostic"] = {
                    "status": "ok",
                    "text": diagnostic.choices[0].message.content,
                    "model": self.config["audio_model"],
                    "latency_ms": _elapsed_ms(diagnostic_started),
                    "usage": _usage(diagnostic),
                }
            except Exception as error:
                result["transcripts"]["audio_native_diagnostic"] = {
                    "status": "error",
                    "message": str(error),
                    "model": self.config["audio_model"],
                    "latency_ms": _elapsed_ms(diagnostic_started),
                }

            native_started = perf_counter()
            try:
                native = client.chat.completions.create(
                    model=self.config["audio_model"],
                    modalities=["text", "audio"],
                    audio={"voice": self.config["audio_voice"], "format": "wav"},
                    messages=[
                        {
                            "role": "system",
                            "content": (
                                f"{persona_prompt} Stay in character and respond naturally "
                                f"to the learner in locale {locale}. Do not act as a tutor."
                            ),
                        },
                        {
                            "role": "user",
                            "content": [
                                {
                                    "type": "text",
                                    "text": "Listen to this learner and answer as the persona.",
                                },
                                {
                                    "type": "input_audio",
                                    "input_audio": {"data": audio_data, "format": "wav"},
                                },
                            ],
                        },
                    ],
                    store=False,
                )
                native_audio = native.choices[0].message.audio
                native_name = f"{artifact_prefix}-native.wav"
                (artifact_directory / native_name).write_bytes(
                    base64.b64decode(native_audio.data)
                )
                native_model_latency = _elapsed_ms(native_started)
                result["pipelines"]["native"] = {
                    "status": "ok",
                    "persona_text": native_audio.transcript,
                    "persona_audio": native_name,
                    "latency_ms": {
                        "conversion": conversion_latency,
                        "model": native_model_latency,
                        "total": conversion_latency + native_model_latency,
                    },
                    "model": self.config["audio_model"],
                    "usage": _usage(native),
                }
            except Exception as error:
                native_model_latency = _elapsed_ms(native_started)
                result["pipelines"]["native"] = {
                    "status": "error",
                    "message": str(error),
                    "latency_ms": {
                        "conversion": conversion_latency,
                        "model": native_model_latency,
                        "total": conversion_latency + native_model_latency,
                    },
                    "model": self.config["audio_model"],
                }
        else:
            for key in ("audio_native_diagnostic",):
                result["transcripts"][key]["message"] = conversion_error
            result["pipelines"]["native"]["message"] = conversion_error

        if transcript is not None:
            chain_started = perf_counter()
            text_started = perf_counter()
            try:
                persona = client.chat.completions.create(
                    model=self.config["text_model"],
                    messages=[
                        {
                            "role": "system",
                            "content": (
                                f"{persona_prompt} Stay in character and respond naturally "
                                f"to the learner in locale {locale}. Do not act as a tutor."
                            ),
                        },
                        {"role": "user", "content": transcript},
                    ],
                    store=False,
                )
                persona_text = persona.choices[0].message.content
                text_latency = _elapsed_ms(text_started)

                tts_started = perf_counter()
                spoken = client.chat.completions.create(
                    model=self.config["audio_model"],
                    modalities=["text", "audio"],
                    audio={"voice": self.config["audio_voice"], "format": "wav"},
                    messages=[
                        {
                            "role": "user",
                            "content": (
                                "Speak the following persona reply exactly as written. "
                                "Do not paraphrase, correct, add, or remove words:\n"
                                f"{persona_text}"
                            ),
                        }
                    ],
                    store=False,
                )
                spoken_audio = spoken.choices[0].message.audio
                chained_name = f"{artifact_prefix}-chained.wav"
                (artifact_directory / chained_name).write_bytes(
                    base64.b64decode(spoken_audio.data)
                )
                result["pipelines"]["chained"] = {
                    "status": "ok",
                    "persona_text": persona_text,
                    "persona_audio": chained_name,
                    "persona_audio_transcript": spoken_audio.transcript,
                    "latency_ms": {
                        "stt": stt_latency,
                        "text": text_latency,
                        "tts": _elapsed_ms(tts_started),
                        "total": _elapsed_ms(chain_started) + stt_latency,
                    },
                    "models": {
                        "text": self.config["text_model"],
                        "audio": self.config["audio_model"],
                    },
                    "usage": {
                        "text": _usage(persona),
                        "audio": _usage(spoken),
                    },
                }
            except Exception as error:
                result["pipelines"]["chained"] = {
                    "status": "error",
                    "message": str(error),
                    "latency_ms": {
                        "stt": stt_latency,
                        "total": _elapsed_ms(chain_started) + stt_latency,
                    },
                }

        pipeline_statuses = {
            pipeline["status"] for pipeline in result["pipelines"].values()
        }
        if pipeline_statuses == {"ok"}:
            result["status"] = "ok"
        elif "ok" in pipeline_statuses:
            result["status"] = "partial"
        return result


def _elapsed_ms(started):
    return max(0, round((perf_counter() - started) * 1000))


def _usage(response):
    usage = getattr(response, "usage", None)
    if usage is None:
        return None
    if hasattr(usage, "model_dump"):
        return usage.model_dump()
    return None


def convert_to_wav(source_path, wav_path, runner=None):
    run = runner or subprocess.run
    run(
        [
            "ffmpeg",
            "-nostdin",
            "-y",
            "-i",
            str(source_path),
            "-ac",
            "1",
            "-ar",
            "16000",
            "-c:a",
            "pcm_s16le",
            str(wav_path),
        ],
        check=True,
        capture_output=True,
        timeout=30,
    )
    if not wav_path.is_file() or wav_path.stat().st_size == 0:
        raise RuntimeError("FFmpeg did not create a usable WAV file.")
