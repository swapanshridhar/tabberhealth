"""Join the deploy video's parts into deploy.mp4: the terminal start, the browser
part (with its waits sped up, from deploy-browser.marks.json) and the terminal demo.

    python3 assemble.py <folder with the parts>
"""

import json
import subprocess
import sys
from pathlib import Path

FPS, SIZE = 30, "1440:900"
NORM = f"scale={SIZE}:force_original_aspect_ratio=decrease,pad={SIZE}:(ow-iw)/2:(oh-ih)/2:color=white,fps={FPS},format=yuv420p"


def browser_filter(duration: float, marks: list[dict]) -> str:
    """Cut the browser recording at each sped-up wait and play those parts faster."""
    cuts, t = [], 0.0
    for m in sorted(marks, key=lambda m: m["a"]):
        if m["a"] > t:
            cuts.append((t, m["a"], 1))
        cuts.append((m["a"], m["b"], m["speed"]))
        t = m["b"]
    cuts.append((t, duration, 1))
    parts = [f"[1:v]trim={a:.3f}:{b:.3f},setpts=(PTS-STARTPTS)/{s},{NORM}[b{i}]" for i, (a, b, s) in enumerate(cuts) if b > a]
    labels = "".join(f"[b{i}]" for i in range(len(parts)))
    return ";".join(parts) + f";{labels}concat=n={len(parts)}:v=1:a=0[mid]"


def main(folder: str) -> None:
    d = Path(folder)
    start, browser, demo = d / "deploy-start.mp4", d / "deploy-browser.webm", d / "deploy-demo.mp4"
    marks = json.loads((d / "deploy-browser.marks.json").read_text())
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(browser)],
                               capture_output=True, text=True, check=True).stdout)
    graph = (f"[0:v]{NORM}[s];" + browser_filter(dur, marks) + f";[2:v]{NORM}[e];[s][mid][e]concat=n=3:v=1:a=0[out]")
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(start), "-i", str(browser), "-i", str(demo),
                    "-filter_complex", graph, "-map", "[out]", "-c:v", "libx264", "-crf", "26", "-preset", "slow",
                    "-movflags", "+faststart", str(d / "deploy.mp4")], check=True)
    print(d / "deploy.mp4")


if __name__ == "__main__":
    main(sys.argv[1])
