from languages import LANGUAGE_CATALOG


EXPECTED_CASES = {
    "pl-PL": {
        "correct_baseline": "Gdzie jest hotel?",
        "grammar_error": "Gdzie są hotel?",
        "wrong_word": "Szukam przystanku.",
        "pronunciation": "Szukam kasy.",
    },
    "pt-PT": {
        "correct_baseline": "Onde fica a estação?",
        "grammar_error": "Onde ficam a estação?",
        "wrong_word": "Queria um talão.",
        "pronunciation": "Queria pão, por favor.",
    },
    "pt-BR": {
        "correct_baseline": "Onde fica o ponto de ônibus?",
        "grammar_error": "Onde ficam o ponto de ônibus?",
        "wrong_word": "Quero uma passagem para o aeroporto.",
        "pronunciation": "Quero um carro.",
    },
    "nl-NL": {
        "correct_baseline": "Waar is het station?",
        "grammar_error": "Waar zijn het station?",
        "wrong_word": "Ik zoek de bushalte.",
        "pronunciation": "Ik zoek de muur.",
    },
    "en-US": {
        "correct_baseline": "Where is the hotel?",
        "grammar_error": "Where are the hotel?",
        "wrong_word": "Can I lend your umbrella?",
        "pronunciation": "Is the ship near here?",
    },
    "es-ES": {
        "correct_baseline": "¿Dónde está la estación?",
        "grammar_error": "¿Dónde están la estación?",
        "wrong_word": "Busco la librería.",
        "pronunciation": "Quiero un plato de arroz.",
    },
    "it-IT": {
        "correct_baseline": "Dov’è la stazione?",
        "grammar_error": "Dove sono la stazione?",
        "wrong_word": "Cerco la libreria.",
        "pronunciation": "Vorrei una penna.",
    },
    "de-DE": {
        "correct_baseline": "Wo ist das Hotel?",
        "grammar_error": "Wo sind das Hotel?",
        "wrong_word": "Ich suche die Bushaltestelle.",
        "pronunciation": "Ich suche die Kirche.",
    },
}

EXPECTED_GREETINGS = {
    "pl-PL": "Cześć! W czym mogę pomóc?",
    "pt-PT": "Olá! Como posso ajudar?",
    "pt-BR": "Olá! Como posso ajudar?",
    "it-IT": "Ciao! Come posso aiutarti?",
    "en-US": "Hello! How can I help?",
    "nl-NL": "Hallo! Hoe kan ik helpen?",
    "es-ES": "¡Hola! ¿Cómo puedo ayudarte?",
    "de-DE": "Hallo! Wie kann ich helfen?",
}


def test_language_catalog_exposes_neutral_greetings_and_requested_cases():
    assert set(LANGUAGE_CATALOG) == set(EXPECTED_CASES)
    for locale, expected_cases in EXPECTED_CASES.items():
        language = LANGUAGE_CATALOG[locale]
        assert language["persona_greeting"] == EXPECTED_GREETINGS[locale]
        assert language["test_cases"] == expected_cases
        assert "persona_prompt" not in language
