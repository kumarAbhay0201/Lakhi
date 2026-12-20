"""The two review-room jobs, on local files.

    python worker/review.py prepare input.mp4 out_dir        # clean 1080x1920 video + captions.json
    python worker/review.py render out_dir captions.mp4      # burn the (edited) captions

`build_ass` mirrors frontend/lib/review/captions.ts so the browser preview matches the export.
"""

import argparse
import json
import re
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

    def emit(start, until, text):
        # A glow is a blurred, thicker copy underneath (layer 0); the crisp text sits on top (layer 1).
        if style["glow"]:
            out.append(
                f"Dialogue: 0,{stamp(start)},{stamp(until)},Caption,"
                f"{{\\blur{style['glow']}\\bord{style['outline'] * 3}\\1c{style['outlineColour']}}}{text}"
            )
        out.append(f"Dialogue: {1 if style['glow'] else 0},{stamp(start)},{stamp(until)},Caption,{text}")

    for i, line in enumerate(lines):
        words = line["words"]
        end = words[-1]["end"] + 0.15
        if i + 1 < len(lines):
            end = min(end, lines[i + 1]["words"][0]["start"])
        # Some styles show a few words at a time ("chunk"); the others show the whole line.
        size = style["chunk"] or len(words)
        for first in range(0, len(words), size):
            page = words[first:first + size]
            texts = [clean(w["text"]) for w in page]
            page_end = words[first + size]["start"] if first + size < len(words) else end
            if not style["highlight"]:
                emit(page[0]["start"], page_end, " ".join(texts))
                continue
            for k, word in enumerate(page):
                until = page[k + 1]["start"] if k + 1 < len(page) else page_end
                text = " ".join(f"{{\\1c{style['highlight']}&}}{t}{{\\r}}" if j == k else t for j, t in enumerate(texts))
                emit(word["start"], until, text)
    return "\n".join(out) + "\n"


def ffmpeg(*args, cwd=None, total=None, on_progress=None):
    """Run FFmpeg. With `total` (seconds of output) and `on_progress`, report the fraction done, 0 to 1."""
    command = [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", *args]
    if not (total and on_progress):
        subprocess.run(command, cwd=cwd, check=True)
        return
    command[1:1] = ["-nostats", "-progress", "pipe:1"]
    with tempfile.TemporaryFile() as errors:
        process = subprocess.Popen(command, cwd=cwd, stdout=subprocess.PIPE, stderr=errors, text=True)
        for line in process.stdout:
            if line.startswith("out_time="):  # HH:MM:SS.micro
                try:
                    h, m, s = line.split("=", 1)[1].strip().split(":")
                    on_progress(min(1.0, (int(h) * 3600 + int(m) * 60 + float(s)) / total))
                except ValueError:
                    pass  # "N/A" before the first frame
        if process.wait() != 0:
            errors.seek(0)
            raise subprocess.CalledProcessError(process.returncode, command, stderr=errors.read())
    on_progress(1.0)


def duration_of(path: Path) -> float:
    """Length in seconds, read from FFmpeg's banner (no ffprobe needed)."""
    out = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-i", str(path)], capture_output=True, text=True, check=False).stderr
    match = re.search(r"Duration: (\d+):(\d+):(\d+\.\d+)", out)
    if not match:
        return 0.0
    h, m, s = match.groups()
    return int(h) * 3600 + int(m) * 60 + float(s)


ENCODE = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p",
          "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart"]


def transcribe(source: Path, model_name: str, language: str, tick=lambda fraction: None):
    """Timed caption lines and the duration (seconds). `tick(fraction)` is called as speech is found."""
    model = _model(model_name)
    segments, info = model.transcribe(str(source), language=language, word_timestamps=True, vad_filter=True)
    words = []
    for segment in segments:
        words.extend(segment.words or [])
        tick(min(1.0, segment.end / info.duration) if info.duration else 0.0)
    lines = [
        {"id": i + 1, "words": [{"text": w.word.strip(), "start": round(float(w.start), 2),
                                 "end": round(float(w.end), 2)} for w in line]}
        for i, line in enumerate(chunk_words(words))
    ]
    return lines, round(float(info.duration), 2)


_models: dict = {}


def _model(name: str):
    from faster_whisper import WhisperModel

    if name not in _models:
        _models[name] = WhisperModel(name, device="cpu", compute_type="int8")
    return _models[name]


def join_clips(sources: list[Path], target: Path, on_progress=None) -> None:
    """One 1080x1920, 30 fps MP4 from one or more clips, in order. `on_progress(fraction)` is optional."""
    lengths = [duration_of(s) for s in sources] if on_progress else []
    total = sum(lengths)
    if len(sources) == 1:
        ffmpeg("-i", str(sources[0].resolve()), "-vf", NORMALISE, *ENCODE, "-ar", "44100", "-ac", "2",
               str(target.resolve()), total=total, on_progress=on_progress)
        return
    with tempfile.TemporaryDirectory() as work:
        parts = []
        done = 0.0
        for i, source in enumerate(sources):
            part = Path(work) / f"part-{i}.mp4"
            base = done
            ffmpeg("-i", str(source.resolve()), "-vf", NORMALISE, *ENCODE, "-ar", "44100", "-ac", "2", str(part),
                   total=lengths[i] if on_progress else None,
                   on_progress=(lambda f, base=base, n=lengths[i]: on_progress((base + f * n) / total))
                   if on_progress and total else None)
            done += lengths[i] if on_progress else 0.0
            parts.append(part)
        listing = Path(work) / "parts.txt"
        listing.write_text("".join(f"file '{p.as_posix()}'\n" for p in parts), encoding="utf-8")
        ffmpeg("-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy", "-movflags", "+faststart",
               str(target.resolve()))


def prepare(source: Path, out_dir: Path, model_name: str) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    lines, duration = transcribe(source, model_name, "en")
    if not lines:
        raise SystemExit("No speech found in the video.")
    join_clips([source], out_dir / "base.mp4")
    data = {"name": source.stem, "duration": duration, "look": DEFAULT_LOOK, "lines": lines}
    (out_dir / "captions.json").write_text(json.dumps(data, indent=1), encoding="utf-8")


def render_video(base: Path, lines, look, target: Path, on_progress=None) -> None:
    """Burn the captions into the clean video. `on_progress(fraction)` is optional."""
    with tempfile.TemporaryDirectory() as work:
        (Path(work) / "captions.ass").write_text(build_ass(lines, look), encoding="utf-8")
        shutil.copytree(FONTS, Path(work) / "fonts")
        ffmpeg("-i", str(base.resolve()), "-vf", "subtitles=captions.ass:fontsdir=fonts",
               *ENCODE, str(target.resolve()), cwd=work,
               total=duration_of(base) if on_progress else None, on_progress=on_progress)


def render(project: Path, target: Path) -> None:
    data = json.loads((project / "captions.json").read_text(encoding="utf-8"))
    render_video(project / "base.mp4", data["lines"], data["look"], target)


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
