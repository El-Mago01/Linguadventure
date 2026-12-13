import os
from pathlib import Path
import subprocess
import sys


def test_application_log_file_does_not_depend_on_working_directory(tmp_path):
    project_root = Path(__file__).resolve().parents[2]
    configured_log = tmp_path / "configured" / "linguadventure.log"
    configured_log.parent.mkdir()
    environment = os.environ.copy()
    environment.update({
        "PYTHONPATH": str(project_root),
        "FLASK_SECRET_KEY": "logging-test-secret",
        "LINGUADVENTURE_LOG_FILE": str(configured_log),
    })

    completed = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import logging; import src.app; "
                "logging.getLogger('logging-test').warning('configured-log-marker'); "
                "logging.shutdown()"
            ),
        ],
        cwd=tmp_path,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr
    assert configured_log.exists()
    assert "configured-log-marker" in configured_log.read_text()
    assert not (tmp_path / "app.log").exists()
