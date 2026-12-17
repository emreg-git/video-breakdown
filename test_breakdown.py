"""Offline checks: no network, no Whisper model. Run: python -m pytest -q  (or python test_breakdown.py)"""
import tempfile
from pathlib import Path

from PIL import Image

from breakdown import contact_sheets, stamp


def test_stamp():
    assert stamp(0) == "0:00.0"
    assert stamp(75.25) == "1:15.2"


def test_contact_sheets_paginate_and_size():
    items = [(i * 2.0, Image.new("RGB", (1080, 1920), "white")) for i in range(23)]
    with tempfile.TemporaryDirectory() as d:
        paths = contact_sheets(items, Path(d))
        assert [p.name for p in paths] == ["contact-01.jpg", "contact-02.jpg"]
        sizes = []
        for p in paths:
            with Image.open(p) as img:  # close the file, or Windows can't delete the temp dir
                sizes.append(img.size)
        assert sizes[0] == (5 * 320, 4 * 568)  # full page: 5 x 4 vertical frames
        assert sizes[1] == (5 * 320, 1 * 568)  # 3 leftover frames fit on one row


if __name__ == "__main__":
    test_stamp()
    test_contact_sheets_paginate_and_size()
    print("ok")
