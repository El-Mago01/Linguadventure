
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
        "adventures_started": 3,
        "adventures_completed": 2,
        "scenes_completed": 5,
        "average_score": null
    },
    "recent_feedback": [
        {
            "scene_title": "The Café",
            "completed_at": "2026-11-29T19:15:00Z",
            "score": null,
            "strengths": [
                "Good use of vocabulary",
                "Polite expressions"
            ],
            "improvements": [
                "Correct use of verb conjugations",
                "Use of accents"
            ]
        }
    ],
    "learned_vocabulary": {
        "implemented": false,
        "total_words": 0,
        "items": []
    },
    "learned_grammar": {
        "implemented": false,
        "total_topics": 0,
        "items": []
    }
}