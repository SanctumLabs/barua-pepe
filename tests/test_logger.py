import json
import os
import subprocess
import sys

from app.logger import configure_log_sink


def test_unset_environment_uses_development_file_sink(monkeypatch):
    monkeypatch.delenv("ENV", raising=False)

    assert configure_log_sink("info") == "logs/info.log"


def test_non_development_environment_uses_stdout(monkeypatch):
    monkeypatch.setenv("ENV", "production")

    assert configure_log_sink("info") is sys.stdout


def test_production_logs_are_one_json_record_per_call_on_stdout():
    script = (
        "from app.logger import log\n"
        "log.info('hello', request_id='abc')\n"
        "log.error('boom')\n"
        "log.complete()\n"
    )
    env = {**os.environ, "ENV": "production", "SENTRY_ENABLED": "False"}
    result = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        env=env,
        check=True,
    )

    records = [json.loads(line) for line in result.stdout.splitlines() if line]
    assert [r["record"]["message"] for r in records] == ["hello", "boom"]
    assert records[0]["record"]["extra"]["request_id"] == "abc"
    assert "Logging error" not in result.stderr
