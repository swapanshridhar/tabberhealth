"""Speech to text, by talking to a Wyoming server (faster-whisper) on the household's own network.

Wyoming is Home Assistant's protocol: newline-delimited JSON headers, each
optionally followed by a JSON data frame and a binary payload. It is not HTTP,
so this is a small client rather than a request.

Copied from TabberBaby (tabberbaby/backend/tabberbaby/wyoming.py, same author)
and adapted: the address comes from TABBERHEALTH_STT_URL, and the time allowed
for an answer grows with the length of the recording, as a visit can last an
hour where a TabberBaby note lasts seconds.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from urllib.parse import urlsplit

# Wyoming carries raw PCM. These are what Home Assistant's own pipeline sends, and what faster-whisper expects.
RATE = 16000
WIDTH = 2  # bytes per sample, i.e. 16-bit
CHANNELS = 1
CHUNK_SAMPLES = 1024
DEFAULT_PORT = 10300


class WyomingError(RuntimeError):
    pass


@dataclass(frozen=True)
class Transcript:
    text: str


def parse_url(url: str) -> tuple[str, int] | None:
    """tcp://host:10300, or just host:10300 or host. None when there's nothing usable."""
    url = (url or "").strip()
    if not url:
        return None
    if "://" not in url:
        url = "tcp://" + url
    try:
        parts = urlsplit(url)
        port = parts.port or DEFAULT_PORT
    except ValueError:
        return None
    if parts.scheme != "tcp" or not parts.hostname:
        return None
    return parts.hostname, port


async def _send(writer: asyncio.StreamWriter, type_: str, data: dict | None = None, payload: bytes | None = None) -> None:
    header: dict = {"type": type_}
    if data is not None:
        header["data"] = data
    if payload is not None:
        header["payload_length"] = len(payload)
    writer.write(json.dumps(header).encode() + b"\n")
    if payload is not None:
        writer.write(payload)
    await writer.drain()


async def _read_event(reader: asyncio.StreamReader) -> tuple[str, dict]:
    """Read one event: a header line, then optionally a data frame, then a payload.

    The data is not always inline in the header. Wyoming may instead set
    `data_length` and send the JSON as its own frame straight after, which is
    exactly what faster-whisper does for a transcript. Reading only the header
    gives an event with the right type and no text, so a transcription comes
    back empty while looking like it worked. Both frames have to be consumed
    anyway, or the next header starts mid-stream.
    """
    line = await reader.readline()
    if not line:
        raise WyomingError("The speech-to-text server closed the connection")
    try:
        header = json.loads(line)
    except json.JSONDecodeError as exc:
        raise WyomingError(f"The speech-to-text server sent something that isn't Wyoming: {line[:80]!r}") from exc
    data = header.get("data") or {}

    data_length = header.get("data_length")
    if data_length:
        raw = await reader.readexactly(data_length)
        try:
            data = json.loads(raw) or {}
        except json.JSONDecodeError as exc:
            raise WyomingError(f"The speech-to-text server sent data that is not JSON: {raw[:80]!r}") from exc

    payload_length = header.get("payload_length")
    if payload_length:
        await reader.readexactly(payload_length)

    return header.get("type", ""), data


def answer_timeout(pcm_bytes: int) -> float:
    """How long to wait for the words: two minutes, plus as long again as the recording lasts, for a server
    that may be busy with someone else or running on a CPU."""
    return 120.0 + pcm_bytes / (RATE * WIDTH * CHANNELS)


async def transcribe(pcm: bytes, host: str, port: int = DEFAULT_PORT, timeout: float | None = None,
                     language: str | None = "en") -> Transcript:
    """Send 16-bit 16 kHz mono PCM, get the words back. The caller converts the audio to that first (visit_audio.py)."""
    try:
        reader, writer = await asyncio.wait_for(asyncio.open_connection(host, port), timeout=10)
    except (TimeoutError, OSError) as exc:
        raise WyomingError(f"Can't reach the speech-to-text server at {host}:{port}: {exc}") from exc

    try:
        audio = {"rate": RATE, "width": WIDTH, "channels": CHANNELS}
        await _send(writer, "transcribe", {"language": language} if language else {})
        await _send(writer, "audio-start", {**audio, "timestamp": 0})
        step = CHUNK_SAMPLES * WIDTH
        for i in range(0, len(pcm), step):
            await _send(writer, "audio-chunk", audio, pcm[i : i + step])
        await _send(writer, "audio-stop", {"timestamp": len(pcm) // (RATE * WIDTH)})

        async def wait_for_transcript() -> str:
            while True:
                type_, data = await _read_event(reader)
                if type_ == "transcript":
                    return (data.get("text") or "").strip()
                if type_ == "error":
                    raise WyomingError(data.get("text", "The speech-to-text server reported an error"))

        try:
            return Transcript(await asyncio.wait_for(wait_for_transcript(), timeout=timeout or answer_timeout(len(pcm))))
        except TimeoutError as exc:
            raise WyomingError("The speech-to-text server took too long to answer") from exc
    except (OSError, asyncio.IncompleteReadError) as exc:
        raise WyomingError(f"The connection to the speech-to-text server broke: {exc}") from exc
    finally:
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass


async def available(host: str, port: int = DEFAULT_PORT) -> bool:
    """Whether the server answers at all."""
    try:
        reader, writer = await asyncio.wait_for(asyncio.open_connection(host, port), timeout=2)
    except (TimeoutError, OSError):
        return False
    try:
        await _send(writer, "describe")
        type_, _ = await asyncio.wait_for(_read_event(reader), timeout=3)
        return type_ == "info"
    except (TimeoutError, WyomingError, json.JSONDecodeError, OSError, asyncio.IncompleteReadError):
        return False
    finally:
        writer.close()
