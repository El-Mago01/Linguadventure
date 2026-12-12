def calculate_progress_percent(status_code_str: str):
    if not status_code_str:
        return 0.0
    completed_scenes = status_code_str.count("2")
    return completed_scenes / len(status_code_str) * 100


def field_check(a_dict, key_list:list[tuple]) -> tuple[bool, str]:
    """
    Takes a list of "keys & value-types" pairs and checks if they are valid in the dict
    :param a_dict:
    :param key_list: example [('status_code', str), ("nr_of_elements", int)]
    :return: A boolean if these checks succeeded and a message why it failed in case of error.
    """
    if not isinstance(a_dict, dict) or len(a_dict) == 0:
        return False, "Received dictionary does not contain a key"

    for key, a_type in key_list:
        if not key in a_dict:
            return False, f"Could not find key {key}"
        if not isinstance(a_dict[key], a_type):
            return False, f"Wrong type for key {key} - {a_dict[key]}: Should be a '{a_type}' "
    return True, "OK"

CEFR_LEVELS = ("A1", "A2", "B1", "B2", "C1", "C2")


def normalize_CEFR_level(value: object) -> str:
    """Return a canonical learner CEFR level or blank; reject other values."""
    if value is None:
        return ""
    normalized = str(value).strip().upper()
    if normalized == "" or normalized in CEFR_LEVELS:
        return normalized
    raise ValueError("Current level must be blank or one of A1, A2, B1, B2, C1, C2")


def highest_CEFR_result(CEFR_results: list) -> str:
    """Return the highest valid CEFR level without guessing from its text."""
    level_order = {level: index for index, level in enumerate(CEFR_LEVELS)}
    valid_results = [result for result in CEFR_results if result in level_order]
    if not valid_results:
        return "Not measured"
    return max(valid_results, key=level_order.get)


def _split_feedback_items(value) -> list[str]:
    if not isinstance(value, str):
        return []
    return [item.strip() for item in value.split(";") if item.strip()]


def _unique_items(*item_groups) -> list[str]:
    result = []
    seen = set()
    for group in item_groups:
        for item in group:
            if item not in seen:
                seen.add(item)
                result.append(item)
    return result


def _session_value(session, field, default=None):
    if isinstance(session, dict):
        return session.get(field, default)
    return getattr(session, field, default)


def _timestamp_sort_value(value) -> float:
    import datetime

    if isinstance(value, str):
        try:
            value = datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return float("-inf")
    if not isinstance(value, datetime.datetime):
        return float("-inf")
    if value.tzinfo is None:
        value = value.replace(tzinfo=datetime.UTC)
    return value.timestamp()


def _serialize_timestamp(value) -> str | None:
    import datetime

    if not isinstance(value, datetime.datetime):
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=datetime.UTC)
    return value.astimezone(datetime.UTC).isoformat().replace("+00:00", "Z")


def fetch_learning_journey_data(
        adventure_data: list,
        sessions: list,
) -> tuple[dict, str]:
    """Build the learner-facing journey from progress and scene attempts."""
    adventures = [item for item in (adventure_data or []) if isinstance(item, dict)]
    adventures_started = 0
    adventures_completed = 0
    scenes_completed = 0
    adventure_lookup = {}
    scene_lookup = {}

    for adventure in adventures:
        adventure_id = adventure.get("adventure_id")
        if not isinstance(adventure_id, int):
            continue
        status = str(adventure.get("status", "")).lower()
        if status in {"ongoing", "completed"}:
            adventures_started += 1
        if adventure.get("adventure_completed") is True or status == "completed":
            adventures_completed += 1
        completed_count = adventure.get("completed_scenes", 0)
        if isinstance(completed_count, int):
            scenes_completed += completed_count

        adventure_lookup[adventure_id] = adventure
        for scene in adventure.get("scenes", []):
            if isinstance(scene, dict) and isinstance(scene.get("scene_id"), int):
                scene_lookup[(adventure_id, scene["scene_id"])] = scene

    successful_sessions = [
        session for session in (sessions or [])
        if str(_session_value(session, "scene_status", "")).lower() == "achieved"
    ]
    successful_sessions.sort(
        key=lambda session: (
            _timestamp_sort_value(_session_value(session, "completed_at")),
            _session_value(session, "session_id", 0) or 0,
        ),
        reverse=True,
    )

    latest_sessions = []
    seen_scenes = set()
    for session in successful_sessions:
        scene_key = (
            _session_value(session, "adventure_id"),
            _session_value(session, "scene_id"),
        )
        if scene_key not in scene_lookup or scene_key in seen_scenes:
            continue
        seen_scenes.add(scene_key)
        latest_sessions.append(session)

    recent_feedback = []
    for session in latest_sessions[:5]:
        adventure_id = _session_value(session, "adventure_id")
        scene_id = _session_value(session, "scene_id")
        adventure = adventure_lookup[adventure_id]
        scene = scene_lookup[(adventure_id, scene_id)]
        phrases = _split_feedback_items(_session_value(session, "used_phrases", ""))
        words = _split_feedback_items(_session_value(session, "used_words", ""))
        improve_next = _split_feedback_items(_session_value(session, "improve_next", ""))
        grammar_tips = _split_feedback_items(_session_value(session, "grammar_tips", ""))
        recent_feedback.append({
            "adventure_id": adventure_id,
            "adventure_title": adventure.get("title", "Untitled adventure"),
            "scene_id": scene_id,
            "scene_title": scene.get("title", "Untitled scene"),
            "attempt_id": _session_value(session, "session_id"),
            "attempt_number": (_session_value(session, "sequence_nr", 0) or 0) + 1,
            "summary": _session_value(session, "session_achievement", "") or "",
            "estimated_CEFR_level": _session_value(
                session, "estimated_CEFR_level", "Not measured"
            ) or "Not measured",
            "strengths": _unique_items(phrases, words),
            "improvements": _unique_items(improve_next, grammar_tips),
            "completed_at": _serialize_timestamp(
                _session_value(session, "completed_at")
            ),
            "score": None,
        })

    learned_vocabulary = _unique_items(*[
        _split_feedback_items(_session_value(session, "used_words", ""))
        for session in latest_sessions
    ])
    learned_grammar = _unique_items(*[
        _split_feedback_items(_session_value(session, "grammar_tips", ""))
        for session in latest_sessions
    ])
    achieved_levels = [
        _session_value(session, "estimated_CEFR_level")
        for session in successful_sessions
        if (
            _session_value(session, "adventure_id"),
            _session_value(session, "scene_id"),
        ) in scene_lookup
    ]

    reply = {
        "summary": {
            "adventures_started": adventures_started,
            "adventures_completed": adventures_completed,
            "scenes_completed": scenes_completed,
            "highest_estimated_CEFR_level": highest_CEFR_result(achieved_levels),
        },
        "recent_feedback": recent_feedback,
        "learned_vocabulary": {
            "implemented": True,
            "total_words": len(learned_vocabulary),
            "items": learned_vocabulary,
        },
        "learned_grammar": {
            "implemented": True,
            "total_topics": len(learned_grammar),
            "items": learned_grammar,
        },
    }
    return reply, "OK"




