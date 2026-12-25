"""Local sound analysis: split speech from background, tag music and effects, measure levels."""
import hashlib, os, shutil, tarfile, tempfile, urllib.request
from pathlib import Path

import av
import numpy as np

MODELS = Path.home() / ".cache" / "video-breakdown"
RELEASES = "https://github.com/k2-fsa/sherpa-onnx/releases/download/"
SEPARATOR = "UVR-MDX-NET-Inst_HQ_4.onnx"
TAGGER = "sherpa-onnx-ced-small-audio-tagging-2024-04-19"
FILES = (
    (SEPARATOR, RELEASES + "source-separation-models/" + SEPARATOR,
     "af6de857b80f3ea7c4fd7b0380e7138f5ecf91da3e5f140c463b5aa6d927636f"),
    (TAGGER, RELEASES + f"audio-tagging-models/{TAGGER}.tar.bz2",
     "a3c9ef3e7f8dcf2720b148bb3c32a882a896a4abb00450a6c091772c54d11ef5"),
)
RATE = 44100
FLOOR_DB = -55  # background quieter than this is separation residue, so it is not tagged
SPEECH = {"Speech", "Speech synthesizer", "Narration, monologue", "Male speech, man speaking",
          "Female speech, woman speaking", "Conversation", "Inside, small room", "Silence"}


def fetch_models():
    """Download missing models once (about 150 MB in total) and check their hashes."""
    MODELS.mkdir(parents=True, exist_ok=True)
    for name, url, digest in FILES:
        if (MODELS / name).exists():
            continue
        part = MODELS / f"{name}.{os.getpid()}.part"
        try:
            urllib.request.urlretrieve(url, part)
            if hashlib.sha256(part.read_bytes()).hexdigest() != digest:
                raise RuntimeError(f"hash mismatch: {name}")
            if url.endswith(".bz2"):
                unpack = Path(tempfile.mkdtemp(dir=MODELS))  # move into place only when complete
                try:
                    with tarfile.open(part) as t:
                        t.extractall(unpack, filter="data")
                    (unpack / name).replace(MODELS / name)
                finally:
                    shutil.rmtree(unpack, ignore_errors=True)
            else:
                part.replace(MODELS / name)
        finally:
            part.unlink(missing_ok=True)


def read_audio(file):
    """Stereo 44.1 kHz float32 array, or None when the file has no sound."""
    resampler, chunks = av.AudioResampler(format="fltp", layout="stereo", rate=RATE), []
    with av.open(str(file)) as box:
        if not box.streams.audio:
            return None
        for frame in box.decode(audio=0):
            chunks += [f.to_ndarray() for f in resampler.resample(frame)]
    return np.ascontiguousarray(np.concatenate(chunks, 1), dtype=np.float32) if chunks else None


def to_16k(y):
    frame = av.AudioFrame.from_ndarray(np.ascontiguousarray(y[None], dtype=np.float32), format="fltp", layout="mono")
    frame.sample_rate = RATE
    resampler = av.AudioResampler(format="fltp", layout="mono", rate=16000)
    return np.concatenate([f.to_ndarray()[0] for f in resampler.resample(frame) + resampler.resample(None)])


def db(y):
    return round(float(20 * np.log10(np.sqrt(np.mean(np.square(y, dtype=np.float64))) + 1e-6)), 1) if len(y) else -120.0


def tempo(y, rate=16000):
    """(BPM, confidence 0-1). BPM is None when no clear beat is found (confidence under 0.3)."""
    hop = rate // 100
    if len(y) < rate * 8:
        return None, 0.0
    windows = np.lib.stride_tricks.sliding_window_view(y, hop * 4)[::hop]
    spectrum = np.log1p(100 * np.abs(np.fft.rfft(windows * np.hanning(hop * 4), axis=1)))
    onset = np.maximum(np.diff(spectrum, axis=0), 0).sum(1)
    onset = onset - np.convolve(onset, np.ones(100) / 100, "same")
    auto = np.correlate(onset, onset, "full")[len(onset) - 1:]
    if auto[0] <= 0:
        return None, 0.0
    lags = np.arange(33, 101)  # 60-180 BPM
    best = int(lags[np.argmax(auto[lags])])
    confidence = round(float(auto[best] / auto[0]), 2)
    return (round(6000 / best) if confidence >= .3 else None), confidence


