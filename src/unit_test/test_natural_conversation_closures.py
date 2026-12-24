from types import SimpleNamespace
from unittest.mock import patch

from flask import Flask, session
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage


class _StructuredModel:
    def __init__(self, results, calls):
        self.results = results
        self.calls = calls

    def invoke(self, messages):
        self.calls.append(messages)
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


class _StructuredLLM:
    def __init__(self, results):
        self.results = list(results)
        self.calls = []

    def with_structured_output(self, _schema, **_kwargs):
        return _StructuredModel(self.results, self.calls)


class _InvokeLLM:
    def __init__(self, content):
        self.content = content
        self.calls = []

    def invoke(self, messages):
        self.calls.append(messages)
        return SimpleNamespace(content=self.content)


class _PersonaLLM:
    def __init__(self, raw_content, structured_results):
        self.raw_content = raw_content
        self.structured_results = list(structured_results)
        self.structured_calls = []

    def invoke(self, _messages):
        return SimpleNamespace(content=self.raw_content)

    def with_structured_output(self, _schema, **_kwargs):
        return _StructuredModel(
            self.structured_results,
            self.structured_calls,
        )


def _scene_info(**overrides):
    scene = {
        "target_language": "Portuguese",
        "target_locale": "pt-PT",
        "title": "At the café",
        "description": "Find the next clue.",
        "goal": "Identify which driver took the parcel.",
        "exit": "The learner identifies Rui as the driver.",
        "ending": "Miguel confirms Rui is waiting at the station.",
        "steps": "Ask about the parcel, then identify the driver.",
        "persona": {
            "first_name": "Miguel",
            "last_name": "Pereira",
            "role": "Café owner",
            "gender": "male",
            "description": "Warm and practical",
        },
        "is_final_scene": False,
        "next_scene": {
            "title": "At the station",
            "location": "Rossio station",
            "situation": "Rui is waiting beside his taxi.",
            "intro": "You arrive at the taxi rank.",
        },
        "adventure_ending": "The parcel is returned to its owner.",
        "learner_level": "A2",
    }
    scene.update(overrides)
    return scene


def test_classifier_receives_goal_exit_and_chronological_transcript():
    from src.play import session as session_module

    fake_llm = _StructuredLLM([
        session_module.MessageClassifier(action_to_take="continue", missing="Driver")
    ])
    state = {
        "messages": [
            SystemMessage(content="actor setup"),
            HumanMessage(content="Olá"),
            AIMessage(content="Bom dia"),
            HumanMessage(content="Foi o Rui?"),
        ],
        "scene_info": _scene_info(),
        "adventure_id": 1,
        "scene_id": 2,
    }
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "test-secret"

    with app.test_request_context("/"):
        session["cycle_count"] = 2
        with patch.object(session_module, "llm", fake_llm):
            result = session_module.router_1.__wrapped__(state)

    classifier_messages = fake_llm.calls[0]
    assert "Identify which driver took the parcel." in classifier_messages[0].content
    assert "The learner identifies Rui as the driver." in classifier_messages[0].content
    assert [message.content for message in classifier_messages[1:]] == [
        "Olá",
        "Bom dia",
        "Foi o Rui?",
    ]
    assert result["attempt_ended"] is False
    assert result["scene_completed"] is False


def test_corrector_receives_the_latest_learner_message_before_classification():
    from src.play import session as session_module

    fake_llm = _InvokeLLM("Foi o Rui?")
    state = {
        "messages": [
            SystemMessage(content="actor setup"),
            HumanMessage(content="Olá"),
            AIMessage(content="Bom dia"),
            HumanMessage(content="Foi Rui?"),
        ],
        "corrections": [SystemMessage(content="correction setup")],
    }

    with patch.object(session_module, "llm", fake_llm):
        result = session_module.message_corrector.__wrapped__(state)

    assert [message.content for message in fake_llm.calls[0]] == [
        "correction setup",
        "Olá",
        "Bom dia",
        "Foi Rui?",
    ]
    assert result["corrections"][0].content == "Foi o Rui?"


