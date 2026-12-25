"""Break down a video locally: frames, shot-change candidates, transcript, music and effects.

Usage:  python breakdown.py <link-or-file> [--every 0.5] [--model small] [--no-sound]
        python breakdown.py --clean [folder]     (no folder: delete every output)
Output goes to a new folder under <temp>/video-breakdown/: meta.json, measures.json, transcript.md, hook-01.jpg,
contact-NN.jpg, cuts-NN.jpg and frames/. A downloaded video is deleted when processing ends; a file of yours
is only read.
"""
import argparse, json, shutil, sys, tempfile, urllib.request
from pathlib import Path

import av
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(tempfile.gettempdir()) / "video-breakdown"
MEDIA_EXT = (".mp4", ".m4a", ".mp3", ".webm")


def download(url, folder):
    """Direct media URL: plain HTTP download. Page URL: yt-dlp. Returns (file, meta)."""
    if "://" in url and any(e in url for e in MEDIA_EXT) and "/reel/" not in url:
        target = folder / "video.mp4"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=60) as r:
            if r.headers.get_content_type() != "text/html":  # a page can have .mp4 in its address too
                with open(target, "wb") as f:
                    shutil.copyfileobj(r, f)
                return target, {"source": "direct-media"}
    import yt_dlp
    opts = {"outtmpl": str(folder / "video.%(ext)s"), "quiet": True, "no_warnings": True, "noprogress": True,
            "format": "bv*[height<=1920][width<=1920]+ba/b[height<=1920]/b", "noplaylist": True, "playlist_items": "1"}
    try:  # some sites serve video and audio separately; merging needs ffmpeg
        import imageio_ffmpeg
        opts.update(ffmpeg_location=imageio_ffmpeg.get_ffmpeg_exe(), merge_output_format="mp4")
    except ImportError:
        pass
    with yt_dlp.YoutubeDL(opts) as y:
        info = y.extract_info(url, download=True)
        if "entries" in info:  # a post with several videos, or a playlist: only the first one
            info = next((e for e in info["entries"] if e), None)
            if info is None:
                raise RuntimeError("no video found at this link")
        got = info.get("requested_downloads") or []
        file = Path(got[0]["filepath"] if got else y.prepare_filename(info))
    meta = {k: info.get(k) for k in ("title", "description", "uploader", "channel", "timestamp",
                                     "upload_date", "duration", "view_count", "like_count",
                                     "comment_count", "webpage_url", "extractor")}
    return file, meta


def stamp(t):
    return f"{int(t // 60)}:{t % 60:05.2f}"


def cut_candidates(change, times):
    """Frames that jump compared with the half second around them. Also picks up fast camera moves."""
    found = []
    for i in range(1, len(change)):
        around = np.r_[change[max(1, i - 20):i], change[i + 1:i + 21]]
        if len(around) and change[i] > 12 and change[i] > 4 * np.median(around) + 4:
            if not found or times[i] - times[found[-1]] > .15:
                found.append(i)
    return [round(float(times[i]), 3) for i in found]


def upright(frame):
    """Frame as an image, turned the way a player shows it (phone videos store the rotation separately)."""
    img = frame.to_image()
    return img.rotate(frame.rotation, expand=True) if frame.rotation else img


def scan(file, every, folder):
    """One pass: a frame every `every` s, 5 per second for the first 3 s, frame-to-frame change and tone."""
    sheet, hook, change, times, tone = [], [], [], [], []
    (folder / "frames").mkdir(exist_ok=True)
    last, next_t, next_hook, zero = None, 0.0, 0.0, None
    with av.open(str(file)) as box:
        if not box.streams.video:
            return sheet, hook, [], {}
        stream = box.streams.video[0]
        stream.thread_type = "AUTO"
        for frame in box.decode(stream):
            raw = float(frame.pts * stream.time_base) if frame.pts is not None else 0.0
            zero = raw if zero is None else zero
            t = raw - zero
            tiny = frame.reformat(54, 96, "rgb24").to_ndarray().astype(np.int16)
            change.append(0.0 if last is None else float(np.abs(tiny - last).mean()))
            times.append(t)
            last = tiny
            keep, keep_hook = t >= next_t - .001, t <= 3.05 and t >= next_hook - .001
            if keep or keep_hook:
                img = upright(frame)
                small = img.resize((320, max(1, round(320 * img.height / img.width))))
                if keep_hook:
                    hook.append((t, small))
                    next_hook += .2
                if keep:
                    sheet.append((t, small))
                    img.save(folder / "frames" / f"{t:07.2f}.jpg", quality=88)
                    luma = tiny @ [.2126, .7152, .0722]
                    tone.append((luma.mean(), (luma < 30).mean()))
                    while next_t <= t + .001:
                        next_t += every
    measures = {}
    if times:
        c, z = np.array(change), np.array(times)
        measures = {"motion_per_8s": [round(float(c[(z >= a) & (z < a + 8)].mean()), 2)
                                      for a in range(0, int(z[-1]) + 1, 8) if ((z >= a) & (z < a + 8)).any()],
                    "brightness_255": round(float(np.mean(tone, 0)[0])),
                    "near_black_share": round(float(np.mean(tone, 0)[1]), 2)}
    return sheet, hook, cut_candidates(np.array(change), times), measures


def cut_pairs(file, cuts):
    """The frame just before and just after each candidate, so a person or agent can confirm it."""
    wanted, out, zero = sorted(t + o for t in cuts for o in (-.067, .05)), [], None
    if not wanted:
        return out
    with av.open(str(file)) as box:
        stream = box.streams.video[0]
        stream.thread_type = "AUTO"
        for frame in box.decode(stream):
            raw = float(frame.pts * stream.time_base) if frame.pts is not None else 0.0
            zero = raw if zero is None else zero
            while len(out) < len(wanted) and raw - zero >= wanted[len(out)] - .004:
                img = upright(frame)
                out.append((raw - zero, img.resize((200, max(1, round(200 * img.height / img.width))))))
            if len(out) == len(wanted):
                break
    return out


