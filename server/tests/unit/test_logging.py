import json

from app.core.logging import get_logger, setup_logging


def test_logs_are_valid_json(capsys):
    setup_logging()
    log = get_logger("test")
    log.info("test_message", key="value")
    captured = capsys.readouterr()
    line = json.loads(captured.out.strip())
    assert line["event"] == "test_message"
    assert line["key"] == "value"
    assert "timestamp" in line
    assert "level" in line