def test_ordinary_persona_retries_wait_only_reply_with_immediate_outcome():
    from src.play import session as session_module

    wait_only = (
        "Capisco. Aspetti un momento, controllo il sistema. "
        "Un momento, per favore."
    )
    repaired = (
        "Controllo subito il sistema. Vedo che la segnalazione è registrata, "
        "ma manca il numero d'ordine. Me lo può indicare?"
    )
    fake_llm = _PersonaLLM(
        wait_only,
        [
            SimpleNamespace(message=wait_only, response_state="awaiting_learner"),
            SimpleNamespace(message=repaired, response_state="awaiting_learner"),
        ],
    )
    state = {
        "messages": [
            SystemMessage(content="actor setup"),
            HumanMessage(content="Ho un problema con il mio ordine."),
        ],
        "scene_info": _scene_info(
            target_language="Italian",
            target_locale="it-IT",
        ),
    }

    with patch.object(session_module, "llm", fake_llm):
        result = session_module.persona_actor.__wrapped__(state)

    assert result["messages"][0].content == repaired
    assert len(fake_llm.structured_calls) == 2
    assert "cannot wait" in fake_llm.structured_calls[1][-1].content.lower()


def test_deferred_status_triggers_repair_even_without_explicit_wait_phrase():
    from src.play import session as session_module

    fake_llm = _PersonaLLM(
        "Mi occuperò della richiesta.",
        [
            SimpleNamespace(
                message="Mi occuperò della richiesta.",
                response_state="deferred",
            ),
            SimpleNamespace(
                message="Il sistema mostra che l'ordine è in preparazione.",
                response_state="answered",
            ),
        ],
    )
    state = {
        "messages": [SystemMessage(content="actor setup"), HumanMessage(content="Novità?")],
        "scene_info": _scene_info(
            target_language="Italian",
            target_locale="it-IT",
        ),
    }

    with patch.object(session_module, "llm", fake_llm):
        result = session_module.persona_actor.__wrapped__(state)

    assert result["messages"][0].content == (
        "Il sistema mostra che l'ordine è in preparazione."
    )


def test_final_check_promise_is_repaired_when_status_is_mislabeled():
    from src.play import session as session_module

    fake_llm = _PersonaLLM(
        "Controllo il sistema.",
        [
            SimpleNamespace(
                message="Controllo il sistema.",
                response_state="awaiting_learner",
            ),
            SimpleNamespace(
                message="Il sistema mostra che l'ordine è in preparazione.",
                response_state="answered",
            ),
        ],
    )
    state = {
        "messages": [SystemMessage(content="actor setup"), HumanMessage(content="Novità?")],
        "scene_info": _scene_info(
            target_language="Italian",
            target_locale="it-IT",
        ),
    }

    with patch.object(session_module, "llm", fake_llm):
        result = session_module.persona_actor.__wrapped__(state)

    assert result["messages"][0].content == (
        "Il sistema mostra che l'ordine è in preparazione."
    )


def test_check_and_outcome_in_same_sentence_is_not_rejected():
    from src.play import session as session_module

    complete_turn = "Controllo il sistema e vedo che l'ordine è registrato."
    fake_llm = _PersonaLLM(
        complete_turn,
        [
            SimpleNamespace(message=complete_turn, response_state="answered"),
            SimpleNamespace(message=complete_turn, response_state="answered"),
        ],
    )
    state = {
        "messages": [SystemMessage(content="actor setup"), HumanMessage(content="Novità?")],
        "scene_info": _scene_info(
            target_language="Italian",
            target_locale="it-IT",
        ),
    }

    with patch.object(session_module, "llm", fake_llm):
        result = session_module.persona_actor.__wrapped__(state)

    assert result["messages"][0].content == complete_turn
    assert len(fake_llm.structured_calls) == 1


