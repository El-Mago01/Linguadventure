LANGUAGE_CATALOG = {
    "pl-PL": {
        "label": "Polish (Poland)",
        "iso_code": "pl",
        "literal_prompt": (
            "Zapisz dokładnie to, co zostało powiedziane, w oryginalnym języku nagrania. "
            "Zachowaj wypełniacze, powtórzenia, fałszywe początki, niedokończone zdania i błędy. "
            "Nie poprawiaj gramatyki ani stylu i nie dodawaj niewypowiedzianych słów."
        ),
        "persona_greeting": "Cześć! W czym mogę pomóc?",
        "test_cases": {
            "correct_baseline": "Gdzie jest hotel?",
            "grammar_error": "Gdzie są hotel?",
            "wrong_word": "Szukam przystanku.",
            "pronunciation": "Szukam kasy.",
        },
    },
    "pt-PT": {
        "label": "Portuguese (Portugal)",
        "iso_code": "pt",
        "literal_prompt": (
            "Transcreve exatamente o que foi dito no idioma original do áudio. "
            "Preserva hesitações, repetições, falsos começos, frases incompletas e erros. "
            "Não corrijas a gramática nem a formulação e não acrescentes palavras que não foram ditas."
        ),
        "persona_greeting": "Olá! Como posso ajudar?",
        "test_cases": {
            "correct_baseline": "Onde fica a estação?",
            "grammar_error": "Onde ficam a estação?",
            "wrong_word": "Queria um talão.",
            "pronunciation": "Queria pão, por favor.",
        },
    },
    "pt-BR": {
        "label": "Portuguese (Brazil)",
        "iso_code": "pt",
        "literal_prompt": (
            "Transcreva exatamente o que foi dito no idioma original do áudio. "
            "Preserve hesitações, repetições, falsos começos, frases incompletas e erros. "
            "Não corrija a gramática nem a formulação e não acrescente palavras que não foram ditas."
        ),
        "persona_greeting": "Olá! Como posso ajudar?",
        "test_cases": {
            "correct_baseline": "Onde fica o ponto de ônibus?",
            "grammar_error": "Onde ficam o ponto de ônibus?",
            "wrong_word": "Quero uma passagem para o aeroporto.",
            "pronunciation": "Quero um carro.",
        },
    },
    "it-IT": {
        "label": "Italian (Italy)",
        "iso_code": "it",
        "literal_prompt": (
            "Trascrivi esattamente ciò che viene detto nella lingua originale dell'audio. "
            "Conserva esitazioni, ripetizioni, false partenze, frasi incomplete ed errori. "
            "Non correggere la grammatica o la formulazione e non aggiungere parole non pronunciate."
        ),
        "persona_greeting": "Ciao! Come posso aiutarti?",
        "test_cases": {
            "correct_baseline": "Dov’è la stazione?",
            "grammar_error": "Dove sono la stazione?",
            "wrong_word": "Cerco la libreria.",
            "pronunciation": "Vorrei una penna.",
        },
    },
    "en-US": {
        "label": "English (United States)",
        "iso_code": "en",
        "literal_prompt": (
            "Transcribe exactly what is spoken in the audio's original language. "
            "Preserve fillers, repetitions, false starts, incomplete phrases, and mistakes. "
            "Do not correct grammar or wording and do not add words that were not spoken."
        ),
        "persona_greeting": "Hello! How can I help?",
        "test_cases": {
            "correct_baseline": "Where is the hotel?",
            "grammar_error": "Where are the hotel?",
            "wrong_word": "Can I lend your umbrella?",
            "pronunciation": "Is the ship near here?",
        },
    },
    "nl-NL": {
        "label": "Dutch (Netherlands)",
        "iso_code": "nl",
        "literal_prompt": (
            "Transcribeer precies wat er in de oorspronkelijke taal van de audio wordt gezegd. "
            "Behoud stopwoorden, herhalingen, valse starts, onvolledige zinnen en fouten. "
            "Corrigeer de grammatica of formulering niet en voeg geen onuitgesproken woorden toe."
        ),
        "persona_greeting": "Hallo! Hoe kan ik helpen?",
        "test_cases": {
            "correct_baseline": "Waar is het station?",
            "grammar_error": "Waar zijn het station?",
            "wrong_word": "Ik zoek de bushalte.",
            "pronunciation": "Ik zoek de muur.",
        },
    },
    "es-ES": {
        "label": "Spanish (Spain)",
        "iso_code": "es",
        "literal_prompt": (
            "Transcribe exactamente lo que se dice en el idioma original del audio. "
            "Conserva muletillas, repeticiones, falsos comienzos, frases incompletas y errores. "
            "No corrijas la gramática ni la redacción y no añadas palabras que no se dijeron."
        ),
        "persona_greeting": "¡Hola! ¿Cómo puedo ayudarte?",
        "test_cases": {
            "correct_baseline": "¿Dónde está la estación?",
            "grammar_error": "¿Dónde están la estación?",
            "wrong_word": "Busco la librería.",
            "pronunciation": "Quiero un plato de arroz.",
        },
    },
    "de-DE": {
        "label": "German (Germany)",
        "iso_code": "de",
        "literal_prompt": (
            "Transkribiere genau, was in der Originalsprache der Aufnahme gesagt wird. "
            "Behalte Füllwörter, Wiederholungen, Fehlstarts, unvollständige Sätze und Fehler bei. "
            "Korrigiere weder Grammatik noch Formulierung und füge keine ungesprochenen Wörter hinzu."
        ),
        "persona_greeting": "Hallo! Wie kann ich helfen?",
        "test_cases": {
            "correct_baseline": "Wo ist das Hotel?",
            "grammar_error": "Wo sind das Hotel?",
            "wrong_word": "Ich suche die Bushaltestelle.",
            "pronunciation": "Ich suche die Kirche.",
        },
    },
}


def get_language(locale):
    return LANGUAGE_CATALOG.get(locale)
