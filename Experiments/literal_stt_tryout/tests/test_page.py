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
        "grammar_error",
        "fillers_repetition",
        "self_correction",
        "incomplete_phrase",
        "details_code_switch",
    }:
        assert f'value="{case_id}"' in page
    assert 'id="language-catalog"' in page
    assert "The book on the table is" in page
    assert "Das Buch auf dem Tisch ist" in page
    assert 'id="record-button"' in page
    assert 'id="final-transcript"' in page
    assert 'id="provisional-transcript-row"' in page
    assert 'id="interim-transcript"' in page
    assert "Finalized browser transcript" in page
    assert "Provisional · may change" in page
    assert 'id="turn-results"' in page
    assert 'id="manual-reference"' in page
    assert 'id="summary-body"' in page
    assert "Blinded architecture comparison" in page
    assert "Save ratings and reveal" in page
    assert "Delete this session" in page
    assert "No transcript is guaranteed to be perfectly literal" in page
