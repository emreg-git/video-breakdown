"""Break down a social video locally: download -> timestamped contact sheets + transcript -> delete the video.

Usage:  python breakdown.py <page-or-media-url> [--every 2] [--model small]
        python breakdown.py --clean        (delete the last output too)
Output goes to <temp>/video-breakdown/<id>/: meta.json, transcript.md, contact-NN.jpg.
The video file is deleted as soon as processing ends; the output is deleted on the next run or with --clean,
so at most one video's output stays on disk.
"""
import argparse, hashlib, json, shutil, sys, tempfile, urllib.request
from pathlib import Path

import av
from PIL import Image, ImageDraw

MEDIA_EXT = (".mp4", ".m4a", ".mp3", ".webm")


def download(url, folder):
    """Direct media URL: plain HTTP download. Page URL: yt-dlp. Returns (file, meta)."""
    if "://" in url and any(e in url for e in MEDIA_EXT) and "/reel/" not in url:
        target = folder / "video.mp4"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=60) as r, open(target, "wb") as f:
            shutil.copyfileobj(r, f)
        return target, {"source": "direct-media"}
    import yt_dlp
    opts = {"outtmpl": str(folder / "video.%(ext)s"), "quiet": True, "no_warnings": True, "noprogress": True,
            "format": "best[height<=720]/bv*[height<=720]+ba/best", "noplaylist": True}
    try:  # some sites serve video and audio separately; merging needs ffmpeg
        import imageio_ffmpeg
        opts.update(ffmpeg_location=imageio_ffmpeg.get_ffmpeg_exe(), merge_output_format="mp4")
    except ImportError:
        pass
    with yt_dlp.YoutubeDL(opts) as y:
        info = y.extract_info(url, download=True)
        file = Path(y.prepare_filename(info))
    meta = {k: info.get(k) for k in ("title", "description", "uploader", "channel", "timestamp",
                                     "upload_date", "duration", "view_count", "like_count",
                                     "comment_count", "webpage_url", "extractor")}
    return file, meta


def frames(file, every):
    """One frame every `every` seconds, as (seconds, PIL.Image)."""
    out, next_t = [], 0.0
    with av.open(str(file)) as box:
        if not box.streams.video:
            return out
        stream = box.streams.video[0]
        for frame in box.decode(stream):
            t = float(frame.pts * stream.time_base) if frame.pts is not None else 0.0
            if t >= next_t:
                out.append((t, frame.to_image()))
                next_t = t + every
    return out


def stamp(t):
    return f"{int(t // 60)}:{t % 60:04.1f}"


def contact_sheets(items, folder, cols=5, rows=4, width=320):
    """Lay frames out on grids with a m:ss label in each corner. Returns the sheet paths."""
    paths, per_page = [], cols * rows
    for start in range(0, len(items), per_page):
        page = items[start:start + per_page]
        height = int(width * page[0][1].height / page[0][1].width)
        sheet = Image.new("RGB", (cols * width, ((len(page) - 1) // cols + 1) * height), "black")
        draw = ImageDraw.Draw(sheet)
        for i, (t, img) in enumerate(page):
            x, y = (i % cols) * width, (i // cols) * height
            sheet.paste(img.convert("RGB").resize((width, height)), (x, y))
            draw.rectangle([x, y, x + 62, y + 18], fill="black")
            draw.text((x + 4, y + 3), stamp(t), fill="yellow")
        path = folder / f"contact-{len(paths) + 1:02d}.jpg"
        sheet.save(path, quality=85)
        paths.append(path)
    return paths


def transcribe(file, model_name):
    with av.open(str(file)) as box:
        if not box.streams.audio:
            return None, []
    from faster_whisper import WhisperModel
    model = WhisperModel(model_name, device="cpu", compute_type="int8")
    segments, info = model.transcribe(str(file), vad_filter=True, beam_size=5)
    return info.language, [(s.start, s.end, s.text.strip()) for s in segments]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("url", nargs="?")
    p.add_argument("--clean", action="store_true", help="delete the output folder and exit")
    p.add_argument("--every", type=float, default=2.0, help="seconds between frames")
    p.add_argument("--model", default="small", help="whisper model: base / small / medium")
    a = p.parse_args()

    root = Path(tempfile.gettempdir()) / "video-breakdown"
    shutil.rmtree(root, ignore_errors=True)  # don't let old outputs pile up
    if a.clean or not a.url:
        print(json.dumps({"cleaned": str(root)}))
        return
    folder = root / hashlib.sha1(a.url.split("?")[0].encode()).hexdigest()[:10]
    folder.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="vb-"))
    try:
        file, meta = download(a.url, work)
        with av.open(str(file)) as box:
            meta["duration_s"] = round(float(box.duration or 0) / av.time_base, 1)
        sheets = contact_sheets(frames(file, a.every), folder)
        lang, lines = transcribe(file, a.model)
    finally:
        shutil.rmtree(work, ignore_errors=True)  # the media file is never kept

    meta.update({"url": a.url, "language": lang, "contact_sheets": [str(s) for s in sheets]})
    (folder / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    md = [f"# Transcript ({lang or 'no audio'})", ""]
    md += [f"[{stamp(b)}-{stamp(e)}] {text}" for b, e, text in lines]
    (folder / "transcript.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(json.dumps({"folder": str(folder), "duration_s": meta["duration_s"], "language": lang,
                      "segments": len(lines), "contact_sheets": len(sheets)}, ensure_ascii=False))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
