from openai import OpenAI

from languages import get_language

MODEL = "gpt-transcribe"
# MODEL = "gpt-audio-1.5"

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
