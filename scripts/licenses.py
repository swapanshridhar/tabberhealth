"""The licences of everything TabberHealth ships, and a check that they can all be
combined with TabberHealth's AGPL-3.0.

    cd backend && uv run python ../scripts/licenses.py           # writes web/public/licenses.txt
    cd backend && uv run python ../scripts/licenses.py --check python
    python3 scripts/licenses.py --check web                      # after npm ci in web/

The file is served at /licenses.txt and linked from Settings -> About. CI
fails when a dependency changes without the file being regenerated, or when a
licence isn't on the list of ones known to combine with the AGPL-3.0. Reads
only what is installed: nothing is downloaded.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "web" / "public" / "licenses.txt"

# Licences that can be combined with AGPL-3.0 code (permissive, weak copyleft,
# or GPL "or later"). Anything else fails the check until someone looks at it.
ALLOWED = {
    "0BSD", "AGPL-3.0-only", "AGPL-3.0-or-later", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "CC0-1.0", "GPL-2.0-or-later",
    "GPL-3.0-only", "GPL-3.0-or-later", "HPND", "ISC", "LGPL-2.1-or-later", "LGPL-3.0-only", "LGPL-3.0-or-later", "MIT", "MIT-0",
    "MIT-CMU", "MPL-2.0", "OFL-1.1", "PSF-2.0", "PostgreSQL", "Unlicense", "Zlib",
}

# Where the package metadata doesn't say clearly; each checked by reading the
# licence files the package installs.
OVERRIDES = {
    "itsdangerous": "BSD-3-Clause",
    "pyrage": "MIT",
    "reportlab": "BSD-3-Clause",
    "uvloop": "MIT OR Apache-2.0",
    "pypdfium2": "BSD-3-Clause AND Apache-2.0",  # bundled PDFium and its parts: permissive, listed in the wheel
    # The binary wheel bundles libheif and libde265 (LGPL-3.0) and x265 (GPL-2.0 or later), for iPhone photos.
    "pillow-heif": "BSD-3-Clause AND LGPL-3.0-only AND GPL-2.0-or-later",
    # Its LICENSE is the GPL version 3 for the wrapper and for libjpeg; the extra classifier is upstream's offer of other terms.
    "pylibjpeg-libjpeg": "GPL-3.0-only",
}

CLASSIFIERS = {
    "MIT License": "MIT", "BSD License": "BSD-3-Clause", "Apache Software License": "Apache-2.0",
    "Mozilla Public License 2.0 (MPL 2.0)": "MPL-2.0", "The Unlicense (Unlicense)": "Unlicense", "ISC License (ISCL)": "ISC",
}

# Not Python or npm packages, but in the Docker image.
SYSTEM = [
    ("PostgreSQL", "17", "PostgreSQL"),
    ("Tesseract OCR", "5", "Apache-2.0"),
    ("tini", "", "MIT"),
    ("Python", "3.12", "PSF-2.0"),
]
SYSTEM_NOTE = "The image is built on Debian, whose packages are free software under their own licences (see /usr/share/doc in the image)."


def spdx(name: str, md) -> str:
    if name in OVERRIDES:
        return OVERRIDES[name]
    if md.get("License-Expression"):
        return md["License-Expression"]
    lic = (md.get("License") or "").strip()
    if lic and "\n" not in lic and len(lic) < 40:
        return CLASSIFIERS.get(lic, "MIT" if lic == "MIT License" else lic)
    cls = [c.split(" :: ")[-1] for c in md.get_all("Classifier") or [] if c.startswith("License ::")]
    found = sorted({CLASSIFIERS[c] for c in cls if c in CLASSIFIERS})
    return " OR ".join(found) or "UNKNOWN"


def python_rows() -> list[tuple[str, str, str]]:
    from importlib import metadata

    out = subprocess.run(["uv", "export", "--no-dev", "--frozen", "--format", "requirements-txt", "--no-hashes",
                          "--no-emit-project"], cwd=ROOT / "backend", capture_output=True, text=True, check=True).stdout
    rows = []
    for line in out.splitlines():
        if not line or line[0] in "# ":
            continue
        req, _, marker = line.partition(";")
        if re.search(r"sys_platform == '(win32|emscripten|darwin)'", marker):
            continue  # not in the Linux image
        name, _, version = req.strip().partition("==")
        rows.append((name, version, spdx(name, metadata.distribution(name).metadata)))
    return rows


def web_rows() -> list[tuple[str, str, str]]:
    lock = json.loads((ROOT / "web" / "package-lock.json").read_text())["packages"]
    rows = []
    for path, info in lock.items():
        if not path or info.get("dev"):
            continue
        if path.startswith("node_modules/@types/"):
            continue  # type definitions, not in the built app
        pkg = json.loads((ROOT / "web" / path / "package.json").read_text())
        rows.append((path.removeprefix("node_modules/"), info["version"], pkg.get("license") or "UNKNOWN"))
    return rows


def section(title: str, rows: list[tuple[str, str, str]]) -> str:
    w = max(len(r[0]) for r in rows)
    lines = [f"## {title}", ""] + [f"{n:<{w}}  {v:<12}  {lic}".rstrip() for n, v, lic in sorted(rows, key=lambda r: r[0].lower())]
    return "\n".join(lines) + "\n"


def problems(rows: list[tuple[str, str, str]]) -> list[str]:
    bad = []
    for name, _, lic in rows:
        ids = set(re.findall(r"[A-Za-z0-9.+-]+", lic)) - {"AND", "OR", "WITH"}
        if not ids or not ids <= ALLOWED:
            bad.append(f"{name}: {lic}")
    return bad


SECTIONS = {"python": ("Server (Python)", python_rows), "web": ("Web app (npm, in the built app)", web_rows)}


def render(parts: dict[str, str]) -> str:
    head = ("TabberHealth is free software under the GNU Affero General Public License, version 3.\n"
            "It is built with the software below, each under its own licence (SPDX identifiers).\n"
            "Generated by scripts/licenses.py.\n\n")
    system = section("In the Docker image", SYSTEM) + "\n" + SYSTEM_NOTE + "\n"
    return head + "\n".join(parts[k] for k in SECTIONS) + "\n" + system


def main() -> int:
    if len(sys.argv) == 3 and sys.argv[1] == "--check":
        key = sys.argv[2]
        title, fn = SECTIONS[key]
        rows = fn()
        bad = problems(rows)
        current = OUT.read_text() if OUT.exists() else ""
        stale = section(title, rows) not in current
        for b in bad:
            print(f"licence not known to combine with AGPL-3.0, look at it: {b}")
        if stale:
            print(f"{OUT.relative_to(ROOT)} is out of date for {key}: run scripts/licenses.py (see its docstring)")
        return 1 if bad or stale else 0
    parts, bad = {}, []
    for key, (title, fn) in SECTIONS.items():
        rows = fn()
        bad += problems(rows)
        parts[key] = section(title, rows)
    OUT.write_text(render(parts))
    for b in bad:
        print(f"licence not known to combine with AGPL-3.0, look at it: {b}")
    print(f"wrote {OUT.relative_to(ROOT)}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
