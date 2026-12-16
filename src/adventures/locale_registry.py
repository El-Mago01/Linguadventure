"""Canonical content locales and transitional legacy-language mappings."""

from __future__ import annotations

import re
import unicodedata


SUPPORTED_CONTENT_LOCALES = {
    "en-GB": "English (United Kingdom)",
    "nl-NL": "Dutch (Netherlands)",
    "de-DE": "German (Germany)",
    "fil-PH": "Filipino (Philippines)",
    "pt-PT": "Portuguese (Portugal)",
    "es-ES": "Spanish (Spain)",
    "it-IT": "Italian (Italy)",
    "pl-PL": "Polish (Poland)",
}

LEGACY_LANGUAGE_LOCALES = {
    "english": "en-GB",
    "dutch": "nl-NL",
    "german": "de-DE",
    "filipino": "fil-PH",
    "portuguese": "pt-PT",
    "spanish": "es-ES",
    "italian": "it-IT",
    "polish": "pl-PL",
}

LOCALE_LEGACY_LANGUAGES = {
    locale: language.title()
    for language, locale in LEGACY_LANGUAGE_LOCALES.items()
}


def content_locale_options() -> list[dict[str, str]]:
    """Return the supported content locales as stable API/UI options."""
    return [
        {"code": code, "label": label}
        for code, label in sorted(SUPPORTED_CONTENT_LOCALES.items())
    ]


def normalize_content_locale(value: object, *, default: str | None = None) -> str:
    """Return a registered locale for a locale code or legacy language name."""
    candidate = str(value or "").strip()
    if not candidate:
        if default is None:
            raise ValueError("target locale is required")
        candidate = default
    if candidate in SUPPORTED_CONTENT_LOCALES:
        return candidate
    locale = LEGACY_LANGUAGE_LOCALES.get(candidate.casefold())
    if locale is None:
        raise ValueError(f"unsupported content locale: {candidate}")
    return locale


def legacy_language_for_locale(locale: str) -> str:
    """Return the legacy language label expected by the current UI."""
    return LOCALE_LEGACY_LANGUAGES.get(locale, locale)


def content_slug(value: object, *, fallback: str = "content") -> str:
    """Create a portable v2 slug without coupling persistence to Pydantic."""
    normalized = unicodedata.normalize("NFKD", str(value or ""))
    ascii_value = normalized.encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_value.casefold()).strip("-")
    return (slug or fallback)[:100].rstrip("-")
