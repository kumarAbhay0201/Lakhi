"""Caption one local video: speech to text, then burn the captions into a 1080x1920 MP4.

    python worker/caption.py input.mp4 output.mp4

No database or storage here. The job worker will call `caption_video` later.
"""

import argparse
import subprocess
import tempfile
import time
from pathlib import Path

import imageio_ffmpeg
from faster_whisper import WhisperModel

WIDTH, HEIGHT, FPS = 1080, 1920, 30
MAX_WORDS, MAX_CHARS, MAX_SECONDS, MAX_GAP = 4, 24, 2.0, 0.6

ASS_HEADER = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {WIDTH}
PlayResY: {HEIGHT}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, Bold, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Caption,Arial,84,&H00FFFFFF,&H00000000,&H80000000,-1,1,6,2,2,90,90,480,1

[Events]
Format: Layer, Start, End, Style, Text
"""


def stamp(seconds: float) -> str:
    cs = max(0, round(seconds * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def chunk_words(words):
    """Group timed words into short on-screen lines, breaking at pauses and sentence ends."""
    line = []
    for word in words:
        if line:
            text = " ".join(w.word.strip() for w in [*line, word])
            if (
                len(line) >= MAX_WORDS
                or len(text) > MAX_CHARS
                or word.end - line[0].start > MAX_SECONDS
                or word.start - line[-1].end > MAX_GAP
                or line[-1].word.strip().endswith((".", "?", "!"))
            ):
                yield line
                line = []
        line.append(word)
    if line:
        yield line


def write_ass(lines, path: Path) -> None:
    events = []
    for i, line in enumerate(lines):
        end = line[-1].end + 0.15
        if i + 1 < len(lines):
            end = min(end, lines[i + 1][0].start)
        # Braces and backslashes are ASS markup; spoken text must not be able to inject it.
        text = " ".join(w.word.strip() for w in line).translate(str.maketrans("{}\\", "()/"))
        events.append(f"Dialogue: 0,{stamp(line[0].start)},{stamp(end)},Caption,{text}")
    path.write_text(ASS_HEADER + "\n".join(events) + "\n", encoding="utf-8")


def caption_video(source: Path, target: Path, *, model_name: str = "small.en", language: str = "en"):
    started = time.perf_counter()
    model = WhisperModel(model_name, device="cpu", compute_type="int8")
    loaded = time.perf_counter()
    segments, info = model.transcribe(
        str(source), language=language, word_timestamps=True, vad_filter=True
    )
    words = [w for segment in segments for w in (segment.words or [])]
    transcribed = time.perf_counter()
    if not words:
        raise SystemExit("No speech found in the video.")
    lines = list(chunk_words(words))

    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as work:
        write_ass(lines, Path(work) / "captions.ass")
        video_filter = (
            f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=decrease,"
            f"pad={WIDTH}:{HEIGHT}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={FPS},subtitles=captions.ass"
        )
        subprocess.run(
            [
                imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error",
                "-i", str(source.resolve()), "-vf", video_filter,
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart",
                str(target.resolve()),
            ],
            cwd=work,  # a relative subtitle path avoids FFmpeg's Windows drive-letter escaping
            check=True,
        )
    done = time.perf_counter()
    return {
        "video_seconds": round(info.duration, 1),
        "model_load_s": round(loaded - started, 1),
        "transcribe_s": round(transcribed - loaded, 1),
        "render_s": round(done - transcribed, 1),
        "lines": [" ".join(w.word.strip() for w in line) for line in lines],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("target", type=Path)
    parser.add_argument("--model", default="small.en")
    args = parser.parse_args()
    report = caption_video(args.source, args.target, model_name=args.model)
    print("\n".join(report.pop("lines")))
    print(report)
