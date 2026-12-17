---
name: video-breakdown
description: Understand a shared social video (TikTok, Instagram Reels, YouTube, X, Vimeo and others) end to end. Transcribes the audio locally, lays frames out on timestamped contact sheets, and reads the caption and counters. Use when the user shares a video link or asks to "break down this video", "get the script" or "what happens in this video".
---

# Video breakdown

The video is processed on this machine and the media file is deleted when the run ends. No logins, no comment scraping, no bulk downloads.

## Steps
1. Run from the folder that holds this skill:
   ```
   python breakdown.py "<link>" [--every 2] [--model small]
   ```
   If a site fails, update yt-dlp first: `python -m pip install -U --pre yt-dlp`. The last line of output is JSON with `folder`, `duration_s`, `language`, `segments`, `contact_sheets`.
2. In `folder`:
   - `transcript.md`: timestamped speech (faster-whisper, local, language auto-detected).
   - `contact-NN.jpg`: up to 20 frames per sheet, `m:ss` label in the top-left corner. Open every sheet.
   - `meta.json`: title, caption, uploader, date, view/like/comment counts.
3. Read speech, picture and caption together. On-screen text is read from the frames; if it is too small, lower `--every` or open a single frame larger.
4. Write up what the user asked for. Separate what you saw (with timestamps) from why you think it works, and mark the second as a guess.
5. Clean up: `python breakdown.py --clean`.

## Fallbacks
- yt-dlp can't open the page (login wall, private post): open the embed page in a browser (Instagram `/reel/<id>/embed/captioned/`, TikTok `/embed/<id>`), read `document.querySelector('video').currentSrc` and pass that media URL to the script.
- No media URL either: look at frames in the browser only, and say the audio was not heard.

## Limits
- Private accounts, paywalls and login-gated files are out of scope.
- The transcript is automatic. Check names, numbers and technical terms against the frames or the caption.
- Copyright: quote at most one short line in your answer and summarize the rest. The full transcript stays in the local output folder.
