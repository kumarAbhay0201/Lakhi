"""The two review-room jobs, on local files.

    python worker/review.py prepare input.mp4 out_dir        # clean 1080x1920 video + captions.json
    python worker/review.py render out_dir captions.mp4      # burn the (edited) captions

`build_ass` mirrors frontend/lib/review/captions.ts so the browser preview matches the export.
"""

import argparse
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

import imageio_ffmpeg

from caption import FPS, HEIGHT, WIDTH, chunk_words, stamp

ROOT = Path(__file__).resolve().parents[1]
SPEC = json.loads((ROOT / "frontend/lib/review/caption-styles.json").read_text(encoding="utf-8"))
FONTS = ROOT / "frontend/public/fonts/captions"
DEFAULT_LOOK = {"style": "clean", "size": "m", "position": "bottom"}
NORMALISE = (
    f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=decrease,"
    f"pad={WIDTH}:{HEIGHT}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={FPS}"
)


def build_ass(lines, look) -> str:
    style = SPEC["styles"][look["style"]]
    place = SPEC["positions"][look["position"]]
    size = int(style["size"] * SPEC["sizes"][look["size"]] + 0.5)
    out = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {WIDTH}", f"PlayResY: {HEIGHT}", "WrapStyle: 0",
        "ScaledBorderAndShadow: yes", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Caption,{style['font']},{size},{style['primary']},{style['outlineColour']},{style['back']},"
        f"{style['borderStyle']},{style['outline']},{style['shadow']},{place['alignment']},90,90,{place['marginV']},1",
        "", "[Events]", "Format: Layer, Start, End, Style, Text",
    ]

    def clean(text):
        safe = " ".join(text.translate(str.maketrans("{}\\", "()/")).split())
        return safe.upper() if style["uppercase"] else safe

    for i, line in enumerate(lines):
        words = line["words"]
        start, end = words[0]["start"], words[-1]["end"] + 0.15
        if i + 1 < len(lines):
            end = min(end, lines[i + 1]["words"][0]["start"])
        texts = [clean(w["text"]) for w in words]
        if not style["highlight"]:
            out.append(f"Dialogue: 0,{stamp(start)},{stamp(end)},Caption,{' '.join(texts)}")
            continue
        for k, word in enumerate(words):
            until = words[k + 1]["start"] if k + 1 < len(words) else end
            text = " ".join(f"{{\\1c{style['highlight']}&}}{t}{{\\r}}" if j == k else t for j, t in enumerate(texts))
            out.append(f"Dialogue: 0,{stamp(word['start'])},{stamp(until)},Caption,{text}")
    return "\n".join(out) + "\n"


def ffmpeg(*args, cwd=None):
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", *args], cwd=cwd, check=True)


ENCODE = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p",
          "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart"]


def prepare(source: Path, out_dir: Path, model_name: str) -> None:
    from faster_whisper import WhisperModel

    out_dir.mkdir(parents=True, exist_ok=True)
    model = WhisperModel(model_name, device="cpu", compute_type="int8")
    segments, info = model.transcribe(str(source), language="en", word_timestamps=True, vad_filter=True)
    words = [w for segment in segments for w in (segment.words or [])]
    if not words:
        raise SystemExit("No speech found in the video.")
    lines = [
        {"id": i + 1, "words": [{"text": w.word.strip(), "start": round(float(w.start), 2),
                                 "end": round(float(w.end), 2)} for w in line]}
        for i, line in enumerate(chunk_words(words))
    ]
    ffmpeg("-i", str(source.resolve()), "-vf", NORMALISE, *ENCODE, str((out_dir / "base.mp4").resolve()))
    data = {"name": source.stem, "duration": round(float(info.duration), 2), "look": DEFAULT_LOOK, "lines": lines}
    (out_dir / "captions.json").write_text(json.dumps(data, indent=1), encoding="utf-8")


def render(project: Path, target: Path) -> None:
    data = json.loads((project / "captions.json").read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as work:
        (Path(work) / "captions.ass").write_text(build_ass(data["lines"], data["look"]), encoding="utf-8")
        shutil.copytree(FONTS, Path(work) / "fonts")
        ffmpeg("-i", str((project / "base.mp4").resolve()), "-vf", "subtitles=captions.ass:fontsdir=fonts",
               *ENCODE, str(target.resolve()), cwd=work)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="job", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("source", type=Path)
    p.add_argument("out_dir", type=Path)
    p.add_argument("--model", default="small.en")
    r = sub.add_parser("render")
    r.add_argument("project", type=Path)
    r.add_argument("target", type=Path)
    args = parser.parse_args()
    if args.job == "prepare":
        prepare(args.source, args.out_dir, args.model)
    else:
        render(args.project, args.target)
