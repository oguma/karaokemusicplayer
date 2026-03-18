"""Karaoke Music Player - Key/pitch change and lyrics display.

Pre-generates pitch-shifted audio files (-6 to +6 semitones) using ffmpeg's
rubberband filter, then switches between them for instant key changes.
Each music directory contains one song (original + lyrics .txt).
"""

from __future__ import annotations

import argparse
import math
import subprocess
from pathlib import Path

import vlc
from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Footer, Header, Label, ProgressBar, Static

APP_DIR = Path(__file__).parent
AUDIO_EXTENSIONS = {".mp3", ".flac", ".ogg", ".wav", ".m4a", ".aac", ".wma", ".opus", ".aiff"}
PITCH_MIN, PITCH_MAX = -6, 6
PITCH_RANGE = range(PITCH_MIN, PITCH_MAX + 1)
_PITCH_SUFFIXES = {f"_p{n}" for n in range(1, PITCH_MAX + 1)} | {f"_m{n}" for n in range(1, abs(PITCH_MIN) + 1)}


def _is_generated(stem: str) -> bool:
    return any(stem.endswith(s) for s in _PITCH_SUFFIXES)


def find_original_audio(directory: Path) -> Path | None:
    """Return the single original audio file, skipping generated pitch variants."""
    if not directory.is_dir():
        return None
    for f in sorted(directory.iterdir()):
        if f.is_file() and f.suffix.lower() in AUDIO_EXTENSIONS and not _is_generated(f.stem):
            return f
    return None


def pitched_path(original: Path, semitones: int) -> Path:
    if semitones == 0:
        return original
    suffix = f"_p{semitones}" if semitones > 0 else f"_m{abs(semitones)}"
    return original.with_stem(original.stem + suffix)