def test_repeated_wait_only_reply_uses_locale_fallback_without_inventing_result():
    from src.play import session as session_module

    first = "Aspetti un momento, per favore."
    second = "Attenda, torno subito."
    fake_llm = _PersonaLLM(
        first,
        [
            SimpleNamespace(message=first, response_state="deferred"),
            SimpleNamespace(message=second, response_state="deferred"),
        ],
    )
    state = {
        "messages": [SystemMessage(content="actor setup"), HumanMessage(content="Può controllare?")],
        "scene_info": _scene_info(
            target_language="Italian",
            target_locale="it-IT",
        ),
    }

    with patch.object(session_module, "llm", fake_llm):
        result = session_module.persona_actor.__wrapped__(state)

    assert result["messages"][0].content == (
        "Non posso completare questo controllo in background. "
        "Mi dica quali informazioni ha già, così continuiamo."
    )


def test_ordinary_persona_prompt_forbids_deferred_background_actions():
    from src.play import session as session_module

    prompt = session_module.actor_setup(_scene_info(), learner_level="A2")

    assert "Never ask the learner to wait" in prompt
    assert "same response" in prompt


def test_response_path_selects_ordinary_or_closing_persona():
    from src.play import session as session_module

    assert session_module.response_path({
        "goal_achieved": False,
        "max_cycle_achieved": False,
    }) == "ordinary"
    assert session_module.response_path({
        "goal_achieved": True,
        "max_cycle_achieved": False,
    }) == "closing"
    assert session_module.response_path({
        "goal_achieved": False,
        "max_cycle_achieved": True,
    }) == "closing"


def test_closing_is_included_in_evaluation_and_persisted_transcript():
    from src.play import session as session_module

    evaluation = session_module.SessionEvaluationScheme(
        session_achievement="Identified the driver.",
        estimated_CEFR_level="A2",
        strengths="motorista",
        areas_to_improve="",
        missing_to_next_level="Practise longer explanations.",
        used_words="motorista",
        used_phrases="Foi o Rui.",
        grammar_tips="",
    )
    fake_llm = _StructuredLLM([evaluation])
    stored_states = []

    def store_session(_adventure_id, _scene_id, _student_id, state):
        stored_states.append(state)
        return SimpleNamespace(session_id=41, sequence_nr=0), "OK"

    closing = "Obrigado. O Rui espera na estação. Até breve."
    state = {
        "messages": [
            SystemMessage(content="actor setup"),
            HumanMessage(content="Foi o Rui."),
            AIMessage(content=closing),
        ],
        "corrections": [
            SystemMessage(content="correction setup"),
            HumanMessage(content="Foi o Rui."),
            AIMessage(content="✔"),
        ],
        "scene_info": _scene_info(),
        "goal_achieved": True,
        "max_cycle_achieved": False,
        "attempt_ended": True,
        "scene_completed": True,
        "adventure_completed": False,
        "next_scene_unlocked": True,
        "adventure_id": 1,
        "scene_id": 2,
        "student_id": 7,
    }

    with (
        patch.object(session_module, "llm", fake_llm),
        patch.object(
            session_module,
            "current_user",
            SimpleNamespace(is_authenticated=True, student_id=7),
        ),
        patch.object(
            session_module.dm,
            "store_session_data",
            side_effect=store_session,
        ),
    ):
        result = session_module.session_evaluator.__wrapped__(state)

    assert stored_states[0]["messages"][-1].content == closing
    assert "recommend a retake" in fake_llm.calls[0][0].content
    assert fake_llm.calls[0][-1].content == closing
    assert result["attempt_id"] == 41


def test_turn_limit_ends_attempt_without_completing_or_unlocking_scene():
    from src.play import session as session_module

    fake_llm = _StructuredLLM([
        session_module.MessageClassifier(action_to_take="continue", missing="Driver")
    ])
    state = {
        "messages": [
            SystemMessage(content="actor setup"),
            HumanMessage(content="Ainda não sei."),
        ],
        "scene_info": _scene_info(),
        "adventure_id": 1,
        "scene_id": 2,
    }
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "test-secret"

    with app.test_request_context("/"):
        session["cycle_count"] = session_module.MAX_CYCLE - 1
        with patch.object(session_module, "llm", fake_llm):
            result = session_module.router_1.__wrapped__(state)

    assert result == {
        "goal_achieved": False,
        "max_cycle_achieved": True,
        "attempt_ended": True,
        "scene_completed": False,
        "next_scene_unlocked": False,
    }


