# LinguAdventure — scene player API interface

This is the scene-player interface contract. A database `Session` row represents one successfully completed attempt. `attempt_id` is that row's persistent identifier, while `attempt_number` is the one-based ordinal shown to the learner. An unfinished attempt is temporary and therefore has `attempt_id: null`.

## GET `/play_scene/<adventure_id>/<scene_id>`

Returns the Jinja scene-player HTML. No change.

## GET `/api/play_scene/<adventure_id>/<scene_id>`

Returns the scene and persona fields already used by the current player, plus:

```json
{
  "scene": {"title": "At the Café", "goal": "Order a drink"},
  "persona": {"name": "Sofia", "image_url": null},
  "can_play": true,
  "attempt_id": 42,
  "attempt_number": 2,
  "turns": [{"role": "student", "text": "Olá", "correction": "Olá!"}],
  "scene_completed": false
}
```

Return the latest successful saved attempt when one exists. If historical data contains only unsuccessful saved attempts, return the latest finished one. Return `scene_completed: true`, its saved `turns`, saved `feedback`, `next_scene_id`, and `next_scene_unlocked` (Boolean). The frontend renders the saved conversation read-only and displays the evaluation. For a scene without a saved attempt, `attempt_id` is null, `turns` is empty, and `scene_completed` is false. GET is read-only and does not start an attempt.

## PUT `/api/play_scene/<adventure_id>/<scene_id>`

Existing text JSON `{ "message": "..." }` and voice multipart `audio` remain unchanged. The backend identifies the one temporary conversation belonging to the authenticated student, adventure, and scene, and appends the turn to it. Return:

```json
{
  "student_turn": {"role": "student", "text": "Eu quero café", "correction": "Eu queria um café, por favor."},
  "persona_turn": {"role": "persona", "text": "Claro! Até à próxima!", "audio_url": null},
  "attempt_ended": true,
  "scene_completed": true,
  "next_scene_id": 3,
  "next_scene_unlocked": true,
  "feedback": {
    "summary": "You achieved your goal.",
    "goal_achieved": true,
    "estimated_level": "A2",
    "words_used": ["café", "obrigado"],
    "phrases_well": ["Quanto custa?"],
    "phrases_to_improve": ["Eu quero → Eu queria"],
    "grammar_tips": ["Use queria for polite requests."],
    "practice_next": "Practice polite ordering."
  }
}
```

For ordinary turns, both `attempt_ended` and `scene_completed` are false and
`attempt_id` remains null. Ordinary persona responses are synchronous: any
narrated check, search, call, or investigation must include its outcome in the
same `persona_turn`. A structured deferred state or wait-only final clause is
repaired once; a repeated violation returns a target-locale fallback that does
not invent an outcome. On a goal-achieving final turn, return the persona's
validated natural closing reply before completion metadata, evaluate the scene,
persist the completed attempt and feedback, and return `attempt_ended: true`,
`scene_completed: true`, its `attempt_id`, and its one-based `attempt_number`.
If the turn limit ends the conversation without achieving the goal, return the
neutral final `persona_turn`, retry-oriented feedback, `attempt_ended: true`,
and `scene_completed: false`; do not save an attempt, claim success, or unlock
the next scene. **A goal achieved is not a language pass/fail test.** Further
PUTs to a scene with a successful saved attempt are rejected until the retake
endpoint is called.

## POST `/api/play_scene/<adventure_id>/<scene_id>/attempts`

Starts a **new** attempt and returns:

```json
{
  "attempt_id": null,
  "attempt_number": 3,
  "persona_turn": null
}
```

The endpoint authorizes and prepares a fresh temporary conversation; it does not create a database row and does not generate an automatic persona greeting. The frontend clears the currently displayed transcript and evaluation **only after this request succeeds**. Existing completed attempts and learner progress are retained. Repeated requests create no duplicate rows. The frontend does not yet implement browsing previous attempts.

## Important lifecycle choices

- The initial temporary conversation starts on the first PUT; a retake is authorized explicitly with POST `/attempts`.
- GET is read-only and does not create attempts.
- Refreshing or leaving the page discards an unfinished conversation. It is not restored later.
- Only one temporary conversation per login/browser session is supported; simultaneous scene tabs are not guaranteed.
- User-facing attempt numbers start at 1. Existing zero-based `sequence_nr` database values are not migrated.
- Existing historical records are not rewritten.
- The existing POST `/complete` is no longer used by the updated frontend; remove it only after the backend migration.
- Next-scene unlock is a backend authorization decision, not just a frontend button.
- No new previous-attempt browsing route is defined yet.
- CSRF protection is deferred for the learning POC, but must be enabled before production deployment.

