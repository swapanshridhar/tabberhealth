"""Reading Wyoming frames, and a whole transcription against a stand-in server.

The frame tests come from TabberBaby (tabberbaby/backend/tests/test_wyoming.py, same author), where they were
written after a bug that looked exactly like success: every transcription came back with the right event type
and no words, so anything checking only for errors would have called it working.
"""

import asyncio
import json

import pytest
from fake_wyoming import FakeWyoming

from tabberhealth import wyoming


class FakeReader:
    """Enough of asyncio.StreamReader to replay a recorded exchange."""

    def __init__(self, data: bytes):
        self._buf = data

    async def readline(self) -> bytes:
        i = self._buf.find(b"\n")
        if i < 0:
            line, self._buf = self._buf, b""
            return line
        line, self._buf = self._buf[: i + 1], self._buf[i + 1 :]
        return line

    async def readexactly(self, n: int) -> bytes:
        if len(self._buf) < n:
            raise asyncio.IncompleteReadError(self._buf, n)
        out, self._buf = self._buf[:n], self._buf[n:]
        return out


def frame(header: dict, data: dict | None = None, payload: bytes = b"") -> bytes:
    """Build a frame the way faster-whisper does: data in its own chunk."""
    body = json.dumps(data).encode() if data is not None else b""
    if body:
        header["data_length"] = len(body)
    if payload:
        header["payload_length"] = len(payload)
    return json.dumps(header).encode() + b"\n" + body + payload


async def read(data: bytes):
    return await wyoming._read_event(FakeReader(data))


def test_data_sent_as_its_own_frame_is_read():
    """faster-whisper sets data_length rather than inlining. Reading only the header gave an empty transcript."""
    raw = frame({"type": "transcript", "version": "1.10.2"}, {"text": "come back in three months"})
    assert asyncio.run(read(raw)) == ("transcript", {"text": "come back in three months"})


def test_data_inlined_in_the_header_still_works():
    raw = json.dumps({"type": "transcript", "data": {"text": "hello"}}).encode() + b"\n"
    assert asyncio.run(read(raw)) == ("transcript", {"text": "hello"})


def test_a_payload_is_consumed_so_the_next_frame_starts_clean():
    raw = frame({"type": "audio-chunk"}, {"rate": 16000}, b"\x00\x01" * 32)
    raw += frame({"type": "transcript"}, {"text": "second"})
    reader = FakeReader(raw)

    async def both():
        return await wyoming._read_event(reader), await wyoming._read_event(reader)

    first, second = asyncio.run(both())
    assert first[0] == "audio-chunk"
    assert second == ("transcript", {"text": "second"})


def test_a_closed_connection_is_an_error_not_an_empty_transcript():
    with pytest.raises(wyoming.WyomingError):
        asyncio.run(read(b""))


def test_data_that_is_not_json_is_reported():
    raw = json.dumps({"type": "transcript", "data_length": 5}).encode() + b"\n" + b"notjs"
    with pytest.raises(wyoming.WyomingError):
        asyncio.run(read(raw))


def test_an_event_with_no_data_is_fine():
    assert asyncio.run(read(frame({"type": "audio-stop"}))) == ("audio-stop", {})


def test_the_audio_format_is_what_whisper_expects():
    """16 kHz, 16-bit, mono. The job converts to exactly this, so a change here silently breaks every recording."""
    assert (wyoming.RATE, wyoming.WIDTH, wyoming.CHANNELS) == (16000, 2, 1)


@pytest.mark.parametrize(("url", "expected"), [
    ("tcp://whisper.lan:10300", ("whisper.lan", 10300)),
    ("tcp://192.168.1.20:10555", ("192.168.1.20", 10555)),
    ("whisper:10300", ("whisper", 10300)),
    ("whisper", ("whisper", 10300)),
    ("  tcp://whisper  ", ("whisper", 10300)),
    ("", None),
    ("http://whisper:10300", None),
    ("tcp://:10300", None),
    ("tcp://whisper:notaport", None),
])
def test_the_address_is_read(url, expected):
    assert wyoming.parse_url(url) == expected


def test_a_whole_transcription_against_a_stand_in():
    pcm = b"\x01\x00" * wyoming.RATE * 2  # two seconds
    with FakeWyoming(words=" Take it with food. ") as fake:
        got = asyncio.run(wyoming.transcribe(pcm, "127.0.0.1", fake.port))
        assert got.text == "Take it with food."
        assert fake.audio[0]["pcm"] == pcm
        assert fake.audio[0]["format"] == {"rate": 16000, "width": 2, "channels": 1}
        assert asyncio.run(wyoming.available("127.0.0.1", fake.port)) is True


def test_a_server_that_isnt_there_is_an_error():
    with FakeWyoming() as fake:
        port = fake.port
    with pytest.raises(wyoming.WyomingError):
        asyncio.run(wyoming.transcribe(b"\x00\x00" * 100, "127.0.0.1", port))
    assert asyncio.run(wyoming.available("127.0.0.1", port)) is False