def test_unsuccessful_attempt_never_runs_progress_or_adventure_completion():
    from src.play import session as session_module

    state = {
        "adventure_id": 1,
        "scene_id": 2,
        "student_id": 7,
        "goal_achieved": False,
        "max_cycle_achieved": True,
        "attempt_ended": True,
        "scene_completed": False,
    }

    def fail_if_called(*_args, **_kwargs):
        raise AssertionError("unsuccessful attempts must not mutate progress")

    with (
        patch.object(
            session_module,
            "current_user",
            SimpleNamespace(student_id=7),
        ),
        patch.object(
            session_module.dm,
            "complete_and_unlock_scene",
            side_effect=fail_if_called,
        ),
        patch.object(
            session_module.dm,
            "all_scenes_completed",
            side_effect=fail_if_called,
        ),
    ):
        result = session_module.router_2.__wrapped__(state)

    assert result == {"adventure_completed": False}


def test_invalid_closing_is_corrected_once_then_locale_fallback_is_used():
    from src.play import session as session_module

    fake_llm = _StructuredLLM([
        session_module.ClosingPersonaMessage(
            message="Quer ir agora?",
            expects_reply=False,
        ),
        session_module.ClosingPersonaMessage(
            message="Pode responder?",
            expects_reply=True,
        ),
    ])
    state = {
        "messages": [
            SystemMessage(content="actor setup"),
            HumanMessage(content="Foi o Rui."),
        ],
        "scene_info": _scene_info(),
        "goal_achieved": True,
        "max_cycle_achieved": False,
    }

    with patch.object(session_module, "llm", fake_llm):
        result = session_module.closing_persona_actor.__wrapped__(state)

    assert len(fake_llm.calls) == 2
    assert "invalid" in fake_llm.calls[1][-1].content.lower()
    assert result["messages"][0].content == "Obrigado. Está tudo resolvido. Até breve."


def test_final_scene_closing_uses_adventure_ending_and_never_asks_for_reply():
    from src.play import session as session_module

    fake_llm = _StructuredLLM([
        session_module.ClosingPersonaMessage(
            message="A encomenda voltou ao dono. Conseguimos. Até breve!",
            expects_reply=False,
        )
    ])
    state = {
        "messages": [
            SystemMessage(content="actor setup"),
            HumanMessage(content="Aqui está a encomenda."),
        ],
        "scene_info": _scene_info(is_final_scene=True, next_scene=None),
        "goal_achieved": True,
        "max_cycle_achieved": False,
    }

    with patch.object(session_module, "llm", fake_llm):
        result = session_module.closing_persona_actor.__wrapped__(state)

    prompt = fake_llm.calls[0][0].content
    assert "The parcel is returned to its owner." in prompt
    assert "resolve the main outcome" in prompt
    assert result["messages"][0].content.endswith("!")
    assert not result["messages"][0].content.endswith("?")


def test_ordinary_scene_closing_uses_next_scene_transition_without_a_question():
    from src.play import session as session_module

    fake_llm = _StructuredLLM([
        session_module.ClosingPersonaMessage(
            message="O Rui espera na estação. Pode seguir para lá. Até breve.",
            expects_reply=False,
        )
    ])
    state = {
        "messages": [
            SystemMessage(content="actor setup"),
            HumanMessage(content="Foi o Rui."),
        ],
        "scene_info": _scene_info(),
        "goal_achieved": True,
        "max_cycle_achieved": False,
    }

    with patch.object(session_module, "llm", fake_llm):
        result = session_module.closing_persona_actor.__wrapped__(state)

    prompt = fake_llm.calls[0][0].content
    assert "At the station" in prompt
    assert "bridge naturally to the next scene" in prompt
    assert result["messages"][0].content.endswith(".")


