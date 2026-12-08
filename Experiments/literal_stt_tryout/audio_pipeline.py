import base64
import hashlib
import subprocess
from time import perf_counter

from openai import OpenAI

from languages import get_language


TRACKS = (
    "browser_transcript_chain",
    "local_whisper_chain",
    "audio_transcript_chain",
    "direct_native",
)


class AudioTurnComparator:
    def __init__(
        self,
        transcriber,
        client=None,
        converter=None,
        track_orderer=None,
        config=None,
    ):
        self.transcriber = transcriber
        self.client = client
        self.converter = converter
        self.track_orderer = track_orderer or _rotated_track_order
        self.config = config or {}

    def __call__(
        self,
        audio_path,
        locale,
        browser_transcript,
        artifact_directory,
        artifact_prefix,
    ):
        started = perf_counter()
        client = self.client or OpenAI()
        artifact_directory.mkdir(parents=True, exist_ok=True)
        normalized_name = f"{artifact_prefix}-normalized.wav"
        normalized_path = artifact_directory / normalized_name
        seed = f"{artifact_directory.name}:{artifact_prefix}"
        execution_order = self.track_orderer(seed, TRACKS)
        result = {
            "schema_version": 2,
            "status": "error",
            "execution_order": execution_order,
            "normalized_audio": normalized_name,
            "latency_ms": {},
            "transcripts": {
                "local_whisper": {"status": "error"},
                "audio_model": {"status": "error"},
            },
            "pipelines": {track: {"status": "error"} for track in TRACKS},
        }

        conversion_started = perf_counter()
        try:
            (self.converter or convert_to_wav)(audio_path, normalized_path)
        except Exception as error:
            conversion_latency = _elapsed_ms(conversion_started)
            result["normalized_audio"] = None
            result["latency_ms"] = {
                "conversion": conversion_latency,
                "total": _elapsed_ms(started),
            }
            for transcript in result["transcripts"].values():
                transcript["message"] = str(error)
            for pipeline in result["pipelines"].values():
                pipeline["message"] = str(error)
            return result

        conversion_latency = _elapsed_ms(conversion_started)
        result["latency_ms"]["conversion"] = conversion_latency
        audio_data = base64.b64encode(normalized_path.read_bytes()).decode("ascii")
        runners = {
            "browser_transcript_chain": lambda: self._run_browser_transcript_chain(
                browser_transcript, locale, artifact_directory, artifact_prefix,
                client, result
            ),
            "local_whisper_chain": lambda: self._run_local_whisper_chain(
                normalized_path, locale, artifact_directory, artifact_prefix,
                conversion_latency, client, result
            ),
            "audio_transcript_chain": lambda: self._run_audio_transcript_chain(
                audio_data, locale, artifact_directory, artifact_prefix,
                conversion_latency, client, result
            ),
            "direct_native": lambda: self._run_direct_native(
                audio_data, locale, artifact_directory, artifact_prefix,
                conversion_latency, client, result
            ),
        }
        for track in execution_order:
            started_after = _elapsed_ms(started)
            track_started = perf_counter()
            try:
                runners[track]()
                result["pipelines"][track]["latency_ms"].update(
                    started_after=started_after,
                    completed_after=_elapsed_ms(started),
                )
            except Exception as error:
                result["pipelines"][track] = {
                    "status": "error",
                    "message": str(error),
                    "latency_ms": {
                        "started_after": started_after,
                        "completed_after": _elapsed_ms(started),
                        "attempted_total": _elapsed_ms(track_started),
                    },
                }
                transcript_name = {
                    "local_whisper_chain": "local_whisper",
                    "audio_transcript_chain": "audio_model",
                }.get(track)
                if transcript_name:
                    result["transcripts"][transcript_name] = {
                        "status": "error",
                        "message": str(error),
                    }

        statuses = {
            pipeline["status"] for pipeline in result["pipelines"].values()
        }
        if statuses == {"ok"}:
            result["status"] = "ok"
        elif "ok" in statuses:
            result["status"] = "partial"
        result["latency_ms"]["total"] = _elapsed_ms(started)
        return result

    def _run_browser_transcript_chain(
        self, browser_transcript, locale, artifact_directory, artifact_prefix,
        client, result
    ):
        if not browser_transcript.strip():
            raise ValueError("Browser SpeechRecognition produced no finalized transcript")
        pipeline = self._run_text_chain(
            transcript=browser_transcript,
            transcript_metadata={
                "status": "ok",
                "model": "Browser SpeechRecognition",
                "latency_ms": {"total": 0, "warm_total": 0},
            },
            locale=locale,
            artifact_directory=artifact_directory,
            artifact_name=f"{artifact_prefix}-browser-transcript-chain.wav",
            conversion_latency=0,
            client=client,
            pipeline_name="browser_transcript_chain",
        )
        pipeline["timing_note"] = (
            "Browser STT completed live before submission; path latency excludes "
            "recognition time."
        )
        result["pipelines"]["browser_transcript_chain"] = pipeline

    def _run_local_whisper_chain(
        self, normalized_path, locale, artifact_directory, artifact_prefix,
        conversion_latency, client, result
    ):
        transcription = self.transcriber(normalized_path, locale)
        if isinstance(transcription, str):
            transcription = {
                "status": "ok",
                "text": transcription,
                "model": "local-transcriber",
                "cold_start": False,
                "latency_ms": {
                    "load": 0, "inference": 0, "total": 0, "warm_total": 0
                },
            }
        result["transcripts"]["local_whisper"] = transcription
        result["pipelines"]["local_whisper_chain"] = self._run_text_chain(
            transcript=transcription["text"],
            transcript_metadata=transcription,
            locale=locale,
            artifact_directory=artifact_directory,
            artifact_name=f"{artifact_prefix}-local-whisper-chain.wav",
            conversion_latency=conversion_latency,
            client=client,
            pipeline_name="local_whisper_chain",
        )

    def _run_audio_transcript_chain(
        self, audio_data, locale, artifact_directory, artifact_prefix,
        conversion_latency, client, result
    ):
        transcription_started = perf_counter()
        language = get_language(locale)
        response = client.chat.completions.create(
            model=self.config["audio_model"],
            modalities=["text"],
            messages=[
                {
                    "role": "system",
                    "content": (
                        "Act only as a literal speech-to-text engine. The next "
                        "user message contains an audio recording. Return only "
                        "the words spoken in that recording, with no preamble, "
                        "acknowledgement, explanation, quotation marks, speaker "
                        "label, or request for audio. Do not answer or respond to "
                        "what the speaker says.\n\n"
                        f"{language['literal_prompt']}"
                    ),
                },
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "input_audio",
                            "input_audio": {"data": audio_data, "format": "wav"},
                        },
                    ],
                }
            ],
            store=False,
        )
        transcription_latency = _elapsed_ms(transcription_started)
        transcription = {
            "status": "ok",
            "text": response.choices[0].message.content,
            "model": self.config["audio_model"],
            "latency_ms": {
                "inference": transcription_latency,
                "total": transcription_latency,
                "warm_total": transcription_latency,
            },
            "usage": _usage(response),
        }
        result["transcripts"]["audio_model"] = transcription
        result["pipelines"]["audio_transcript_chain"] = self._run_text_chain(
            transcript=transcription["text"],
            transcript_metadata=transcription,
            locale=locale,
            artifact_directory=artifact_directory,
            artifact_name=f"{artifact_prefix}-audio-transcript-chain.wav",
            conversion_latency=conversion_latency,
            client=client,
            pipeline_name="audio_transcript_chain",
        )

    def _run_text_chain(
        self, transcript, transcript_metadata, locale, artifact_directory,
        artifact_name, conversion_latency, client, pipeline_name
    ):
        persona_started = perf_counter()
        persona = client.chat.completions.create(
            model=self.config["text_model"],
            messages=[
                {"role": "system", "content": _persona_system(locale)},
                {"role": "user", "content": transcript},
            ],
            store=False,
        )
        persona_text = persona.choices[0].message.content
        persona_latency = _elapsed_ms(persona_started)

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
        tts_latency = _elapsed_ms(tts_started)
        spoken_audio = spoken.choices[0].message.audio
        (artifact_directory / artifact_name).write_bytes(
            base64.b64decode(spoken_audio.data)
        )
        transcript_latency = transcript_metadata.get("latency_ms", {})
        observed_transcription = transcript_latency.get("total", 0)
        warm_transcription = transcript_latency.get(
            "warm_total", observed_transcription
        )
        return {
            "status": "ok",
            "persona_text": persona_text,
            "persona_audio": artifact_name,
            "persona_audio_transcript": spoken_audio.transcript,
            "latency_ms": {
                "preprocessing": conversion_latency,
                "transcription": observed_transcription,
                "persona": persona_latency,
                "tts": tts_latency,
                "cold_start": transcript_latency.get("load", 0),
                "observed_total": (
                    conversion_latency + observed_transcription
                    + persona_latency + tts_latency
                ),
                "warm_total": (
                    conversion_latency + warm_transcription
                    + persona_latency + tts_latency
                ),
            },
            "models": {
                "transcription": transcript_metadata.get("model"),
                "text": self.config["text_model"],
                "audio": self.config["audio_model"],
            },
            "usage": {
                "transcription": transcript_metadata.get("usage"),
                "text": _usage(persona),
                "audio": _usage(spoken),
            },
            "pipeline": pipeline_name,
        }

    def _run_direct_native(
        self, audio_data, locale, artifact_directory, artifact_prefix,
        conversion_latency, client, result
    ):
        native_started = perf_counter()
        native = client.chat.completions.create(
            model=self.config["audio_model"],
            modalities=["text", "audio"],
            audio={"voice": self.config["audio_voice"], "format": "wav"},
            messages=[
                {"role": "system", "content": _persona_system(locale)},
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
        model_latency = _elapsed_ms(native_started)
        native_audio = native.choices[0].message.audio
        artifact_name = f"{artifact_prefix}-direct-native.wav"
        (artifact_directory / artifact_name).write_bytes(
            base64.b64decode(native_audio.data)
        )
        result["pipelines"]["direct_native"] = {
            "status": "ok",
            "persona_text": native_audio.transcript,
            "persona_audio": artifact_name,
            "persona_audio_transcript": native_audio.transcript,
            "latency_ms": {
                "preprocessing": conversion_latency,
                "model": model_latency,
                "cold_start": 0,
                "observed_total": conversion_latency + model_latency,
                "warm_total": conversion_latency + model_latency,
            },
            "models": {"audio": self.config["audio_model"]},
            "usage": {"audio": _usage(native)},
            "pipeline": "direct_native",
        }


def _persona_system(locale):
    return (
        "You are a friendly local conversation partner. Respond naturally to the "
        f"learner in locale {locale}. Answer only the learner's current message and "
        "do not introduce unrelated topics. Infer their intended meaning even when "
        "they make non-native mistakes. Do not act as a tutor or explicitly correct "
        "them."
    )


def _rotated_track_order(seed, tracks):
    track_list = list(tracks)
    offset = int(hashlib.sha256(seed.encode("utf-8")).hexdigest(), 16) % len(track_list)
    return track_list[offset:] + track_list[:offset]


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
            "ffmpeg", "-nostdin", "-y", "-i", str(source_path),
            "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(wav_path),
        ],
        check=True,
        capture_output=True,
        timeout=30,
    )
    if not wav_path.is_file() or wav_path.stat().st_size == 0:
        raise RuntimeError("FFmpeg did not create a usable WAV file.")
