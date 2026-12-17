# video-breakdown

A small Claude Code skill that lets the agent actually watch a short video. Give it a TikTok, Reels, YouTube or X link and it gets back three things it can read:

- **transcript.md**: the speech with timestamps, transcribed on your machine with faster-whisper
- **contact-01.jpg, contact-02.jpg, …**: a frame every 2 seconds on a grid, each one labeled `m:ss`
- **meta.json**: caption, uploader, date and the public counters

I use it to study why a short video holds attention: what is on screen in the first three seconds, where the cut lands, what the caption adds. The agent reads the contact sheets as images, so it sees on-screen text and framing, not just the words.

The video file is deleted as soon as the frames and transcript are out. Only the last run's output stays on disk, and `--clean` removes that too.

## Install

```
pip install -r requirements.txt
```

The first run downloads the Whisper `small` model (about 460 MB) from Hugging Face. Use `--model base` for a smaller, rougher one.

To use it as a Claude Code skill, copy this folder to `.claude/skills/video-breakdown/` in your project (or `~/.claude/skills/` for all projects). `SKILL.md` tells the agent when and how to run it.

## Run by hand

```
python breakdown.py "https://www.youtube.com/shorts/<id>"
python breakdown.py "<link>" --every 1 --model medium
python breakdown.py --clean
```

## Test

```
python test_breakdown.py
```

The tests build contact sheets from blank frames, so they need no network and no model.

## What it won't do

No logins, no private posts, no comment scraping, no bulk downloads. If a site blocks yt-dlp, `SKILL.md` describes a manual fallback through the page's embed URL. Respect the platform's terms and the creator's copyright: summarize, don't republish.

## License

MIT
