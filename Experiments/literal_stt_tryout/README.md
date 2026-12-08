# Multilingual Audio Architecture Lab

A local LinguAdventure experiment that sends one learner recording through four labeled response paths:

1. **Browser Transcript Response Path:** finalized browser transcript → text persona model → audio-model TTS.
2. **Local Whisper Response Path:** normalized audio → local `faster-whisper` → text persona model → audio-model TTS.
3. **Audio-Model Transcript Response Path:** normalized audio → `gpt-audio-1.5` literal transcript → the same text persona model and prompt → the same TTS step.
4. **Direct Audio Response Path:** normalized audio → `gpt-audio-1.5` persona response as text and speech in one call.

See the [Multilingual Audio Experiment Tool Guide](../../Documentation/audio_experiment_tool_guide.md) for the architecture, exact prompts sent on every path, UI terminology, metrics, and session-storage behavior.

The first three paths deliberately share the persona and TTS stages. This isolates the effect of their learner transcript. The direct path shows whether preserving the original audio helps the persona react naturally when a non-native speaker makes mistakes.

## Controlled experiment

The catalog covers Polish, Portuguese (Portugal and Brazil), Italian, English, Dutch, Spanish, and German. Every locale has equivalent cases for a correct baseline, a grammar mistake, a wrong word, and a pronunciation difference.

For each turn:

1. Select the locale and stress case, record the phrase, and confirm the exact words actually spoken.
2. Submit once. The server normalizes the recording once and runs the four tracks in a rotated order.
3. Compare the browser, local Whisper, and audio-model transcripts. WER is measured against the confirmed manual reference; the original recording remains the final evidence.
4. Listen to the four labeled replies and rate relevance, persona consistency, voice naturalness, and mistake tolerance from 1–5.
5. Compare observed and warm latency. Observed latency includes a local model cold start when applicable; warm latency excludes model loading.

Each track fails independently, so an unavailable local model does not hide successful audio-model results. Turn JSON stores transcripts, response text, artifact names, timings, model names, token usage, ratings, and normalization flags. JSON and CSV exports summarize WER, ratings, and median warm latency by language.

## Latency measurements

Each result includes a latency table for the four paths. **Observed** is preprocessing plus the path's model stages, including local Whisper loading when it occurs. **Warm** removes that measurable local cold start. **Available after** is the path's completion time relative to the beginning of the sequential comparison, so it includes waiting behind paths that ran earlier. The execution order is shown because it rotates between turns. Browser recognition runs live before submission, so the Browser Transcript Response Path reports only its post-submission persona and TTS latency.

The table also separates local/audio transcription, persona, TTS, and direct-audio model calls. Overall server processing is saved with the turn. The browser measures request-to-headers plus payload download/decoding, displays their combined round trip immediately, and persists it through the idempotent timing endpoint. JSON/CSV exports include median observed, warm, completion, server, and browser latency.

## Run locally

Requirements:

- Python 3.12
- FFmpeg on `PATH`
- an OpenAI API key with access to the configured text and audio models

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env
# Put your OPENAI_API_KEY in .env.
.venv/bin/python app.py
```

Open <http://127.0.0.1:5050>. The first local Whisper turn downloads and loads the configured model, so it is slower and requires network access plus model-cache disk space. Later turns reuse the in-process model. The default CPU configuration is:

```dotenv
WHISPER_MODEL=small
WHISPER_DEVICE=cpu
WHISPER_COMPUTE_TYPE=int8
WHISPER_CPU_THREADS=8
```

The remaining defaults are `TEXT_MODEL=gpt-4.1-mini`, `AUDIO_MODEL=gpt-audio-1.5`, and `AUDIO_VOICE=alloy`. Local Whisper itself has no per-request API fee; both audio-model paths and the chained text/TTS calls use paid OpenAI API requests. Choose models available to your account.

Recordings and metadata live under `recordings/<session-uuid>/`. Both `.env` and `recordings/` are ignored by git. The UI lists saved sessions and can resume their turn numbering, delete one session, or **Reset all measurements** by deleting every UUID session directory. Non-session directories are preserved.

## Run tests

```bash
.venv/bin/pytest -q
node --test tests/app.test.mjs tests/metrics.test.mjs
```

Tests use fake model clients and do not make OpenAI requests or download a Whisper model.

If an existing environment reports `open() got an unexpected keyword argument 'metadata_errors'`, reinstall the requirements. The project pins PyAV 18.1.1 because faster-whisper 1.2.1 is not compatible with PyAV 19.
