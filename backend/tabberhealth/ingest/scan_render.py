"""Turning one picture in a scan file into numbers the viewer can draw.

Decoders are native code handed a stranger's file, and a family's CD is the first place an odd one
turns up. So they run in small helper processes, not in the web app: a helper that crashes, runs out
of its memory or hangs costs that one picture, and the app, whose exit stops the container, doesn't
notice. The server may have 4 GB of RAM in all, shared with the database, the web app and the worker,
so by default there is one helper with a 1 GB ceiling (TABBERHEALTH_SCAN_DECODERS and
TABBERHEALTH_SCAN_DECODER_MEMORY_MB change that), and it leaves after five idle minutes. Only the frame
asked for is read and decoded, never a whole clip: see _render.

This code hands pixels to a browser. It imports nothing from ..ai, and nothing from ..ai imports it.
What's sent is numbers: nothing printed in the file except how to draw it.
"""

from __future__ import annotations

import gzip
import json
import os
import select
import struct
import subprocess
import sys
import threading
from pathlib import Path

IDLE_SECONDS = 300
TIMEOUT_SECONDS = 45.0
QUEUE_SECONDS = 25.0
FRAME_SHARE = 6  # one frame may be at most this fraction of a helper's memory: decoding, scaling and gzip each hold a copy

MESSAGES = {
    "unsupported": "This image is stored in a way TabberHealth can’t open. The other images still can.",
    "too_big": "This image is too large for TabberHealth to open. The other images still can.",
    "broken": "This image can’t be opened: the file looks damaged. The other images still can.",
    "clip": "This clip is too large to show here. The other images still open.",
}


class CantOpen(Exception):
    """The plain reason is str(e)."""

    def __init__(self, code: str):
        super().__init__(MESSAGES.get(code, MESSAGES["broken"]))
        self.code = code


class Busy(Exception):
    pass


# ---------------------------------------------------------------- in the web app


def memory_bytes() -> int:
    from ..config import get_settings

    return max(256, get_settings().scan_decoder_memory_mb) << 20


