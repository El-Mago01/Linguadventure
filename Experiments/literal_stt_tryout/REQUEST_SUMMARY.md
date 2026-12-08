# Request Summary: Four-Track Multilingual Audio Experiment

## Goal

Compare three transcript-mediated speech architectures with a direct audio-native architecture without duplicating the production conversation graph. One learner turn feeds all four paths while testing a correct baseline, a grammar mistake, a wrong word, or a pronunciation difference.

## Paths

- **Browser Transcript Response Path:** finalized browser transcript → shared text persona → shared TTS.
- **Local Whisper Response Path:** local faster-whisper `small`/CPU/int8 → shared text persona → shared TTS.
- **Audio-Model Transcript Response Path:** `gpt-audio-1.5` literal transcript → shared text persona → shared TTS.
- **Direct Audio Response Path:** `gpt-audio-1.5` receives the original normalized audio and returns the persona response directly.

Browser recognition, local Whisper, and the audio-model literal transcript are retained as STT baselines; Direct Audio explicitly shows that no learner transcript is available. Track execution order rotates deterministically, labels remain visible, and one track failure does not suppress the others.

## Evaluation

The tester confirms the manual reference before results appear, scores each successful response for relevance, persona consistency, voice naturalness, and mistake tolerance, and flags grammar normalization in every transcript. The UI shows WER, individual request timings, cold-start-aware observed latency, comparable warm latency, sequential completion time, server processing, and the browser round trip. Browser timings are persisted per turn; all latency measures are summarized by language in JSON and CSV exports.

The experiment supports Polish, Portuguese (Portugal and Brazil), Italian, English, Dutch, Spanish, and German. It remains a local, fixed-persona experiment rather than a copy of the full LangGraph session topology.
