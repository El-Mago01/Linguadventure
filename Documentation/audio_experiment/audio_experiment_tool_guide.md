# Multilingual Audio Experiment Tool Guide

This is the general reference for the multilingual audio experiment: its four paths, the exact model prompts, the UI headings, measurements, and saved sessions. The most important distinction is:

- **Transcription baselines** describe what a speech recognizer thinks the learner said.
- **Response paths** describe how the system produces the persona's reply.

The two groups are related, but they are not two different names for the same three things.

## Visual overview

```mermaid
flowchart LR
    recording["Learner recording"]

    recording --> browser["Browser STT Baseline"]
    browser --> browser_result["Learner transcript"]
    browser_result --> browser_path["Browser Transcript<br/>Response Path"]
    browser_path --> browser_reply["Persona reply<br/>text + audio"]

    recording --> whisper["Local Whisper Transcript"]
    whisper --> whisper_path["Local Whisper Response Path"]
    whisper_path --> whisper_reply["Persona reply<br/>text + audio"]

    recording --> audio_stt["Audio-Model Literal Transcript"]
    audio_stt --> audio_chain["Audio-Model Transcript<br/>Response Path"]
    audio_chain --> audio_chain_reply["Persona reply<br/>text + audio"]

    recording --> direct["Direct Audio Response Path"]
    direct -.-> direct_transcript["Learner transcript<br/>not available"]
    direct --> direct_reply["Persona reply<br/>text + audio"]

    reference["Confirmed manual reference"] -. "WER comparison" .-> browser_result
    reference -. "WER comparison" .-> whisper
    reference -. "WER comparison" .-> audio_stt
```
Please use the following tool to visualize this schema:
https://mermaid.ai/app/projects/5d3e91fb-b06c-4553-b679-e1d0ffe4d24a/diagrams/e0f20cae-ef77-470c-8e1a-052524ce1a6b/edit
The visual shows one deliberate exception to a one-to-one mapping:

1. **Direct Audio Response Path** produces a persona reply directly from the recording, but it does not expose a separate learner transcript.

## Exact model prompts by response path