Overview of the variable settings to open up and configure the various screens:
Overview of the required variables
JSON field              Conversation ongoing  Attempt ended unsuccessfully  Scene completed  Adventure completed
attempt_ended           false                 true                          true             true
scene_completed         false                 false                         true             true
adventure_completed     false                 false                         false            true
next_scene_unlocked     false                 false                         true             false
feedback                null                  Retry-oriented dict           Evaluation dict  Evaluation dict

So, 4 scenarios:
1. Conversation ongoing
{
    "attempt_ended": false,
    "scene_completed": false,
    "adventure_completed": false,
    "next_scene_id": null,
    "next_scene_unlocked": false,
    "feedback": null
}
2. Attempt ended without achieving the goal
{
    "attempt_ended": true,
    "scene_completed": false,
    "adventure_completed": false,
    "next_scene_id": 3,
    "next_scene_unlocked": false,
    "feedback": {
        "summary": "You practised the scene but did not reach the goal yet.",
        "goal_achieved": false,
        "practice_next": "Retake the scene and identify the driver."
    }
}
3. Intermediate scene completed
{
    "attempt_ended": true,
    "scene_completed": true,
    "adventure_completed": false,
    "next_scene_id": 3,
    "next_scene_unlocked": true,
    "feedback": {
        "summary": "You successfully achieved your goal.",
        "goal_achieved": true,
        "estimated_level": "A2"
    }
}
4. Final scene completed
{
    "attempt_ended": true,
    "scene_completed": true,
    "adventure_completed": true,
    "next_scene_id": null,
    "next_scene_unlocked": false,
    "feedback": {
        "summary": "You successfully achieved your goal.",
        "goal_achieved": true,
        "estimated_level": "A2"
    }
}
Opening the adventure_evaluation:
GET /api/adventure_evaluation/<adventure_id>

{
  "adventure": {
    "id": 7,
    "title": "A Weekend in Rome",
    "description": "Practice Italian in everyday situations.",
    "image_url": null,
    "completed": true,
    "completed_at": "2026-11-22T09:15:00Z",
    "total_scenes": 3,
    "completed_scenes": 3
  },
  "evaluation": {
    "summary": "You successfully handled several everyday situations in Italian.",
    "estimated_level": "A2",
    "goal_achieved": true,
    "strengths": [
      "You communicated your intentions clearly.",
      "You used relevant travel vocabulary."
    ],
    "areas_to_improve": [
      "Verb conjugation",
      "Articles and prepositions"
    ],
    "practice_next": "Practice asking questions in the past tense.",
    "generated_at": "2026-11-22T09:15:00Z"
  },
  "scenes": [
    {
      "scene_id": 1,
      "title": "At the Café",
      "goal": "Order a drink and a snack.",
      "image_url": null,
      "completed": true,
      "attempt_id": 12,
      "attempt_number": 1,
      "feedback": {
        "summary": "You ordered successfully.",
        "goal_achieved": true,
        "estimated_level": "A2",
        "words_used": "caffè; acqua; grazie",
        "phrases_well": "Vorrei un caffè, per favore",
        "phrases_to_improve": "Io volere → Io vorrei",
        "grammar_tips": "Use vorrei for polite requests.",
        "practice_next": "Practice polite ordering."
      }
    },
    {
      "scene_id": 2,
      "title": "Buying a Ticket",
      "goal": "Buy a ticket for the Colosseum.",
      "image_url": null,
      "completed": true,
      "attempt_id": 18,
      "attempt_number": 2,
      "feedback": {
        "summary": "You successfully bought a ticket.",
        "goal_achieved": true,
        "estimated_level": "B1",
        "words_used": "biglietto; ingresso",
        "phrases_well": "Quanto costa un biglietto?",
        "phrases_to_improve": "",
        "grammar_tips": "Continue practicing articles.",
        "practice_next": "Ask about opening hours."
      }
    },
    {
      "scene_id": 3,
      "title": "A Lost Backpack",
      "goal": "Describe your lost backpack.",
      "image_url": null,
      "completed": true,
      "attempt_id": 23,
      "attempt_number": 1,
      "feedback": {
        "summary": "You described your backpack clearly.",
        "goal_achieved": true,
        "estimated_level": "A2",
        "words_used": "zaino; nero; qui",
        "phrases_well": "Il mio zaino è nero",
        "phrases_to_improve": "Tu vi → Hai visto",
        "grammar_tips": "Practice the passato prossimo.",
        "practice_next": "Practice describing lost objects."
      }
    }
  ]
}