def test_unsuccessful_closing_and_feedback_do_not_claim_success():
    from src.play import session as session_module

    fake_llm = _StructuredLLM([
        session_module.ClosingPersonaMessage(
            message="Obrigado pela conversa. Podemos tentar de novo noutra ocasião.",
            expects_reply=False,
        )
    ])
    state = {
        "messages": [
            SystemMessage(content="actor setup"),
            HumanMessage(content="Ainda não encontrei."),
        ],
        "scene_info": _scene_info(),
        "goal_achieved": False,
        "max_cycle_achieved": True,
    }

    with patch.object(session_module, "llm", fake_llm):
        result = session_module.closing_persona_actor.__wrapped__(state)

    assert fake_llm.calls == []
    assert result["messages"][0].content == (
        "Obrigado pela conversa. Podemos tentar de novo noutra ocasião."
    )


def test_turn_limit_api_returns_final_persona_turn_and_attempt_ended():
    from src.play import routes

    app = Flask(__name__)
    app.config.update(SECRET_KEY="test-secret", TESTING=True)
    app.register_blueprint(routes.play)
    state = {
        "messages": [AIMessage(content="Podemos tentar novamente noutra ocasião.")],
        "corrections": [AIMessage(content="Ainda não encontrei.")],
        "scene_completed": False,
        "attempt_ended": True,
        "adventure_completed": False,
        "next_scene_unlocked": False,
        "goal_achieved": False,
        "max_cycle_achieved": True,
        "session_evaluation": {
            "session_achievement": "Practised asking for the driver.",
            "estimated_CEFR_level": "A1",
            "used_words": "motorista",
            "used_phrases": "",
            "areas_to_improve": "Ask a complete question.",
            "missing_to_next_level": "Retake the scene and identify the driver.",
            "grammar_tips": "Use quem foi.",
        },
    }

    with (
        patch.object(
            routes,
            "current_user",
            SimpleNamespace(is_active=True, student_id=7),
        ),
        patch.object(
            routes.dm,
            "adventure_access_for_student",
            return_value=(True, "OK"),
        ),
        patch.object(routes.dm, "student_adventure_exists", return_value=True),
        patch.object(routes.dm, "scene_exists", return_value=True),
        patch.object(routes.dm, "scene_is_unlocked", return_value=True),
        patch.object(routes.dm, "get_all_session_data_for_scene", return_value=[]),
        patch.object(routes.dm, "get_all_scenes", return_value=([
            {"scene_id": 2},
            {"scene_id": 3},
        ], "OK")),
        patch.object(routes, "get_persona_reply", return_value=(state, "OK")),
    ):
        with app.test_client() as client:
            response = client.put(
                "/api/play_scene/1/2",
                json={"message": "Ainda não encontrei."},
            )
            with client.session_transaction() as flask_session:
                active_thread = flask_session.get("thread_id")
                cycle_count = flask_session.get("cycle_count")

    payload = response.get_json()
    assert response.status_code == 200
    assert payload["persona_turn"]["text"] == (
        "Podemos tentar novamente noutra ocasião."
    )
    assert payload["attempt_ended"] is True
    assert payload["scene_completed"] is False
    assert payload["adventure_completed"] is False
    assert payload["next_scene_unlocked"] is False
    assert payload["feedback"]["goal_achieved"] is False
    assert active_thread is None
    assert cycle_count == 0


def test_creator_and_localizer_prompts_define_exit_and_ending_contract():
    from src.adventures import ai_creator, ai_localizer

    prompts = (
        ai_creator.AUTHORING_SYSTEM_PROMPT,
        ai_creator.FULL_DRAFT_SYSTEM_PROMPT,
        ai_creator.OUTLINE_REVISION_SYSTEM_PROMPT,
        ai_creator.REFINEMENT_SYSTEM_PROMPT,
        ai_localizer.LOCALIZATION_OUTLINE_SYSTEM_PROMPT,
        ai_localizer.LOCALIZATION_REFINEMENT_SYSTEM_PROMPT,
        ai_localizer.LOCALIZATION_FULL_DRAFT_SYSTEM_PROMPT,
        ai_localizer.LOCALIZATION_DRAFT_REFINEMENT_SYSTEM_PROMPT,
    )
    for prompt in prompts:
        normalized = " ".join(prompt.split()).lower()
        assert "exit condition" in normalized
        assert "final declarative response" in normalized
        assert "must not introduce a new question" in normalized
        assert "non-final" in normalized and "next scene" in normalized
        assert "final scene" in normalized and "complete adventure" in normalized
