"""Regression coverage for gateway watcher completion output."""

import json
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from gateway.run_notifications import GatewayNotificationsMixin
from agent.completion_notices.rendering import format_process_notification


def completion(output, limit=0):
    session = SimpleNamespace(command="delivery-runner", output_buffer=output, exit_code=0,
                              completion_output_chars=limit, task_id="test")
    return GatewayNotificationsMixin._build_process_completion_event({}, session, "proc_test")


@pytest.mark.parametrize("reply", ["short answer", "a" * 5000, "line\n" * 600, "é" * 2000],
                         ids=["short", "long", "multiline", "unicode"])
def test_bot_json_reply_survives_as_valid_json(reply):
    payload = {"outcome": "@chief answered.", "reply": reply}
    event = completion(json.dumps(payload) + "\n", 18000)
    assert json.loads(event["output"]) == payload
    assert not event.get("output_cut")


def test_fanout_replies_keep_attribution():
    payload = {"outcome": "both answered", "replies": [
        {"to": "@one", "reply": "a" * 4000},
        {"to": "@two", "reply": "b" * 5000},
    ]}
    event = completion(json.dumps(payload) + "\n", 36000)
    assert json.loads(event["output"]) == payload


def test_oversize_reply_explicitly_points_to_full_process_log():
    event = completion(json.dumps({"reply": "a" * 20000}) + "\n", 18000)
    message = format_process_notification(event)
    assert message is not None
    assert event["output_cut"] > 0
    assert len(event["output"]) == 18000
    assert 'process(action="log", session_id="proc_test")' in message


def test_generic_one_long_line_with_final_newline_keeps_tail():
    event = completion("x" * 3000 + "\n")
    assert "x" * 1900 in event["output"]
    assert "showing last 0 chars" not in event["output"]


def test_generic_multiline_snaps_to_next_whole_line():
    event = completion("x" * 1500 + "\n" + "y" * 800 + "\nfinal line\n")
    assert "showing last 0 chars" not in event["output"]
    assert event["output"].endswith("y" * 800 + "\nfinal line\n")
    assert "x" not in event["output"]
    assert len(event["output"]) <= 2100


def test_redaction_still_applies_to_long_reply():
    with patch("gateway.run._redact_gateway_user_facing_secrets", side_effect=lambda s: s.replace("secret-token", "[REDACTED]")):
        event = completion(json.dumps({"reply": "a" * 4000 + "secret-token"}) + "\n", 18000)
    assert "secret-token" not in event["output"]
    assert "[REDACTED]" in event["output"]
