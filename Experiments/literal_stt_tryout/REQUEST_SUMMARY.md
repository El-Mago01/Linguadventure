# Request Summary: Multilingual Audio Architecture Experiment

## Goal

Extend the literal-STT experiment into a controlled comparison of a chained speech architecture and an audio-native architecture, without duplicating the production conversation graph. One recorded learner turn must feed both paths while preserving mistakes, fillers, repetition, self-corrections, incomplete phrases, names, numbers, and code-switching.

## Languages and cases

The experiment supports Polish, Portuguese (Portugal and Brazil), Italian, English, Dutch, Spanish, and German. Each locale has localized literal-transcription and persona instructions plus five equivalent stress cases.

## Compared paths

- **Chained:** dedicated STT → text persona response → spoken rendition of that exact response.
- **Audio-native:** normalized learner audio → persona text and audio response in one model call.

Browser recognition and an audio-model diagnostic transcript remain additional STT baselines. All outputs, timings, models, token usage, original audio, normalized audio, and generated audio are retained per turn.

## Evaluation

The tester confirms the manual reference before model results appear, receives randomized Reply A/B playback, scores relevance, persona consistency, and voice naturalness, flags grammar normalization in each transcript, and only then reveals the architectures. Results are saved idempotently and summarized by language; JSON and CSV exports are available in the browser.

This remains a local experiment. It intentionally exercises one fixed persona turn rather than copying or modifying the full LangGraph session topology.