class _Helper:
    def __init__(self) -> None:
        env = {k: v for k, v in os.environ.items() if k in ("PATH", "PYTHONPATH", "VIRTUAL_ENV", "HOME", "LANG", "TMPDIR")}
        # Threads would each reserve memory, and there's one picture at a time here.
        env.update(OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", MKL_NUM_THREADS="1")
        self.proc = subprocess.Popen([sys.executable, "-m", "tabberhealth.ingest.scan_render", str(memory_bytes())], stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env)

    def alive(self) -> bool:
        return self.proc.poll() is None

    def kill(self) -> None:
        self.proc.kill()
        self.proc.wait()
        for f in (self.proc.stdin, self.proc.stdout):
            try:
                f.close()
            except OSError:
                pass

    def ask(self, request: dict, timeout: float) -> tuple[int, bytes]:
        timer = threading.Timer(timeout, self.proc.kill)
        timer.start()
        try:
            msg = json.dumps(request).encode()
            self.proc.stdin.write(struct.pack("<I", len(msg)) + msg)
            self.proc.stdin.flush()
            head = _read_exactly(self.proc.stdout, 9)
            status, size = struct.unpack("<BQ", head)
            return status, _read_exactly(self.proc.stdout, size)
        finally:
            timer.cancel()


def _read_exactly(f, n: int) -> bytes:
    data = f.read(n)
    if data is None or len(data) != n:
        raise EOFError
    return data


_slot_lock = threading.Lock()
_slot_sem: threading.BoundedSemaphore | None = None
_idle: list[_Helper] = []
_idle_lock = threading.Lock()


def _slots() -> threading.BoundedSemaphore:
    global _slot_sem
    with _slot_lock:
        if _slot_sem is None:
            from ..config import get_settings

            _slot_sem = threading.BoundedSemaphore(max(1, get_settings().scan_decoders))
        return _slot_sem


def frame(path: Path, index: int, max_edge: int) -> bytes:
    """A gzip of what the viewer draws (see web/src/pages/imaging/frames.ts), or CantOpen, or Busy."""
    slots = _slots()
    if not slots.acquire(timeout=QUEUE_SECONDS):
        raise Busy
    try:
        request = {"path": str(path), "frame": index, "max": max_edge}
        for attempt in (1, 2):
            with _idle_lock:
                while _idle and not _idle[-1].alive():
                    _idle.pop().kill()
                h = _idle.pop() if _idle else None
            reused = h is not None
            h = h or _Helper()
            try:
                status, body = h.ask(request, TIMEOUT_SECONDS)
            except (EOFError, OSError, ValueError, struct.error):
                h.kill()
                if reused and attempt == 1:
                    continue  # it may just have left for being idle
                raise CantOpen("broken") from None  # it crashed, ran out of memory or took too long
            with _idle_lock:
                _idle.append(h)
            if status:
                raise CantOpen(body.decode())
            return body
        raise CantOpen("broken")
    finally:
        slots.release()


# ---------------------------------------------------------------- in the helper


def _number(v, default: float | None = None) -> float | None:
    try:
        v = float(v)
    except (TypeError, ValueError):
        return default
    return v if v == v and abs(v) != float("inf") else default


def _numbers(v) -> list[float]:
    if v is None:
        return []
    try:
        items = list(v) if not isinstance(v, str | bytes) and hasattr(v, "__iter__") else [v]
    except TypeError:
        return []
    return [n for n in (_number(x) for x in items) if n is not None]


def _per_frame(ds, index: int, group: str, name: str):
    """Newer multi-frame files keep this in functional groups, per frame or shared by all of them."""
    v = ds.get(name)
    if v is not None:
        return v
    per = ds.get("PerFrameFunctionalGroupsSequence")
    places = [per[index]] if per and index < len(per) else []
    places += list(ds.get("SharedFunctionalGroupsSequence") or [])[:1]
    for place in places:
        g = place.get(group)
        if g and g[0].get(name) is not None:
            return g[0].get(name)
    return None


def _aspect(ds, index: int) -> float:
    spacing = _numbers(_per_frame(ds, index, "PixelMeasuresSequence", "PixelSpacing")) or _numbers(ds.get("ImagerPixelSpacing"))
    if len(spacing) == 2 and spacing[0] > 0 and spacing[1] > 0:
        return min(5.0, max(0.2, spacing[0] / spacing[1]))
    ratio = _numbers(ds.get("PixelAspectRatio"))
    if len(ratio) == 2 and ratio[0] > 0 and ratio[1] > 0:
        return min(5.0, max(0.2, ratio[0] / ratio[1]))
    return 1.0


def _frame_ms(ds) -> float | None:
    ms = _number(ds.get("FrameTime"))
    if not ms:
        fps = _number(ds.get("CineRate")) or _number(ds.get("RecommendedDisplayFrameRate"))
        ms = 1000.0 / fps if fps and fps > 0 else None
    return min(1000.0, max(10.0, ms)) if ms else None


def _shrink(arr, f: int):
    """The mean of each f x f block: a big X-ray on a small screen, without losing thin lines to skipping."""
    import numpy as np

    h, w = arr.shape[0] // f, arr.shape[1] // f
    if not h or not w:
        return arr
    cut = arr[: h * f, : w * f]
    shape = (h, f, w, f, arr.shape[2]) if arr.ndim == 3 else (h, f, w, f)
    total = cut.reshape(shape).sum(axis=(1, 3), dtype=np.int64)  # only the smaller result is held, not a float copy of the frame
    return np.rint(total / (f * f)).astype(arr.dtype)


def _one_block_clip(path: str, ds) -> bool:
    """A compressed clip stored as one block, with no table of where its frames start. pydicom can't take a single
    frame out of that: only the whole clip at once, which is what must never happen here."""
    import pydicom
    from pydicom.encaps import parse_basic_offsets, parse_fragments

    if ds.get("ExtendedOffsetTable") is not None:
        return False
    full = pydicom.dcmread(path, defer_size=256, specific_tags=[0x7FE00010])
    raw = full.get_item("PixelData")
    if raw is None or raw.file_tell is None:
        return False
    with open(path, "rb") as f:
        f.seek(raw.file_tell)  # where the value starts
        if len(parse_basic_offsets(f)) >= int(ds.get("NumberOfFrames") or 1):
            return False  # a table of where each frame starts: pydicom reads just that frame
        count, _ = parse_fragments(f)
    return count == 1


def _render(path: str, index: int, max_edge: int, memory: int | None = None) -> bytes:
    import numpy as np
    import pydicom
    from pydicom.pixels import apply_color_lut, pixel_array

    pydicom.config.settings.reading_validation_mode = pydicom.config.IGNORE
    ds = pydicom.dcmread(path, stop_before_pixels=True)
    rows, cols = int(ds.Rows), int(ds.Columns)
    samples = int(ds.get("SamplesPerPixel", 1))
    allocated = int(ds.BitsAllocated)
    if rows <= 0 or cols <= 0 or samples not in (1, 3) or allocated not in (1, 8, 16, 32, 64):
        raise CantOpen("broken")
    memory = memory or memory_bytes()
    if rows * cols * samples * max(allocated, 8) // 8 > memory // FRAME_SHARE:
        raise CantOpen("too_big")
    frames = int(ds.get("NumberOfFrames") or 1)
    if not 0 <= index < frames:
        raise CantOpen("broken")
    if frames > 1 and ds.file_meta.TransferSyntaxUID.is_encapsulated and _one_block_clip(path, ds):
        raise CantOpen("clip")

    # Only this frame is read from the file and decoded, for every kind pydicom decodes: uncompressed, by seeking
    # to it; compressed, through the offset tables, or one fragment per frame, or reading fragments one frame at a
    # time up to the frame's end marker. Colour comes back as RGB.
    try:
        arr = pixel_array(path, index=index)
    except MemoryError:
        raise CantOpen("clip" if frames > 1 else "too_big") from None
    photometric = str(ds.get("PhotometricInterpretation", ""))
    if photometric == "PALETTE COLOR":
        arr = apply_color_lut(arr, ds)
    if arr.shape[:2] != (rows, cols) or arr.ndim not in (2, 3):
        raise CantOpen("broken")

    meta: dict = {"orig_rows": rows, "orig_cols": cols, "aspect": _aspect(ds, index), "frame_ms": _frame_ms(ds)}
    if arr.ndim == 3:
        if arr.dtype.itemsize > 1:  # a palette, or colour in 16 bits: the viewer draws 8
            arr = (arr >> (8 * arr.dtype.itemsize - 8)).astype("u1")
        arr = arr.astype("u1")
        kind, slope, intercept, windows, auto = "rgb8", 1.0, 0.0, [], [128.0, 256.0]
        invert = False
    else:
        stored = int(ds.get("BitsStored", allocated))
        if 0 < stored < arr.dtype.itemsize * 8 and allocated > 1:
            # The bits above BitsStored can hold old overlays. This drops them, and sign-extends signed pixels.
            shift = arr.dtype.itemsize * 8 - stored
            arr = (arr << shift) >> shift
        slope = _number(_per_frame(ds, index, "PixelValueTransformationSequence", "RescaleSlope"), 1.0) or 1.0
        intercept = _number(_per_frame(ds, index, "PixelValueTransformationSequence", "RescaleIntercept"), 0.0) or 0.0
        if arr.dtype.itemsize > 2 or arr.dtype.kind == "f":  # the viewer's table covers 16 bits: squeeze, keeping real values right
            lo, hi = float(arr.min()), float(arr.max())
            span = (hi - lo) or 1.0
            arr = np.rint((arr.astype("f8") - lo) * 65535.0 / span).astype("<u2")
            intercept += slope * lo
            slope *= span / 65535.0
        centres = _numbers(_per_frame(ds, index, "FrameVOILUTSequence", "WindowCenter"))
        widths = _numbers(_per_frame(ds, index, "FrameVOILUTSequence", "WindowWidth"))
        # A sigmoid window is drawn as a straight one: close enough to look at, and the sliders are there.
        windows = [[c, w] for c, w in zip(centres, widths, strict=False) if w > 0][:3]
        sample = arr[:: max(1, rows // 256), :: max(1, cols // 256)]
        lo, hi = np.percentile(sample, [0.5, 99.5])
        lo, hi = float(lo) * slope + intercept, float(hi) * slope + intercept
        auto = [(lo + hi) / 2, max(hi - lo, abs(slope))]
        invert = photometric == "MONOCHROME1"
        if arr.dtype.kind == "i" and arr.dtype.itemsize == 1:
            arr = arr.astype("i2")
        kind = {("i", 2): "int16", ("u", 2): "uint16"}.get((arr.dtype.kind, arr.dtype.itemsize), "uint8")

    f = max(1, -(-max(rows, cols) // max(1, max_edge)))
    if f > 1:
        arr = _shrink(arr, f)
    meta.update(rows=int(arr.shape[0]), cols=int(arr.shape[1]), kind=kind, slope=slope, intercept=intercept, windows=windows, auto=auto,
                invert=invert, shrunk=f > 1)
    pixels = arr.astype({"int16": "<i2", "uint16": "<u2", "uint8": "u1", "rgb8": "u1"}[kind]).tobytes()
    head = json.dumps(meta).encode()
    head += b" " * (-(len(head) + 8) % 8)  # so the pixels start where a typed array can read them
    return gzip.compress(struct.pack("<II", len(head), 0) + head + pixels, compresslevel=1)


def _serve(memory: int) -> None:
    """Asked over stdin; answers on a private copy of stdout, so a library's print can't get in the way."""
    try:
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (memory, memory))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))  # a crash leaves no copy of a scan behind
    except (ImportError, ValueError, OSError):
        pass  # not every system has these limits. Linux, where this ships, does
    out = os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)
    stdin = sys.stdin.buffer
    while True:
        ready, _, _ = select.select([stdin], [], [], IDLE_SECONDS)
        if not ready:
            return
        head = stdin.read(4)
        if len(head) != 4:
            return
        req = json.loads(stdin.read(struct.unpack("<I", head)[0]))
        try:
            status, body = 0, _render(req["path"], req["frame"], req["max"], memory)
        except CantOpen as e:
            status, body = 1, e.code.encode()
        except (NotImplementedError, RuntimeError) as e:
            # No decoder for this kind of file, whichever way pydicom says it.
            status, body = 1, b"unsupported" if "decod" in str(e).lower() or "plugin" in str(e).lower() else b"broken"
        except MemoryError:
            status, body = 1, b"too_big"  # outside the decoder: scaling or packing
        except Exception:  # noqa: BLE001 - a stranger's file can fail any way at all; it costs this one picture
            status, body = 1, b"broken"
        out.write(struct.pack("<BQ", status, len(body)) + body)
        out.flush()


if __name__ == "__main__":
    _serve(int(sys.argv[1]) if len(sys.argv) > 1 else 1 << 30)
