from types import SimpleNamespace


def _adventure(**overrides):
    values = {
        "adventure_id": 7,
        "target_locale": "pt-PT",
        "title": "The Lost Parcel",
        "complexity": "moderate",
        "minutes": 15,
        "setting": "Lisbon",
        "description": "Find a parcel that was delivered to the wrong address.",
        "intro": "A neighbour asks the learner for help.",
        "objectives": "Ask for directions and describe a parcel.",
        "story_outline": "Ask the neighbour, visit the shop, and return the parcel.",
        "cliff_hanger": "The parcel is returned to its owner.",
        "poster_visual_direction": "A warm Lisbon street in documentary style.",
        "image_url": "/static/images/adventures/parcel.jpg",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def _persona(**overrides):
    values = {
        "persona_id": 11,
        "target_locale": "pt-PT",
        "first_name": "Ines",
        "last_name": "Costa",
        "description": "A helpful shopkeeper",
        "role": "Shopkeeper",
        "portrait_description": "A friendly shopkeeper behind the counter.",
        "image_url": "/static/images/personas/ines.jpg",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def _scene(**overrides):
    values = {
        "scene_id": 21,
        "scene_key": "parcel-shop",
        "scene_order_nr": 1,
        "persona_id": 11,
        "title": "At the parcel shop",
        "situation": "The learner asks whether the parcel was left here.",
        "goal": "Find the parcel.",
        "steps": "Greet the shopkeeper and describe the parcel.",
        "location": "A parcel shop in Lisbon",
        "intro": "The learner enters the parcel shop.",
        "learning_focus": "Questions and descriptions",
        "vocabulary": "parcel; address; neighbour",
        "grammar": "Polite questions",
        "must": "Confirm that the parcel is at the shop.",
        "must_not": "Do not ask the learner to pay.",
        "exit": "The parcel is identified.",
        "ending": "Ines hands the learner the parcel and says goodbye.",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def test_complete_draft_has_no_blockers_and_explicit_manual_warnings():
    from src.adventures.readiness import inspect_authoring_readiness

    report = inspect_authoring_readiness(
        _adventure(),
        [_scene()],
        {11: _persona()},
    )

    assert report.ready_for_review is True
    assert report.blocking_count == 0
    assert {item.code for item in report.warnings} == {
        "complexity_fit",
        "story_consistency",
        "duration_fit",
        "safety_and_culture",
    }
    assert report.content_fingerprint
    assert len(report.content_fingerprint) == 64


def test_report_aggregates_missing_content_structure_and_persona_errors():
    from src.adventures.readiness import inspect_authoring_readiness

    report = inspect_authoring_readiness(
        _adventure(description="", objectives=""),
        [
            _scene(
                scene_key="same-key",
                scene_order_nr=2,
                persona_id=11,
                goal="",
                ending="What would you like to do next?",
            ),
            _scene(
                scene_id=22,
                scene_key="same-key",
                scene_order_nr=4,
                persona_id=12,
            ),
        ],
        {
            11: _persona(target_locale="it-IT"),
        },
    )

    assert report.ready_for_review is False
    codes = {item.code for item in report.blockers}
    assert codes == {
        "overview_fields",
        "scene_order",
        "scene_keys",
        "scene_personas",
        "scene_fields",
        "scene_endings",
    }
    assert report.blocking_count == 6


def test_visual_assets_are_warnings_and_fingerprint_changes_with_content():
    from src.adventures.readiness import inspect_authoring_readiness

    first = inspect_authoring_readiness(
        _adventure(image_url="", poster_visual_direction=""),
        [_scene()],
        {11: _persona(image_url="", portrait_description="")},
    )
    changed = inspect_authoring_readiness(
        _adventure(image_url="", poster_visual_direction=""),
        [_scene(goal="Ask for and recover the missing parcel.")],
        {11: _persona(image_url="", portrait_description="")},
    )

    assert "visual_assets" in {item.code for item in first.warnings}
    assert first.content_fingerprint != changed.content_fingerprint


def test_warning_acceptances_require_a_reason_for_each_current_warning():
    from src.adventures.readiness import validate_warning_acceptances

    warning_codes = {"duration_fit", "safety_and_culture"}

    assert validate_warning_acceptances(
        warning_codes,
        {
            "duration_fit": "Reviewed against the complete dialogue plan.",
            "safety_and_culture": "Reviewed by the content administrator.",
        },
    ) == {
        "duration_fit": "Reviewed against the complete dialogue plan.",
        "safety_and_culture": "Reviewed by the content administrator.",
    }

    try:
        validate_warning_acceptances(
            warning_codes,
            {"duration_fit": "Reviewed."},
        )
    except ValueError as exc:
        assert "safety_and_culture" in str(exc)
    else:
        raise AssertionError("missing warning reason was accepted")

    try:
        validate_warning_acceptances(
            {"duration_fit"},
            {"duration_fit": "x" * 1001},
        )
    except ValueError as exc:
        assert "1000" in str(exc)
    else:
        raise AssertionError("oversized warning reason was accepted")
