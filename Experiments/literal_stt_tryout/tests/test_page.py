from app import create_app


SUPPORTED_LOCALES = {
    "pl-PL",
    "pt-PT",
    "pt-BR",
    "it-IT",
    "en-US",
    "nl-NL",
    "es-ES",
    "de-DE",
}


def test_home_page_exposes_the_comparison_workflow(tmp_path):
    app = create_app({"TESTING": True, "RECORDINGS_ROOT": tmp_path})

    response = app.test_client().get("/")

    assert response.status_code == 200
    page = response.get_data(as_text=True)
    assert "Literal STT Lab" in page
    assert 'id="language"' in page
    for locale in SUPPORTED_LOCALES:
        assert f'value="{locale}"' in page
    assert 'id="test-case"' in page
    for case_id in {
        "correct_baseline",
        "grammar_error",
        "wrong_word",
        "pronunciation",
    }:
        assert f'value="{case_id}"' in page
    assert 'id="language-catalog"' in page
    assert "Where is the hotel?" in page
    assert "Ich suche die Kirche." in page
    assert "Multilingual response comparison" in page
    assert "Neutral conversation" in page
    assert "Local conversation partner" in page
    for adventure_term in (
        "Lost in Lisbon",
        "Miguel",
        "Café conversation",
        "Rossio",
        "mochila",
        "backpack",
    ):
        assert adventure_term not in page
    assert 'id="record-button"' in page
    assert 'id="final-transcript"' in page
    assert 'id="provisional-transcript-row"' in page
    assert 'id="interim-transcript"' in page
    assert "Finalized browser transcript" in page
    assert "Provisional · may change" in page
    assert 'id="turn-results"' in page
    assert 'id="manual-reference"' in page
    assert 'id="summary-body"' in page
    assert "Transcription baselines" in page
    assert "Browser STT Baseline" in page
    assert "Local Whisper Transcript" in page
    assert "Audio-Model Literal Transcript" in page
    assert "Direct Audio Learner Transcript" in page
    assert "Not available" in page
    assert "Browser STT ran live before submission" in page
    assert "Response-path comparison" in page
    assert "Local Whisper Response Path" in page
    assert "Browser Transcript Response Path" in page
    assert "Audio-Model Transcript Response Path" in page
    assert "Direct Audio Response Path" in page
    assert "Mistake tolerance" in page
    assert "TTS copy WER" in page
    assert "Latency comparison" in page
    assert "Browser round trip" in page
    assert "Median server ms" in page
    assert "Median browser ms" in page
    assert "Available after" in page
    for pipeline in (
        "local_whisper_chain",
        "audio_transcript_chain",
        "direct_native",
    ):
        assert f"latency-row-{pipeline}" in page
    assert "Save pipeline ratings" in page
    assert "Save ratings and reveal" not in page
    assert "Delete this session" in page
    assert 'id="saved-sessions"' in page
    assert 'id="reset-all-sessions"' in page
    assert "Reset all measurements" in page
    assert "No transcript is guaranteed to be perfectly literal" in page