def generate_pitched_file(original: Path, semitones: int) -> Path:
    out = pitched_path(original, semitones)
    if out.exists():
        return out
    ratio = math.pow(2, semitones / 12)
    subprocess.run(
        [
            "ffmpeg", "-y", "-i", str(original),
            "-af", f"rubberband=pitch={ratio:.6f}",
            "-c:a", "libmp3lame", "-q:a", "2",
            str(out),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=True,
    )
    return out


def format_time(ms: int) -> str:
    if ms <= 0:
        return "00:00"
    s = ms // 1000
    return f"{s // 60:02d}:{s % 60:02d}"


def load_lyrics(audio_path: Path) -> str:
    txt_path = audio_path.with_suffix(".txt")
    if txt_path.is_file():
        return txt_path.read_text(encoding="utf-8")
    # Fallback: pick any .txt file in the same directory
    for f in sorted(audio_path.parent.iterdir()):
        if f.is_file() and f.suffix.lower() == ".txt":
            return f.read_text(encoding="utf-8")
    return ""


# -- Player -------------------------------------------------------------------


class Player:
    """VLC audio player."""

    _STATE_NAMES = {
        vlc.State.NothingSpecial: "stopped",
        vlc.State.Opening: "opening",
        vlc.State.Buffering: "buffering",
        vlc.State.Playing: "playing",
        vlc.State.Paused: "paused",
        vlc.State.Stopped: "stopped",
        vlc.State.Ended: "ended",
        vlc.State.Error: "error",
    }

    def __init__(self) -> None:
        self._instance = vlc.Instance("--no-video")
        self._vlc = self._instance.media_player_new()
        self._volume: int = 80
        self._ended: bool = False

        em = self._vlc.event_manager()
        em.event_attach(vlc.EventType.MediaPlayerEndReached, lambda e: setattr(self, "_ended", True))

    def has_ended(self) -> bool:
        if self._ended:
            self._ended = False
            return True
        return False

    def play(self, path: Path, seek_ms: int = 0) -> None:
        self._ended = False
        media = self._instance.media_new(str(path))
        if seek_ms > 0:
            media.add_option(f":start-time={seek_ms / 1000:.2f}")
        self._vlc.set_media(media)
        self._vlc.play()
        self._vlc.audio_set_volume(self._volume)

    def toggle_pause(self) -> None:
        if self.is_playing():
            self._vlc.pause()
        elif self._vlc.get_media() is not None:
            self._vlc.play()
            self._vlc.audio_set_volume(self._volume)

    def is_playing(self) -> bool:
        return self._vlc.is_playing() == 1

    @property
    def state(self) -> str:
        return self._STATE_NAMES.get(self._vlc.get_state(), "unknown")

    @property
    def position_ms(self) -> int:
        t = self._vlc.get_time()
        return max(0, t) if t is not None else 0

    @property
    def duration_ms(self) -> int:
        d = self._vlc.get_length()
        return max(0, d) if d is not None else 0

    def seek_relative(self, delta_ms: int) -> None:
        target = max(0, min(self.position_ms + delta_ms, self.duration_ms))
        self._vlc.set_time(target)

    @property
    def volume(self) -> int:
        return self._volume

    @volume.setter
    def volume(self, value: int) -> None:
        self._volume = max(0, min(150, value))
        self._vlc.audio_set_volume(self._volume)

    def release(self) -> None:
        self._vlc.stop()
        self._vlc.release()
        self._instance.release()


# -- Main App -----------------------------------------------------------------


class KaraokeMusicPlayer(App):
    TITLE = "Karaoke Music Player"
    SUB_TITLE = "Key change and lyrics"
    CSS_PATH = "styles.tcss"

    BINDINGS = [
        Binding("space", "toggle_pause", "Play/Pause", priority=True),
        Binding("end", "pitch_up", "Key +1", priority=True),
        Binding("home", "pitch_down", "Key -1", priority=True),
        Binding("0", "pitch_reset", "Key Reset"),
        Binding("pageup", "volume_up", "Vol +", priority=True),
        Binding("pagedown", "volume_down", "Vol -", priority=True),
        Binding("right", "seek(5000)", "Fwd 5s", priority=True),
        Binding("left", "seek(-5000)", "Bwd 5s", priority=True),
        Binding("up", "scroll_lyrics_up", "Lyrics Up", priority=True),
        Binding("down", "scroll_lyrics_down", "Lyrics Down", priority=True),
        Binding("ctrl+q", "quit_app", "Quit", priority=True),
    ]

    def __init__(self, music_dir: Path | None = None) -> None:
        super().__init__()
        self._player = Player()
        self._track: Path | None = None
        self._pitch: int = 0
        self._initial_dir = music_dir
        self._generating: bool = False

    def compose(self) -> ComposeResult:
        yield Header()
        with Vertical(id="now-playing-panel"):
            yield Label("No track loaded", id="track-title")
            yield Label("Stopped", id="state-label")
            with Horizontal(id="time-row"):
                yield Label("00:00", id="time-current")
                yield ProgressBar(total=100, show_eta=False, show_percentage=False, id="progress-bar")
                yield Label("00:00", id="time-total")
            yield Label("Volume: 80%", id="volume-display")
            with Horizontal(id="pitch-indicators"):
                for n in PITCH_RANGE:
                    yield Label(f"{n:+d}" if n != 0 else " 0", id=f"ind-{n}", classes="pitch-ind")
        with VerticalScroll(id="lyrics-panel"):
            yield Static("Lyrics", id="lyrics-header")
            yield Static("", id="lyrics-text")
        yield Static(
            "space=Play/Pause  Home/End=Key  0=Reset  "
            "PgUp/PgDn=Vol  left/right=Seek  up/down=Lyrics  ctrl+q=Quit",
            id="shortcuts-help",
        )
        yield Footer()

    def on_mount(self) -> None:
        self.set_interval(0.25, self._tick)
        target = self._initial_dir if self._initial_dir and self._initial_dir.is_dir() else APP_DIR / "music"
        if target.is_dir():
            self._load_directory(target)

    # -- periodic UI refresh --

    def _tick(self) -> None:
        if self._player.has_ended():
            self._play_current()
            return

        pos = self._player.position_ms
        dur = self._player.duration_ms
        self.query_one("#time-current", Label).update(format_time(pos))
        self.query_one("#time-total", Label).update(format_time(dur))
        self.query_one("#progress-bar", ProgressBar).update(
            progress=pos * 100 // dur if dur > 0 else 0, total=100
        )

        state = "generating" if self._generating else self._player.state
        state_labels = {
            "playing": "Playing", "paused": "Paused", "stopped": "Stopped",
            "opening": "Loading...", "generating": "Generating...",
        }
        self.query_one("#state-label", Label).update(state_labels.get(state, state.title()))

    # -- UI updates --

    def _refresh_track_ui(self) -> None:
        if self._track:
            self.query_one("#track-title", Label).update(self._track.stem)
            lyrics = load_lyrics(self._track)
            self.query_one("#lyrics-text", Static).update(lyrics if lyrics else "(no lyrics)")
        else:
            self.query_one("#track-title", Label).update("No track loaded")
            self.query_one("#lyrics-text", Static).update("")
        self._refresh_indicators()

    def _refresh_indicators(self) -> None:
        for n in PITCH_RANGE:
            ind = self.query_one(f"#ind-{n}", Label)
            ready = self._track is not None and (n == 0 or pitched_path(self._track, n).exists())
            active = n == self._pitch
            ind.set_class(ready, "-ready")
            ind.set_class(not ready, "-missing")
            ind.set_class(active and ready, "-active")

    # -- load / play --

    def _load_directory(self, path: Path) -> None:
        self._track = find_original_audio(path)
        if self._track:
            self._refresh_track_ui()
            self.notify(f"Loaded: {self._track.stem}")
        else:
            self.notify(f"No audio file found in {path.name}", severity="warning")

    def _play_current(self, seek_ms: int = 0) -> None:
        if self._track is None:
            return
        path = pitched_path(self._track, self._pitch)
        if path.exists():
            self._player.play(path, seek_ms=seek_ms)
            self._refresh_track_ui()
        else:
            self._generate_and_play(seek_ms)

    @work(thread=True)
    def _generate_and_play(self, seek_ms: int = 0) -> None:
        if self._track is None:
            return
        self._generating = True
        try:
            generate_pitched_file(self._track, self._pitch)
        finally:
            self._generating = False
        path = pitched_path(self._track, self._pitch)
        if path.exists():
            self.app.call_from_thread(self._player.play, path, seek_ms)
            self.app.call_from_thread(self._refresh_track_ui)

    # -- actions --

    def action_toggle_pause(self) -> None:
        if self._player.state == "stopped" and self._track:
            self._play_current()
        else:
            self._player.toggle_pause()

    def action_pitch_up(self) -> None:
        self._set_pitch(self._pitch + 1)

    def action_pitch_down(self) -> None:
        self._set_pitch(self._pitch - 1)

    def action_pitch_reset(self) -> None:
        self._set_pitch(0)

    def _set_pitch(self, new_pitch: int) -> None:
        new_pitch = max(PITCH_MIN, min(PITCH_MAX, new_pitch))
        if new_pitch == self._pitch:
            return
        was_active = self._player.is_playing() or self._player.state == "paused"
        pos = self._player.position_ms
        self._pitch = new_pitch
        self._refresh_indicators()
        if was_active:
            self._play_current(seek_ms=pos)

    def action_volume_up(self) -> None:
        self._player.volume += 5
        self.query_one("#volume-display", Label).update(f"Volume: {self._player.volume}%")

    def action_volume_down(self) -> None:
        self._player.volume -= 5
        self.query_one("#volume-display", Label).update(f"Volume: {self._player.volume}%")

    def action_scroll_lyrics_down(self) -> None:
        self.query_one("#lyrics-panel", VerticalScroll).scroll_down(animate=False)

    def action_scroll_lyrics_up(self) -> None:
        self.query_one("#lyrics-panel", VerticalScroll).scroll_up(animate=False)

    def action_seek(self, delta_ms: int = 5000) -> None:
        self._player.seek_relative(delta_ms)

    def action_quit_app(self) -> None:
        self._player.release()
        self.exit()

    def on_unmount(self) -> None:
        self._player.release()


def main() -> None:
    parser = argparse.ArgumentParser(description="Karaoke Music Player")
    parser.add_argument("directory", nargs="?", default="music",
                        help="Music directory (relative to app dir)")
    args = parser.parse_args()
    KaraokeMusicPlayer(music_dir=APP_DIR / args.directory).run()


if __name__ == "__main__":
    main()
