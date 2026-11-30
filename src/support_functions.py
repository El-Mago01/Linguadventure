def calculate_progress_percent(status_code_str: str):
    denominator = 0
    status_code = int(status_code_str)
    for index in range(len(status_code_str)):
        denominator += status_code % 10
        status_code = status_code // 10
    divisor = 2 * len(status_code_str)
    return denominator / divisor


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

def highest_CEFR_result(CEFR_results: list)-> str:
    if len(CEFR_results) == 0:
        return "Not measured"
    current_result = "A1"
    current_total_char_value = 0
    for result in CEFR_results:
        total_char_value = 0
        if len(result) != 2:
            return "Not measured"
        for char in result:
            total_char_value = total_char_value + ord(char)
        if total_char_value > current_total_char_value:
            current_total_char_value = total_char_value
            current_result = result
    return current_result

def fetch_learning_journey_data(adventure_data: list)->tuple[dict|None, str]:
    key_list_adventure = [
        ("adventure_id", int),
        ('status_code', str),
        ("title", str),
        ("scenes", list),
        ("session_data", dict|None),
    ]
    key_list_session = [
        ("evaluation", dict),
    ]
    key_list_session_evaluation = [
        ("estimated_CEFR_level", str),
        ("summary", str),
        ("strengths", str),
        ("areas_to_improve", str),
    ]
    adventures_started = 0
    adventures_completed = 0
    scenes_completed = 0
    highest_CEFR = "C2"
    recent_feedback = []
    learned_vocabulary = []
    learned_grammar = []
    achieved_CEFRs = []
    for adventure in adventure_data:
        this_adventure_completed = False
        result, reason = field_check(adventure, key_list_adventure)
        if not result:
            return None, f"Adventure element not found. Reason: {reason}."
        adventures_started += 1
        scenes_completed += adventure["status_code"].count("2")
        if adventure["status_code"].count("2") == len(adventure["status_code"]):
            adventures_completed += 1
            this_adventure_completed = True
        if this_adventure_completed:
            result, reason = field_check(adventure["session_data"], key_list_session)
            if result:
                result, reason = field_check(adventure["session_data"]["evaluation"], key_list_session_evaluation)
                if result:
                    learned_vocabulary.append(adventure["session_data"]["evaluation"]["summary"])
                    learned_grammar.append(adventure["session_data"]["evaluation"]["strengths"])
                    achieved_CEFRs.append(adventure["session_data"]["evaluation"]["estimated_CEFR_level"])
                    recent_feedback.append(adventure["session_data"]["evaluation"]["areas_to_improve"])
    highest_CEFR = highest_CEFR_result(achieved_CEFRs)
    reply = {
        "summary": {
            "adventures_started": adventures_started,
            "adventures_completed": adventures_completed,
            "scenes_completed": scenes_completed,
            "highest_estimated_CEFR_level": highest_CEFR,
        },
        "recent_feedback": recent_feedback,
        "learned_vocabulary": {
            "implemented": True,
            "items": learned_vocabulary,
            "total_words" : len(learned_vocabulary),
        },
        "learned_grammar": {
            "implemented": True,
            "items": learned_grammar,
            "total_words" : len(learned_grammar),
        }
    }
    return reply, "OK"