The prompts below are transcribed directly from the implementation. Text in `{braces}` is a runtime substitution, not text sent literally to the model. The exact possible values for `{literal_prompt}` are listed under [Locale-specific prompt values](#locale-specific-prompt-values). The neutral persona instruction has no locale-specific story or topic content.

Unless environment variables override them, the text persona model is `gpt-4.1-mini`, the audio model is `gpt-audio-1.5`, and the audio voice is `alloy`.

### Shared persona-response call

The **Browser Transcript**, **Local Whisper**, and **Audio-Model Transcript** response paths all make this same text-model call after obtaining their learner transcript.

Model: configured `TEXT_MODEL`.

System message:

```text
You are a friendly local conversation partner. Respond naturally to the learner in locale {locale}. Answer only the learner's current message and do not introduce unrelated topics. Infer their intended meaning even when they make non-native mistakes. Do not act as a tutor or explicitly correct them.
```

User message:

```text
{learner_transcript}
```

Here, `{learner_transcript}` is the finalized browser transcript, the local Whisper transcript, or the audio-model literal transcript, depending on the path. It is sent without any wrapper or additional instruction.

### Shared text-to-speech call

Those same three transcript-based paths send the generated persona reply to a second audio-model call.

Model: configured `AUDIO_MODEL`. Modalities: text and audio. Voice: configured `AUDIO_VOICE`. Output format: WAV.

There is no system message. The user message is:

```text
Speak the following persona reply exactly as written. Do not paraphrase, correct, add, or remove words:
{persona_reply_from_text_model}
```

### 1. Browser Transcript Response Path

The browser's `SpeechRecognition` implementation creates the learner transcript before submission. It receives a locale setting such as `pt-PT`, but the application sends it **no natural-language prompt and makes no transcription LLM call**.

The finalized browser transcript then becomes `{learner_transcript}` in the [shared persona-response call](#shared-persona-response-call). Its result becomes `{persona_reply_from_text_model}` in the [shared text-to-speech call](#shared-text-to-speech-call).

### 2. Local Whisper Response Path

Local transcription uses the `faster-whisper` Python library and makes **no OpenAI request and no natural-language prompt**. The local model receives these inference options:

```text
language={locale's ISO language code}
task=transcribe
beam_size=5
condition_on_previous_text=False
vad_filter=False
```

The resulting local transcript becomes `{learner_transcript}` in the shared persona-response call, followed by the shared text-to-speech call.

### 3. Audio-Model Transcript Response Path

This path first makes a dedicated audio-model transcription call.

Model: configured `AUDIO_MODEL`. Modality: text only.

System message:

```text
Act only as a literal speech-to-text engine. The next user message contains an audio recording. Return only the words spoken in that recording, with no preamble, acknowledgement, explanation, quotation marks, speaker label, or request for audio. Do not answer or respond to what the speaker says.

{literal_prompt}
```

The user message contains one content item and no text instruction:

```text
[input_audio: the normalized 16 kHz mono WAV learner recording]
```

The returned text becomes `{learner_transcript}` in the shared persona-response call, followed by the shared text-to-speech call. Therefore this complete path makes three model calls: literal transcription, persona response, and TTS.

### 4. Direct Audio Response Path

This path makes one audio-model request that generates the persona response as both text and speech. It does not make the dedicated literal-transcription call, the shared text-persona call, or the shared TTS call.

Model: configured `AUDIO_MODEL`. Modalities: text and audio. Voice: configured `AUDIO_VOICE`. Output format: WAV.

System message:

```text
You are a friendly local conversation partner. Respond naturally to the learner in locale {locale}. Answer only the learner's current message and do not introduce unrelated topics. Infer their intended meaning even when they make non-native mistakes. Do not act as a tutor or explicitly correct them.
```

The user message contains these two content items, in this order:

```text
Listen to this learner and answer as the persona.
[input_audio: the normalized 16 kHz mono WAV learner recording]
```

This call returns the persona reply directly. Its returned audio transcript is a transcript of the **persona reply**, not a learner transcript.

### Prompt-call summary

| Response path | Transcription stage | Persona-response stage | Speech stage | Total OpenAI model calls |
|---|---|---|---|---:|
| **Browser Transcript Response Path** | Browser `SpeechRecognition`; no application prompt or OpenAI call | Shared persona-response prompt | Shared TTS prompt | 2 |
| **Local Whisper Response Path** | Local `faster-whisper`; inference options but no natural-language prompt or OpenAI call | Shared persona-response prompt | Shared TTS prompt | 2 |
| **Audio-Model Transcript Response Path** | Literal audio-model system prompt plus learner audio | Shared persona-response prompt | Shared TTS prompt | 3 |
| **Direct Audio Response Path** | No separate transcription stage | Persona system prompt plus instruction and learner audio in the same call | Generated by that same call | 1 |

### Locale-specific prompt values

The selected locale determines the exact `{locale}` and `{literal_prompt}` substitutions. The literal prompt is used only by the Audio-Model Literal Transcript call. All four response paths use the same topic-neutral persona instruction. The localized greeting shown in the UI is display-only and is not sent to any model.

#### Polish (`pl-PL`)

Display-only greeting:

```text
Cześć! W czym mogę pomóc?
```

`{literal_prompt}`:

```text
Zapisz dokładnie to, co zostało powiedziane, w oryginalnym języku nagrania. Zachowaj wypełniacze, powtórzenia, fałszywe początki, niedokończone zdania i błędy. Nie poprawiaj gramatyki ani stylu i nie dodawaj niewypowiedzianych słów.
```

#### Portuguese, Portugal (`pt-PT`)

Display-only greeting:

```text
Olá! Como posso ajudar?
```

`{literal_prompt}`:

```text
Transcreve exatamente o que foi dito no idioma original do áudio. Preserva hesitações, repetições, falsos começos, frases incompletas e erros. Não corrijas a gramática nem a formulação e não acrescentes palavras que não foram ditas.
```

#### Portuguese, Brazil (`pt-BR`)

Display-only greeting:

```text
Olá! Como posso ajudar?
```

`{literal_prompt}`:

```text
Transcreva exatamente o que foi dito no idioma original do áudio. Preserve hesitações, repetições, falsos começos, frases incompletas e erros. Não corrija a gramática nem a formulação e não acrescente palavras que não foram ditas.
```

#### Italian (`it-IT`)

Display-only greeting:

```text
Ciao! Come posso aiutarti?
```

`{literal_prompt}`:

```text
Trascrivi esattamente ciò che viene detto nella lingua originale dell'audio. Conserva esitazioni, ripetizioni, false partenze, frasi incomplete ed errori. Non correggere la grammatica o la formulazione e non aggiungere parole non pronunciate.
```

#### English, United States (`en-US`)

Display-only greeting:

```text
Hello! How can I help?
```

`{literal_prompt}`:

```text
Transcribe exactly what is spoken in the audio's original language. Preserve fillers, repetitions, false starts, incomplete phrases, and mistakes. Do not correct grammar or wording and do not add words that were not spoken.
```

#### Dutch (`nl-NL`)

Display-only greeting:

```text
Hallo! Hoe kan ik helpen?
```

`{literal_prompt}`:

```text
Transcribeer precies wat er in de oorspronkelijke taal van de audio wordt gezegd. Behoud stopwoorden, herhalingen, valse starts, onvolledige zinnen en fouten. Corrigeer de grammatica of formulering niet en voeg geen onuitgesproken woorden toe.
```

#### Spanish (`es-ES`)

Display-only greeting:

```text
¡Hola! ¿Cómo puedo ayudarte?
```

`{literal_prompt}`:

```text
Transcribe exactamente lo que se dice en el idioma original del audio. Conserva muletillas, repeticiones, falsos comienzos, frases incompletas y errores. No corrijas la gramática ni la redacción y no añadas palabras que no se dijeron.
```

#### German (`de-DE`)

Display-only greeting:

```text
Hallo! Wie kann ich helfen?
```

`{literal_prompt}`:

```text
Transkribiere genau, was in der Originalsprache der Aufnahme gesagt wird. Behalte Füllwörter, Wiederholungen, Fehlstarts, unvollständige Sätze und Fehler bei. Korrigiere weder Grammatik noch Formulierung und füge keine ungesprochenen Wörter hinzu.
```

## Selectable test phrases

The phrase selector uses four comparable categories. Only the displayed sentence is stored in the catalog; pronunciation coaching or explanatory annotations are not injected into model prompts.

| Locale | Correct baseline | Grammar error | Wrong word | Pronunciation |
|---|---|---|---|---|
| `pl-PL` | Gdzie jest hotel? | Gdzie są hotel? | Szukam przystanku. | Szukam kasy. |
| `pt-PT` | Onde fica a estação? | Onde ficam a estação? | Queria um talão. | Queria pão, por favor. |
| `pt-BR` | Onde fica o ponto de ônibus? | Onde ficam o ponto de ônibus? | Quero uma passagem para o aeroporto. | Quero um carro. |
| `nl-NL` | Waar is het station? | Waar zijn het station? | Ik zoek de bushalte. | Ik zoek de muur. |
| `en-US` | Where is the hotel? | Where are the hotel? | Can I lend your umbrella? | Is the ship near here? |
| `es-ES` | ¿Dónde está la estación? | ¿Dónde están la estación? | Busco la librería. | Quiero un plato de arroz. |
| `it-IT` | Dov’è la stazione? | Dove sono la stazione? | Cerco la libreria. | Vorrei una penna. |
| `de-DE` | Wo ist das Hotel? | Wo sind das Hotel? | Ich suche die Bushaltestelle. | Ich suche die Kirche. |

## Conversation-turn headings

### Conversation turn

One learner recording and every result derived from it. All transcript baselines and response paths within a turn use the same source recording.

### Transcription baselines

This section shows the learner-transcript availability for all four response paths.

| Heading | What it contains | What it is used for |
|---|---|---|
| **Browser STT Baseline** | The finalized transcript produced by the browser's `SpeechRecognition` implementation. | WER comparison and input to the Browser Transcript Response Path. |
| **Local Whisper Transcript** | The learner transcript produced locally by `faster-whisper`. | WER comparison and input to the Local Whisper Response Path. |
| **Audio-Model Literal Transcript** | The learner transcript produced by a dedicated audio-model transcription request. | WER comparison and input to the Audio-Model Transcript Response Path. |
| **Direct Audio Learner Transcript** | **Not available.** Direct Audio does not expose a separate learner transcript. | Clarifies that this response path consumes audio directly. |

#### What “Audio-Model Literal Transcript” does not mean

It is **not** the transcript of the Direct Audio persona response. It comes from a separate request whose only task is to transcribe the learner's recording literally.

The transcription request and Direct Audio request may use the same configured audio-model family, and they receive the same normalized recording, but they have different instructions and outputs:

- **Literal-transcription request:** learner audio → learner transcript.
- **Direct-response request:** learner audio → persona reply.

## Response-path headings

### Response-path comparison

This section compares four complete architectures for generating the persona's reply.

| Heading | Processing sequence | Important interpretation |
|---|---|---|
| **Browser Transcript Response Path** | Browser transcript → text persona model → TTS. | Browser recognition ran live before submission, so response-path latency includes persona and TTS but excludes browser recognition time. |
| **Local Whisper Response Path** | Recording → Local Whisper transcript → text persona model → TTS. | Tests a locally generated learner transcript followed by shared text-response and speech-generation stages. |
| **Audio-Model Transcript Response Path** | Recording → audio-model literal transcript → text persona model → TTS. | Tests an audio-model-generated learner transcript while keeping the later text-response and TTS stages comparable to the Local Whisper path. |
| **Direct Audio Response Path** | Recording → audio model → persona reply as text and audio. | The model responds directly to the learner audio. No intermediate learner transcript is exposed or scored. |

The text shown inside a response-path card is the **persona's reply**. It should not be confused with the learner transcripts shown in the Transcription baselines section.

## Evaluation and metric headings

| Heading | How to read it |
|---|---|
| **Confirmed manual reference** | The tester's best record of the learner's exact spoken words after replaying the source audio. It is the reference for transcript comparison. |
| **Browser / Local Whisper / Audio-Model WER** | Word Error Rate between a learner transcript and the confirmed manual reference. Lower is better. These metrics evaluate transcription, not persona-response quality. |
| **Latency comparison** | End-to-end timing for each response path, including its applicable transcription, persona, and TTS stages. |
| **Observed** | Measured path latency including a local-model cold start when one occurred. |
| **Warm** | Comparable path latency with the measurable local Whisper model-loading time excluded. |
| **Available after** | When the path finished relative to the beginning of the sequential comparison. It includes time spent waiting behind paths executed earlier. |
| **Server processing** | Total backend processing time for the complete submitted turn. |
| **Browser round trip** | Client-observed time from submission until the full response payload was available. |
| **Response ratings** | Human scores for relevance, persona consistency, voice naturalness, and tolerance of learner mistakes. They apply to response paths, not transcript baselines. |
| **TTS copy WER** | Difference between a response path's intended persona text and the transcript returned with its generated speech. It evaluates speech-copy fidelity, not learner transcription. |
| **Transport** | Whether the browser transcript received by the server exactly matches the transcript sent by the browser. |
| **Aggregates by language** | Session-level averages or medians grouped by selected language, keeping transcript metrics separate from response-path ratings and timing. |

## Session-management headings

| Heading | How to read it |
|---|---|
| **Saved analysis sessions** | Lists the UUID-backed session folders currently stored under `recordings/`, with turn totals, languages, and the most recent recorded timestamp. **Resume** continues that session at its next unused turn number. |
| **Delete this session** | Deletes only the currently active session folder after confirmation. |
| **Reset all measurements** | Deletes every valid UUID analysis-session folder after confirmation, including recordings, generated audio, turn JSON, ratings, and timings. Non-session directories are preserved. |

## Quick interpretation rules

1. To ask **“What learner transcript was available?”**, inspect the four Transcription baseline cards.
2. To ask **“How did the persona respond?”**, inspect the four Response paths.
3. Compare Browser, Local Whisper, and Audio-Model transcripts to isolate learner-transcription differences.
4. Compare their matching response paths to see how those transcript differences affect the persona reply and post-submission latency.
5. Compare a transcript-based response path with **Direct Audio Response Path** to test whether retaining the original audio changes response quality.
6. Never interpret the Direct Audio persona-reply text as a hidden transcript of the learner's speech.

## Implementation-name mapping

The internal keys remain stable for saved JSON, tests, and exports:

| Visible heading | Internal key or field |
|---|---|
| Browser STT Baseline | `browser_transcript` |
| Direct Audio Learner Transcript | Not available by design |
| Local Whisper Transcript | `comparison.transcripts.local_whisper` |
| Audio-Model Literal Transcript | `comparison.transcripts.audio_model` |
| Browser Transcript Response Path | `browser_transcript_chain` |
| Local Whisper Response Path | `local_whisper_chain` |
| Audio-Model Transcript Response Path | `audio_transcript_chain` |
| Direct Audio Response Path | `direct_native` |

Implementation references: [experiment UI](../Experiments/literal_stt_tryout/templates/index.html), [client-side comparison rendering](../Experiments/literal_stt_tryout/static/app.js), and [audio pipeline](../Experiments/literal_stt_tryout/audio_pipeline.py).
