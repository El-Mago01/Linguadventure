# Multilingual Audio Architecture Lab

A local LinguAdventure experiment for comparing two ways to handle one learner utterance:

1. **Chained:** dedicated `gpt-transcribe` STT → text persona model → audio-model TTS.
2. **Audio-native:** the audio model receives the recording and responds with text plus speech directly.

The same upload also produces browser `SpeechRecognition`, dedicated STT, and audio-model diagnostic transcripts. The original recording remains the evidence: no probabilistic transcript is guaranteed to be perfectly literal.

## Controlled experiment

The catalog covers Polish, Portuguese (Portugal and Brazil), Italian, English, Dutch, Spanish, and German. Every locale includes the same five stress cases: grammar errors, fillers/repetition, self-correction, an incomplete phrase, and names/numbers/code-switching.

For each turn:

1. Select the locale and stress case.
2. Record the displayed phrase and correct the manual reference if you said something different.
3. Submit once. The server retains the source recording, normalized WAV, all transcripts, both reply texts, both reply audio files, timings, model names, and usage data.
4. Listen to blinded Reply A and Reply B. Rate relevance, persona consistency, and voice naturalness from 1–5, mark any grammar normalization, then reveal the architectures.
5. Inspect per-turn WER and the language summary, or export the session as JSON/CSV.

Ratings are persisted in the turn JSON through an idempotent endpoint, so saving again replaces the earlier evaluation. **Delete this session** explicitly removes the session directory.

## Run locally

FFmpeg must be available on `PATH`; it normalizes browser recordings to mono 16 kHz PCM WAV for the audio model.

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env
# Put your OPENAI_API_KEY in .env and choose models your account can access.
.venv/bin/python app.py
```

Open <http://127.0.0.1:5050>. Chromium-based desktop or Android browsers usually provide the most useful browser-recognition baseline; unsupported browsers can still record for the backend paths.

Configuration defaults:

- `TEXT_MODEL=gpt-4.1-mini`
- `AUDIO_MODEL=gpt-audio-mini`
- `AUDIO_VOICE=alloy`

Recordings and metadata live under `recordings/<session-uuid>/`. Both `.env` and `recordings/` are ignored by git.

## Run tests

```bash
.venv/bin/pytest -q
node tests/app.test.mjs
node tests/metrics.test.mjs
```

The tests use fake clients and never make an OpenAI request. They cover all supported locales, prompt routing, the chained/native orchestration, safe FFmpeg invocation, validation and persistence, artifact access, blinded evaluation, browser-recognition behavior, WER, random branch assignment, and language aggregation.