def merge(events):
    """Join overlapping windows that carry the same label."""
    out = []
    for e in sorted(events, key=lambda e: (e["label"], e["start"])):
        if out and out[-1]["label"] == e["label"] and e["start"] <= out[-1]["end"]:
            out[-1]["end"] = max(out[-1]["end"], e["end"])
            out[-1]["confidence"] = max(out[-1]["confidence"], e["confidence"])
        else:
            out.append(dict(e))
    return sorted(out, key=lambda e: e["start"])


def analyze(file):
    x = read_audio(file)
    if x is None:
        return {"has_audio": False}
    import sherpa_onnx as so
    fetch_models()
    threads = max(1, (os.cpu_count() or 4) // 2)
    separator = so.OfflineSourceSeparation(so.OfflineSourceSeparationConfig(
        model=so.OfflineSourceSeparationModelConfig(
            uvr=so.OfflineSourceSeparationUvrModelConfig(model=str(MODELS / SEPARATOR)),
            num_threads=threads, provider="cpu")))
    # With this model the first stem is the background and the second is the voice.
    background, voice = (to_16k(np.array(s.data).mean(0)) for s in separator.process(sample_rate=RATE, samples=x).stems)
    tagger = so.AudioTagging(so.AudioTaggingConfig(
        model=so.AudioTaggingModelConfig(ced=str(MODELS / TAGGER / "model.onnx"), num_threads=threads),
        labels=str(MODELS / TAGGER / "class_labels_indices.csv"), top_k=10))

    def tag(y, minimum):
        stream = tagger.create_stream()
        stream.accept_waveform(16000, np.ascontiguousarray(y))
        return [(e.name, round(e.prob, 2)) for e in tagger.compute(stream) if e.prob >= minimum and e.name not in SPEECH]

    seconds, sections, effects = len(background) / 16000, [], []
    for t in np.arange(0, max(seconds - 2, 0) + .01, 5.0):
        part = background[int(t * 16000):int((t + 10) * 16000)]
        tags = tag(part, .15) if db(part) > FLOOR_DB and len(part) >= 16000 else []
        sections.append({"start": float(t), "background_db": db(part),
                         "voice_db": db(voice[int(t * 16000):int((t + 10) * 16000)]), "tags": tags})
    for stem, y in (("background", background), ("voice", voice)):  # some effects end up in the voice stem
        for t in range(0, max(1, int(seconds) - 1)):
            part = y[t * 16000:(t + 2) * 16000]
            if len(part) >= 8000 and db(part) > FLOOR_DB:
                effects += [{"start": t, "end": t + 2, "label": name, "confidence": p, "stem": stem}
                            for name, p in tag(part, .25) if "music" not in name.lower()]
    level = np.array([db(background[i:i + 1600]) for i in range(0, len(background) - 1600, 1600)])
    hits = [round(i / 10, 1) for i in range(3, len(level)) if level[i] > -40 and level[i] - level[i - 3:i].max() > 9]
    bpm, confidence = tempo(background) if db(background) > FLOOR_DB else (None, 0.0)
    music = sum(any(name == "Music" and p >= .3 for name, p in s["tags"]) for s in sections)
    return {"has_audio": True, "voice_db": db(voice), "background_db": db(background),
            "music_share": round(music / len(sections), 2), "bpm": bpm, "bpm_confidence": confidence,
            "sections": sections, "effect_candidates": merge(effects), "background_hits_s": hits}
