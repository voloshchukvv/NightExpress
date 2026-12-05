"""DAP framing: messages come in any pieces and go out with their Content-Length."""

from __future__ import annotations

import json

import pytest

from nightexpress.services.dap_client import DapFraming, DapProtocolError, response_error


def frame(message: dict) -> bytes:
    body = json.dumps(message).encode()
    return b"Content-Length: %d\r\n\r\n" % len(body) + body


def test_a_message_split_across_reads() -> None:
    data = frame({"seq": 1, "type": "event", "event": "initialized"})
    framing = DapFraming()
    assert framing.feed(data[:10]) == []
    assert framing.feed(data[10:-3]) == []
    assert framing.feed(data[-3:]) == [{"seq": 1, "type": "event", "event": "initialized"}]


def test_several_messages_in_one_read() -> None:
    data = frame({"seq": 1}) + frame({"seq": 2, "text": "Привіт"}) + frame({"seq": 3})[:5]
    framing = DapFraming()
    assert [m["seq"] for m in framing.feed(data)] == [1, 2]
    assert framing.feed(frame({"seq": 3})[5:]) == [{"seq": 3}]


def test_the_length_counts_bytes_not_characters() -> None:
    message = {"output": "Привіт, світ"}  # two bytes per Cyrillic letter
    assert DapFraming().feed(DapFraming.encode(message)) == [message]


def test_other_headers_and_any_case() -> None:
    body = b'{"seq": 7}'
    data = b"Content-Type: application/json\r\ncontent-length: %d\r\n\r\n" % len(body) + body
    assert DapFraming().feed(data) == [{"seq": 7}]


@pytest.mark.parametrize(
    "data",
    [
        b"Content-Length: 2\r\n\r\n{]",  # not JSON
        b"Content-Length: 2\r\n\r\n[]",  # not an object
        b"X-Other: 1\r\n\r\n{}",  # no length
        b"x" * 2000,  # no header at all
    ],
)
def test_garbage_is_an_error(data: bytes) -> None:
    with pytest.raises(DapProtocolError):
        DapFraming().feed(data)


def test_the_error_text_of_a_failed_response() -> None:
    response = {
        "success": False,
        "message": "cancelled",
        "body": {
            "error": {
                "format": "{response_message}",
                "variables": {"response_message": "No connected probes were found."},
            }
        },
    }
    assert response_error(response) == "No connected probes were found."
    assert response_error({"success": False, "message": "cancelled"}) == "cancelled"
