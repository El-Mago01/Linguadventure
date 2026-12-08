import os
from time import perf_counter

from openai import OpenAI

from languages import get_language

MODEL = "gpt-transcribe"
# MODEL = "gpt-audio-1.5"


def _elapsed_ms(started):
    return max(0, round((perf_counter() - started) * 1000))


def _load_whisper_model(**options):
    from faster_whisper import WhisperModel

    return WhisperModel(**options)


class LocalWhisperTranscriber:
    def __init__(
        self,
        model_loader=None,
        model_name=None,
        device=None,
        compute_type=None,
        cpu_threads=None,
    ):
        self.model_loader = model_loader or _load_whisper_model
        self.model_name = model_name or os.getenv("WHISPER_MODEL", "small")
        self.device = device or os.getenv("WHISPER_DEVICE", "cpu")
        self.compute_type = compute_type or os.getenv(
            "WHISPER_COMPUTE_TYPE", "int8"
        )
        self.cpu_threads = cpu_threads or int(os.getenv("WHISPER_CPU_THREADS", "8"))
        self._model = None

    def __call__(self, audio_path, language):
        language_config = get_language(language)
        if language_config is None:
            raise ValueError(f"Unsupported language: {language}")

        load_latency = 0
        cold_start = self._model is None
        if cold_start:
            load_started = perf_counter()
            self._model = self.model_loader(
                model_size_or_path=self.model_name,
                device=self.device,
                compute_type=self.compute_type,
                cpu_threads=self.cpu_threads,
            )
            load_latency = _elapsed_ms(load_started)

        inference_started = perf_counter()
        segments, info = self._model.transcribe(
            str(audio_path),
            language=language_config["iso_code"],
            task="transcribe",
            beam_size=5,
            condition_on_previous_text=False,
            vad_filter=False,
        )
        text = "".join(segment.text for segment in segments)
        inference_latency = _elapsed_ms(inference_started)
        return {
            "status": "ok",
            "text": text,
            "model": f"faster-whisper/{self.model_name}",
            "detected_language": getattr(info, "language", None),
            "language_probability": getattr(info, "language_probability", None),
            "cold_start": cold_start,
            "latency_ms": {
                "load": load_latency,
                "inference": inference_latency,
                "total": load_latency + inference_latency,
                "warm_total": inference_latency,
            },
        }


class OpenAITranscriber:
    def __init__(self, client=None):
        self.client = client

    def __call__(self, audio_path, language):
        client = self.client or OpenAI()
        language_config = get_language(language)
        if language_config is None:
            raise ValueError(f"Unsupported language: {language}")

        with audio_path.open("rb") as audio_file:
            result = client.audio.transcriptions.create(
                file=audio_file,
                model=MODEL,
                languages=[language_config["iso_code"]],
                prompt=language_config["literal_prompt"],
                response_format="json",
            )
        return result.text
