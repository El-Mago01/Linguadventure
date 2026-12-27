"""Administrator-facing description of AI models and observation coverage."""

from __future__ import annotations

from collections.abc import Mapping
from urllib.parse import urlparse


def _public_http_url(value: object) -> str:
    candidate = str(value or "").strip().rstrip("/")
    parsed = urlparse(candidate)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.netloc
        or parsed.username is not None
        or parsed.password is not None
        or bool(parsed.query)
        or bool(parsed.fragment)
    ):
        return ""
    return candidate


def build_ai_observability_report(
    config: Mapping,
    accepted_authoring: dict,
) -> dict:
    """Describe configured models without exposing credentials or raw prompts."""

    langfuse_configured = bool(config.get("LANGFUSE_CONFIGURED", False))
    tracing_enabled = bool(config.get("LANGFUSE_TRACING_ENABLED", True))
    if not langfuse_configured:
        langfuse_status = "not_configured"
    elif not tracing_enabled:
        langfuse_status = "disabled"
    else:
        langfuse_status = "enabled"

    models = [
        {
            "feature": "Scene conversation and evaluation",
            "model": str(config.get(
                "AI_CONVERSATION_MODEL", "gpt-4.1-mini"
            )),
            "purpose": (
                "Answers the learner as a story character, suggests language "
                "corrections, checks whether a scene is complete, and writes "
                "learning feedback."
            ),
            "observation": (
                "Langfuse can show a detailed record of each learner turn and "
                "its separate AI steps when tracing is active. Application "
                "errors also go to the normal log."
            ),
            "coverage": "External detailed traces",
        },
        {
            "feature": "Adventure creation and localization",
            "model": str(config.get(
                "AI_AUTHORING_MODEL", "gpt-4.1-mini"
            )),
            "purpose": (
                "Helps administrators plan, write, improve, and localize "
                "adventures and their personas."
            ),
            "observation": (
                "When accepted work is saved, LinguAdventure stores the model "
                "name, the kind of authoring action, and protected digital "
                "fingerprints. Failed or discarded attempts are not included."
            ),
            "coverage": "Accepted revisions only",
        },
        {
            "feature": "Persona portraits and adventure posters",
            "model": str(config.get(
                "AI_IMAGE_MODEL", "gpt-image-2.6-flare"
            )),
            "purpose": (
                "Creates draft persona portraits and adventure posters for an "
                "administrator to review before saving."
            ),
            "observation": (
                "The application records whether the administrator action "
                "succeeded or failed and logs safe error details. It does not "
                "keep a local count of successful image requests."
            ),
            "coverage": "Audit and error logs only",
        },
    ]

    return {
        "models": models,
        "browser_speech_note": (
            "Speech input is handled by the learner’s browser. "
            "LinguAdventure asks the browser to recognize speech, but it "
            "does not choose the browser provider’s model or receive its "
            "request, token, or cost totals. Browser speech is therefore not "
            "one of the three server-side models listed here."
        ),
        "langfuse": {
            "configured": langfuse_configured,
            "tracing_enabled": tracing_enabled,
            "status": langfuse_status,
            "base_url": _public_http_url(
                config.get("LANGFUSE_BASE_URL_PUBLIC", "")
            ),
        },
        "accepted_authoring": accepted_authoring,
        "limitations": [
            (
                "There is no trustworthy local total for AI calls, tokens, "
                "latency, or cost across every feature. Scene-player token and "
                "latency details belong to Langfuse when tracing is enabled."
            ),
            (
                "Accepted authoring revisions are not a total of all authoring "
                "calls: rejected, failed, discarded, and unsaved generations "
                "do not create revision records."
            ),
            (
                "Image generation has no durable local usage counter or token "
                "and cost record."
            ),
            (
                "The application has no automated usage alert, budget, or "
                "incident notification yet."
            ),
        ],
    }
