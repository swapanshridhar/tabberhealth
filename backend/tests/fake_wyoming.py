"""A stand-in for a Wyoming speech-to-text server (faster-whisper), on 127.0.0.1, for tests. Nothing leaves the machine.

It answers as faster-whisper does: the transcript's data in its own frame after the header. It keeps the audio it
was sent, and counts how many transcriptions it had at once, so a test can say the app sent one at a time."""

from __future__ import annotations

import json
import socketserver
import threading
import time


class FakeWyoming:
    def __init__(self, words: str = "Come back in three months for a repeat cholesterol test.", delay: float = 0.0):
        self.words = words
        self.delay = delay
        self.audio: list[dict] = []  # each transcription: {"format": ..., "pcm": bytes, "language": ...}
        self.active = 0
        self.most_at_once = 0
        self.connections = 0
        self._lock = threading.Lock()
        fake = self

        class Handler(socketserver.StreamRequestHandler):
            def handle(self) -> None:
                with fake._lock:
                    fake.connections += 1
                got: dict = {"pcm": b"", "format": None, "language": None}
                while True:
                    line = self.rfile.readline()
                    if not line:
                        return
                    header = json.loads(line)
                    data = header.get("data") or {}
                    if header.get("data_length"):
                        data = json.loads(self.rfile.read(header["data_length"]))
                    payload = self.rfile.read(header["payload_length"]) if header.get("payload_length") else b""
                    kind = header.get("type")
                    if kind == "describe":
                        self._send({"type": "info"}, {"asr": [{"name": "faster-whisper"}]})
                    elif kind == "transcribe":
                        got["language"] = data.get("language")
                    elif kind == "audio-start":
                        with fake._lock:
                            fake.active += 1
                            fake.most_at_once = max(fake.most_at_once, fake.active)
                        got["format"] = {k: data.get(k) for k in ("rate", "width", "channels")}
                    elif kind == "audio-chunk":
                        got["pcm"] += payload
                    elif kind == "audio-stop":
                        time.sleep(fake.delay)
                        with fake._lock:
                            fake.active -= 1
                            fake.audio.append(dict(got))
                        self._send({"type": "transcript", "version": "1.10.2"}, {"text": fake.words})
                        return

            def _send(self, header: dict, data: dict) -> None:
                body = json.dumps(data).encode()
                self.wfile.write(json.dumps({**header, "data_length": len(body)}).encode() + b"\n" + body)
                self.wfile.flush()

        class Server(socketserver.ThreadingTCPServer):
            allow_reuse_address = True
            daemon_threads = True

        self.server = Server(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    @property
    def url(self) -> str:
        return f"tcp://127.0.0.1:{self.port}"

    def __enter__(self) -> FakeWyoming:
        self.thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self.server.shutdown()
        self.server.server_close()
