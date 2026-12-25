"""Offline checks: no network, no models. Run: python -m pytest -q  (or python test_breakdown.py)"""
import tempfile
from pathlib import Path

import av
import numpy as np

import breakdown
import sound


def make_video(path):
    """6 s: red, blue from second 2, green from second 4. No audio."""
    with av.open(str(path), "w") as box:
        stream = box.add_stream("mpeg4", rate=30)
        stream.width, stream.height, stream.pix_fmt = 180, 320, "yuv420p"
        for i in range(180):
            pixels = np.zeros((320, 180, 3), np.uint8)
            pixels[..., (0, 2, 1)[i // 60]] = 220
            for packet in stream.encode(av.VideoFrame.from_ndarray(pixels, format="rgb24")):
                box.mux(packet)
        for packet in stream.encode():
            box.mux(packet)


def test_stamp():
    assert breakdown.stamp(0) == "0:00.00"
    assert breakdown.stamp(75.25) == "1:15.25"


def test_frames_and_cuts():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        make_video(d / "t.mp4")
        frames, hook, cuts, _ = breakdown.scan(d / "t.mp4", .5, d)
        assert [round(t, 1) for t, _ in frames] == [i / 2 for i in range(12)]
        assert len(hook) == 16 and len(list((d / "frames").iterdir())) == 12
        assert len(cuts) == 2 and abs(cuts[0] - 2) < .05 and abs(cuts[1] - 4) < .05
        pairs = breakdown.cut_pairs(d / "t.mp4", cuts)
        assert len(pairs) == 4
        assert pairs[0][1].getpixel((9, 9))[0] > 150 and pairs[1][1].getpixel((9, 9))[2] > 150  # red, then blue
        assert len(breakdown.contact_sheets(frames * 3, d)) == 2  # 36 frames, 24 per sheet
        assert sound.read_audio(d / "t.mp4") is None


def test_clean_stays_inside_root():
    with tempfile.TemporaryDirectory() as d:
        root, outside = Path(d) / "root", Path(d) / "outside"
        (root / "run").mkdir(parents=True)
        outside.mkdir()
        try:
            breakdown.clean(outside, root=root)
        except ValueError:
            pass
        else:
            raise AssertionError("deleted a folder outside the root")
        assert outside.exists()
        breakdown.clean(root / "run", root=root)
        assert root.exists() and not (root / "run").exists()


def test_tempo_and_merge():
    y = np.random.default_rng(0).normal(0, .001, 16000 * 12)
    for i in range(24):  # clicks at 120 BPM
        y[i * 8000:i * 8000 + 200] += .5
    bpm, confidence = sound.tempo(y)
    assert bpm in (60, 120) and confidence > .3
    events = [{"label": "Dog", "start": 4, "end": 6, "confidence": .4}, {"label": "Dog", "start": 3, "end": 5, "confidence": .6}]
    assert sound.merge(events) == [{"label": "Dog", "start": 3, "end": 6, "confidence": .6}]


if __name__ == "__main__":
    test_stamp()
    test_frames_and_cuts()
    test_clean_stays_inside_root()
    test_tempo_and_merge()
    print("ok")
