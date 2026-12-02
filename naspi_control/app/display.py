"""Display manager: rotates screens on a ~10 fps loop with per-screen duration and limit"""

import logging
import threading
import time
from dataclasses import dataclass

from screens import SCREENS, Context
from ui import ICON_W, ROWS, WIDTH, Canvas, Fonts

log = logging.getLogger("display")

FRAME_S = 0.1
FALLBACK_SCREEN = "system"
DOT_SPACING = 6


@dataclass
class Entry:
    name: str
    duration: int
    remaining: int = None  # None = unlimited


def build_entries(cfg):
    entries = []
    for item in cfg.screens:
        name = str(item.get("name", "")).lower()
        if name not in SCREENS:
            log.warning("Unknown screen '%s' ignored", name)
            continue
        entries.append(Entry(name, item.get("duration") or cfg.default_duration, item.get("limit") or None))
    return entries or [Entry(FALLBACK_SCREEN, cfg.default_duration)]


class DisplayManager(threading.Thread):
    def __init__(self, panel, cfg, get_context, stop_event):
        super().__init__(name="display", daemon=True)
        self._panel = panel
        self._cfg = cfg
        self._get_context = get_context
        self._stop_event = stop_event
        self._canvas = Canvas(Fonts(cfg.font))
        self._entries = build_entries(cfg)
        self._index = -1
        self._entry = None
        self._screen = None
        self._screen_started = 0.0
        self._overlay = None
        self._lock = threading.Lock()
        self._failing = False

    def show_message(self, icon, lines, seconds=None):
        """Replace the rotation with a notice (until cleared when seconds is None)"""
        until = None if seconds is None else time.monotonic() + seconds
        with self._lock:
            self._overlay = (icon, lines, until)

    def _advance(self, now):
        if self._entry and self._entry.remaining == 0:
            self._entries.remove(self._entry)
            self._index -= 1
            if not self._entries:
                log.info("All screen limits reached, falling back to '%s'", FALLBACK_SCREEN)
                self._entries = [Entry(FALLBACK_SCREEN, self._cfg.default_duration)]
        self._index = (self._index + 1) % len(self._entries)
        self._entry = self._entries[self._index]
        if self._entry.remaining is not None:
            self._entry.remaining -= 1
        self._screen = SCREENS[self._entry.name](self._cfg)
        self._screen_started = now

    def _draw_overlay(self, icon, lines):
        canvas = self._canvas
        canvas.icon(WIDTH // 2 - 12, 4, icon, size=24)
        top = 32 if len(lines) == 1 else 28
        for index, line in enumerate(lines[:2]):
            canvas.text(WIDTH / 2, top + index * 16, line, anchor="m", style="bold" if index == 0 else "regular")

    def _draw_dots(self, screen):
        count = len(self._entries)
        room = WIDTH - ICON_W - canvas_title_width(self._canvas, screen) - 6
        if count < 2 or count * DOT_SPACING > room:
            return
        x = WIDTH - count * DOT_SPACING
        for index in range(count):
            box = (x + index * DOT_SPACING, ROWS[0] + 6, x + index * DOT_SPACING + 3, ROWS[0] + 9)
            self._canvas.draw.rectangle(box, fill=255 if index == self._index else 0, outline=255)

    def _frame(self):
        now = time.monotonic()
        canvas = self._canvas
        canvas.clear()

        with self._lock:
            overlay = self._overlay
            if overlay and overlay[2] is not None and now >= overlay[2]:
                overlay = self._overlay = None
        if overlay:
            self._draw_overlay(overlay[0], overlay[1])
            return

        ctx = self._get_context()
        if ctx is None:
            return
        if self._screen is None or self._screen.done(now - self._screen_started, self._entry.duration):
            self._advance(now)
        self._screen.draw(canvas, ctx, now - self._screen_started)
        if self._screen.show_dots:
            self._draw_dots(self._screen)

    def _push(self):
        try:
            self._panel.show(self._canvas.image)
            if self._failing:
                log.info("OLED recovered")
            self._failing = False
        except OSError as err:
            if not self._failing:
                log.warning("OLED write failed: %s", err)
            self._failing = True

    def run(self):
        while not self._stop_event.is_set():
            try:
                self._frame()
                self._push()
            except Exception:
                log.exception("Display frame failed")
            self._stop_event.wait(FRAME_S)

    def finish(self, text=None):
        """Stop rendering; leave `text` (or a blank screen) on the panel"""
        self._stop_event.set()
        if self.is_alive():
            self.join(timeout=2)
        self._canvas.clear()
        if text:
            self._canvas.wrapped_text(text)
        self._push()


def canvas_title_width(canvas, screen):
    return canvas.text_width(screen.title, style="bold")
