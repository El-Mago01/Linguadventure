LANGUAGE_CATALOG = {
    "pl-PL": {
        "label": "Polish (Poland)",
        "iso_code": "pl",
        "literal_prompt": (
            "Zapisz dokładnie to, co zostało powiedziane, w oryginalnym języku nagrania. "
            "Zachowaj wypełniacze, powtórzenia, fałszywe początki, niedokończone zdania i błędy. "
            "Nie poprawiaj gramatyki ani stylu i nie dodawaj niewypowiedzianych słów."
        ),
        "persona_prompt": "Cześć! Wróciłeś. Co się stało z twoim plecakiem?",
        "test_cases": {
            "grammar_error": "Ja wczoraj iść do kawiarni.",
            "fillers_repetition": "Yyy... ja, ja chyba zostawiłem plecak tutaj.",
            "self_correction": "Widziałem go we wtorek — nie, w czwartek.",
            "incomplete_phrase": "Książka na stole jest",
            "details_code_switch": "Marek, stolik 14B, 17,50 euro, near the window.",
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
        "persona_prompt": "Olá! Voltaste. O que aconteceu à tua mochila?",
        "test_cases": {
            "grammar_error": "Eu foi ao café ontem.",
            "fillers_repetition": "Hum... eu, eu acho que deixei a mochila aqui.",
            "self_correction": "Vi-a na terça — não, na quinta.",
            "incomplete_phrase": "O livro em cima da mesa está",
            "details_code_switch": "Miguel, mesa 14B, 17,50 euros, near the window.",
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
        "persona_prompt": "Olá! Você voltou. O que aconteceu com a sua mochila?",
        "test_cases": {
            "grammar_error": "Eu foi ao café ontem.",
            "fillers_repetition": "Hum... eu, eu acho que deixei a mochila aqui.",
            "self_correction": "Eu vi na terça — não, na quinta.",
            "incomplete_phrase": "O livro em cima da mesa está",
            "details_code_switch": "Miguel, mesa 14B, 17,50 reais, near the window.",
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
        "persona_prompt": "Ciao! Sei tornato. Che cosa è successo al tuo zaino?",
        "test_cases": {
            "grammar_error": "Io andare al bar ieri.",
            "fillers_repetition": "Ehm... io, io penso di aver lasciato lo zaino qui.",
            "self_correction": "L'ho visto martedì — no, giovedì.",
            "incomplete_phrase": "Il libro sul tavolo è",
            "details_code_switch": "Marco, tavolo 14B, 17,50 euro, near the window.",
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
        "persona_prompt": "Hello! You're back. What happened to your backpack?",
        "test_cases": {
            "grammar_error": "I goed to the café yesterday.",
            "fillers_repetition": "Um... I, I think I left the backpack here.",
            "self_correction": "I saw it on Tuesday — no, Thursday.",
            "incomplete_phrase": "The book on the table is",
            "details_code_switch": "Miguel, table 14B, $17.50, cerca de la ventana.",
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
        "persona_prompt": "Hallo! Je bent terug. Wat is er met je rugzak gebeurd?",
        "test_cases": {
            "grammar_error": "Ik gaan gisteren naar het café.",
            "fillers_repetition": "Eh... ik, ik denk dat ik de rugzak hier heb gelaten.",
            "self_correction": "Ik zag hem dinsdag — nee, donderdag.",
            "incomplete_phrase": "Het boek op de tafel is",
            "details_code_switch": "Maarten, tafel 14B, €17,50, cerca de la ventana.",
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
        "persona_prompt": "¡Hola! Has vuelto. ¿Qué le pasó a tu mochila?",
        "test_cases": {
            "grammar_error": "Yo fue al café ayer.",
            "fillers_repetition": "Eh... yo, yo creo que dejé la mochila aquí.",
            "self_correction": "Lo vi el martes — no, el jueves.",
            "incomplete_phrase": "El libro sobre la mesa está",
            "details_code_switch": "Miguel, mesa 14B, 17,50 euros, near the window.",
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
        "persona_prompt": "Hallo! Du bist zurück. Was ist mit deinem Rucksack passiert?",
        "test_cases": {
            "grammar_error": "Ich gehen gestern ins Café.",
            "fillers_repetition": "Ähm... ich, ich glaube, ich habe den Rucksack hier gelassen.",
            "self_correction": "Ich habe ihn am Dienstag gesehen — nein, am Donnerstag.",
            "incomplete_phrase": "Das Buch auf dem Tisch ist",
            "details_code_switch": "Michael, Tisch 14B, 17,50 Euro, cerca de la ventana.",
        },
    },
}


def get_language(locale):
    return LANGUAGE_CATALOG.get(locale)
