# LinguAdventure audio input decision

**4 December 2026 · Accepted for the next version**

Use **browser speech recognition** for student voice input. Put the transcript in the existing chat box so the student can send it immediately or edit it first. Flask receives the submitted text through the existing message flow, and LangGraph can continue using GPT-4.1-mini or a similar text model.

## Why we chose it

| Test result             | Browser transcription | Direct Audio |
|-------------------------|----------------------:|--------------|
| Average wait after Send |                2.97 s |       2.49 s |
| Average answer rating   |              4.68 / 5 |     4.67 / 5 |

Direct Audio was **0.48 seconds faster** on average. The answer ratings were nearly tied. The subjective rating covered relevance, how well the persona stayed in character, voice quality, and how the response handled learner mistakes. See also the "aggregates of audio_pipelines tests comparisson.ods" document

Browser transcription requires substantially less new implementation and avoids adding an audio-capable model to the application. It also lets a learner catch a misheard word before it changes the persona’s reply. Learners can correct their own mistakes at this point too, which supports guided practice. Once they edit the transcript, the app’s text-based feedback reflects the submitted wording. The review step can also interrupt the rhythm of a spoken exchange.

## When to revisit it

Revisit Direct Audio if a more spontaneous conversation becomes a priority or learners find transcript review disruptive. Compare the **time from the end of student speech to the first audible persona reply**, including any review before Send. The current timer ran from Send to receipt of the LLM answer. Compare how accurately each pipeline handles the mistakes the learner actually made, and include Polish once a native speaker has run the tests. The initial comparison covered 24 turns across six language settings.

[Audio pipeline test results](https://chatgpt.com/library?file_id=libfile_b42b76a5b04c81918b2adfa1bb072dcb&account_id=personal)
