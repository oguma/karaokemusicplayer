# Karaoke Music Player

A terminal karaoke player with real-time key change and lyrics display.

Built with [Textual](https://github.com/Textualize/textual) and python-vlc.

![Screenshot](screenshot.png)

## Features

- **Key change** (-6 to +6 semitones) with instant switching
- **Lyrics display** in a scrollable panel alongside playback controls
- **Progress bar** with elapsed/total time
- **Volume control** (0-150%)
- **Pitch indicators** showing which variants are pre-generated and which key is active
- Pitch-shifted audio is generated on first use via ffmpeg's `rubberband` filter, then cached

## Requirements

- Python 3.10+
- [Textual](https://pypi.org/project/textual/)
- [python-vlc](https://pypi.org/project/python-vlc/) + VLC media player installed
- ffmpeg with the `rubberband` filter (`ffmpeg-filter-rubberband` or equivalent)

Install Python dependencies:

```
pip install textual python-vlc
```

## Usage

```
python karaokemusicplayer.py [directory]
```

The `directory` argument is relative to the app directory. Defaults to `music/`.

Each music directory holds one song: one audio file (MP3, FLAC, OGG, WAV, M4A, etc.)
and an optional `.txt` file with the same stem for lyrics.

Example layout:

```
music/
  mysong.mp3
  mysong.txt
```

Pitch-shifted variants (`mysong_p1.mp3` ... `mysong_p6.mp3`, `mysong_m1.mp3` ... `mysong_m6.mp3`)
are generated automatically on demand and cached in the same directory.

## Key Bindings

| Key | Action |
|-----|--------|
| Space | Play / Pause |
| End | Key +1 semitone |
| Home | Key -1 semitone |
| 0 | Reset key to original |
| PgUp | Volume +5% |
| PgDn | Volume -5% |
| Right | Seek forward 5s |
| Left | Seek back 5s |
| Up | Scroll lyrics up |
| Down | Scroll lyrics down |
| Ctrl+Q | Quit |