def contact_sheets(items, folder, name="contact", cols=6, rows=4):
    """Lay frames out on grids with a time label in each corner. Returns the sheet paths."""
    paths, per_page = [], cols * rows
    font = ImageFont.load_default(20)
    for start in range(0, len(items), per_page):
        page = items[start:start + per_page]
        width, height = page[0][1].size
        sheet = Image.new("RGB", (min(len(page), cols) * width, ((len(page) - 1) // cols + 1) * height), "black")
        draw = ImageDraw.Draw(sheet)
        for i, (t, img) in enumerate(page):
            x, y = (i % cols) * width, (i // cols) * height
            sheet.paste(img.convert("RGB"), (x, y))
            draw.rectangle([x, y, x + 78, y + 26], fill="black")
            draw.text((x + 4, y + 2), stamp(t), fill="yellow", font=font)
        path = folder / f"{name}-{len(paths) + 1:02d}.jpg"
        sheet.save(path, quality=85)
        paths.append(path)
    return paths


def transcribe(file, model_name):
    with av.open(str(file)) as box:
        if not box.streams.audio:
            return None, [], {}
    from faster_whisper import WhisperModel
    model = WhisperModel(model_name, device="cpu", compute_type="int8")
    segments, info = model.transcribe(str(file), vad_filter=True, beam_size=5, word_timestamps=True)
    lines, words = [], []
    for s in segments:
        doubtful = s.no_speech_prob > .5 or s.avg_logprob < -1 or s.compression_ratio > 2.4
        lines.append((s.start, s.end, s.text.strip(), doubtful))
        words += [(w.start, w.end) for w in s.words or []]
    measures = {"words": len(words)}
    if len(words) > 1:
        gaps = [(round(b[0] - a[1], 2), round(a[1], 2)) for a, b in zip(words, words[1:])]
        measures.update(words_per_minute=round(len(words) * 60 / max(.1, words[-1][1] - words[0][0])),
                        first_word_s=round(words[0][0], 2), last_word_s=round(words[-1][1], 2),
                        longest_gaps=[{"length_s": g, "at_s": t} for g, t in sorted(gaps, reverse=True)[:5]])
    return info.language, lines, measures


def clean(target, root=ROOT):
    """Delete the output root, or one folder inside it, and nothing else."""
    target, root = Path(target).resolve(), Path(root).resolve()
    if target != root and root not in target.parents:
        raise ValueError(f"only folders under {root} can be deleted")
    if target.exists():
        shutil.rmtree(target)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("source", nargs="?", help="video link or a file on this computer")
    p.add_argument("--clean", nargs="?", const=str(ROOT), help="delete this output folder (default: all of them)")
    p.add_argument("--every", type=float, help="seconds between frames (default 0.5; at most 400 frames on long videos)")
    p.add_argument("--model", default="small", help="whisper model: base / small / medium")
    p.add_argument("--no-sound", action="store_true", help="skip the music and effects analysis")
    a = p.parse_args()

    if a.clean:
        try:
            clean(a.clean)
        except ValueError as e:
            p.error(str(e))
        print(json.dumps({"cleaned": a.clean}))
        return
    if not a.source:
        p.error("give a link or a file")
    if a.every is not None and a.every <= 0:
        p.error("--every must be above zero")
    ROOT.mkdir(exist_ok=True)
    folder = Path(tempfile.mkdtemp(dir=ROOT))
    work = Path(tempfile.mkdtemp(prefix="vb-"))
    try:
        local = Path(a.source)
        file, meta = (local, {"source": "local-file", "title": local.name}) if local.is_file() else download(a.source, work)
        with av.open(str(file)) as box:
            meta["duration_s"] = round(float(box.duration or 0) / av.time_base, 1)
        every = a.every or max(.5, meta["duration_s"] / 400)
        frames, hook, cuts, measures = scan(file, every, folder)
        sheets = contact_sheets(frames, folder)
        hook_sheets = contact_sheets(hook, folder, "hook")
        cut_sheets = contact_sheets(cut_pairs(file, cuts), folder, "cuts", cols=10, rows=4)
        language, lines, speech = transcribe(file, a.model)
        sound = {"has_audio": None, "note": "skipped"}
        if not a.no_sound:
            try:
                import sound as sound_module
                sound = sound_module.analyze(file)
            except Exception as e:  # frames and transcript are still worth delivering
                sound = {"has_audio": None, "error": f"{type(e).__name__}: {e}"}
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    finally:
        shutil.rmtree(work, ignore_errors=True)  # a downloaded video is never kept

    meta.update({"url": a.source, "language": language, "seconds_between_frames": round(every, 2)})
    (folder / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    (folder / "measures.json").write_text(json.dumps(
        {"cut_candidates_s": cuts, **measures, "speech": speech, "sound": sound}, ensure_ascii=False, indent=1),
        encoding="utf-8")
    md = [f"# Transcript ({language or 'no audio'})", ""]
    md += [f"[{stamp(b)}-{stamp(e)}] {t}{'  (doubtful, may be made up)' if d else ''}" for b, e, t, d in lines]
    (folder / "transcript.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(json.dumps({"folder": str(folder), "duration_s": meta["duration_s"], "language": language,
                      "segments": len(lines), "contact_sheets": len(sheets), "hook_sheets": len(hook_sheets),
                      "cut_sheets": len(cut_sheets), "cut_candidates": len(cuts),
                      "sound_error": sound.get("error")}, ensure_ascii=False))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
