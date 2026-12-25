# video-breakdown

A Claude Code skill for taking short videos apart. Give it a TikTok, Reels, YouTube or X link, or a file on your computer, and the agent gets files it can open:

- **transcript.md**: the speech with timestamps, transcribed on your machine with faster-whisper. Lines the model is unsure about are marked.
- **hook-01.jpg**: the first three seconds at five frames per second
- **contact-01.jpg, contact-02.jpg, …**: a frame every half second on a grid, each one labeled with its time (videos over 200 seconds get 400 frames in total)
- **cuts-01.jpg, …**: the frame before and after each likely shot change
- **frames/**: the same frames at full size, for small on-screen text
- **measures.json**: speaking pace, pauses, motion, brightness, music level and likely sound effects
- **meta.json**: caption, uploader, date and the public counters, when the link comes from a site that has them

I use it to take short videos apart shot by shot: what is on screen in the first three seconds, where the cut lands, how loud the music sits under the voice. `REPORT.md` is the template I follow, with ten sections and a rule to keep what was measured apart from what is a guess.

A downloaded video is deleted as soon as the run is done. Your own files are only read. The output stays in your temp folder until you run `--clean`.

## Install

You need Python 3.11.4 or newer.

```
pip install -r requirements.txt
```

The first run downloads the Whisper `small` model (about 460 MB) from Hugging Face and two sound models (about 150 MB) from the [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) releases. Skip the sound models with `--no-sound`, or use `--model base` for a smaller, rougher transcript.

To use it as a Claude Code skill, copy this folder to `.claude/skills/video-breakdown/` in your project (or `~/.claude/skills/` for all projects). `SKILL.md` tells the agent when and how to run it.

## Run by hand

```
python breakdown.py "https://www.youtube.com/shorts/<id>"
python breakdown.py my-video.mp4 --every 1 --model medium
python breakdown.py "<link>" --no-sound
python breakdown.py --clean
```

A 96-second video took about two and a half minutes on my laptop, on the CPU, while a second video was being processed.

## What it gets wrong

- Shot changes are candidates. A fast camera move can look like a cut, and a transition hidden in motion blur gets missed. That is why the before and after frames are there.
- Sound labels can be odd. In one test it named an effect "chicken" over boiling water. I mixed four known sounds under speech: it found the dog and the siren, and missed running water and a finger snap.
- Nothing here explains why a video got views. I compared 24 of them and found no editing trait that reliably told the popular ones apart.

## Test

```
python test_breakdown.py
```

The tests make a tiny video of three colors, so they need no network and no model.

## What it won't do

No logins, no private posts, no comment scraping. A playlist or a post with several videos gives you the first video only. If a site blocks yt-dlp, `SKILL.md` describes a manual fallback through the page's embed URL. Follow the platform's terms, and don't repost someone else's video or transcript.

## License

MIT for the code in this repository. The models are downloaded from their own projects and keep their own licenses.
