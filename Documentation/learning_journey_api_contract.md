
GET /api/student_adventures
{
    "adventure_id": 1,
    "title": "The Lost Backpack",
    "description": "You discover that your backpack is missing...",
    "image_url": "/static/images/adventures/backpack.jpg",
    "language": "Portuguese",
    "status": "completed",
    "progress_percent": 100,
    "total_scenes": 2,
    "completed_scenes": 2,
    "completed_at": "2026-11-22T09:15:00Z",
    "estimated_level": "A2"
}

Which fields are really necessary?
Field	            Required?	        Purpose
adventure_id	    Yes	                Navigation
title	            Yes	                Adventure card
status	            Yes	                Identify completed adventures
description	        Optional	        Adventure card
image_url	        Optional	        Adventure poster
language	        Optional	        Language identification
progress_percent	Optional	        Progress indication
total_scenes	    Optional	        Number of scenes
completed_scenes	Optional	        Progress indication
completed_at	    Optional	        Completion date
estimated_level	    Optional	        Overall CEFR evaluation

Not needed:
- Individual session evaluations.
- Conversation messages and corrections.
- Detailed adventure evaluations.
- Vocabulary or grammar statistics.
- Overall learning scores.

The 2 buttons navigate to:
View adventure evaluation:  /adventure_evaluation/1
Review / replay scenes:     /start/adventure/1


GET /api/learning_journey

{
    "summary": {
        "adventures_started": 2,
        "adventures_completed": 1,
        "scenes_completed": 3,
        "highest_estimated_CEFR_level": "B1"
    },
    "recent_feedback": [
        {
            "adventure_id": 1,
            "adventure_title": "Lisbon Adventure",
            "scene_id": 11,
            "scene_title": "At the café",
            "attempt_id": 8,
            "attempt_number": 2,
            "summary": "Ordered a drink and asked for the price.",
            "estimated_CEFR_level": "B1",
            "completed_at": "2026-12-03T10:00:00Z",
            "score": null,
            "strengths": [
                "Quanto custa?",
                "obrigado"
            ],
            "improvements": [
                "Add por favor",
                "Practise accents"
            ]
        }
    ],
    "learned_vocabulary": {
        "implemented": true,
        "total_words": 2,
        "items": ["café", "obrigado"]
    },
    "learned_grammar": {
        "implemented": true,
        "total_topics": 1,
        "items": ["Practise accents"]
    }
}

`recent_feedback` contains at most five different scenes. For each scene it
uses the latest successful attempt. `completed_at` is an ISO-8601 timestamp for
new attempts and is `null` for historical rows that predate timestamp storage.
`score` is also `null` because the application does not currently calculate a
scene score.

Vocabulary contains words actually used in those latest successful attempts.
Grammar contains the associated grammar practice tips; neither section claims
that the learner has permanently mastered an item. A learner with no progress
receives the same structure with zero counts and empty lists (HTTP 200).
