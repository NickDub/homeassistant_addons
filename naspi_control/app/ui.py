"""Drawing toolkit: fonts, Line Awesome icons, progress bars, clipped marquee and sine scroller"""

import math
import os

from PIL import Image, ImageDraw, ImageFont

FONT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")
FAMILIES = {"PixelOperator": ("PixelOperator.ttf", "PixelOperator-Bold.ttf"),
            "DotMatrix": ("DotMatrix.ttf", "DotMatrix-Bold.ttf")}
ICON_FONT = "lineawesome-webfont.ttf"

ICONS = {
    "home": 0xF015, "network": 0xF0E8, "server": 0xF1C0, "at": 0xF1FA,
    "disk": 0xF0A0, "sdcard": 0xF7C2, "pie": 0xF200, "memory": 0xF538,
    "chip": 0xF2DB, "hourglass": 0xF2F2, "gauge": 0xF3FD, "thermometer": 0xF2C9,
    "wifi": 0xF1EB, "fan": 0xF863, "power": 0xF011, "clock": 0xF017,
    "sync": 0xF021, "stack": 0xF550, "wind": 0xF72E, "bolt": 0xF0E7, "ethernet": 0xF796, "terminal": 0xF120, "info": 0xF129, "calendar": 0xF073, "alert": 0xF071,
}

WIDTH = 128
HEIGHT = 64
ROW_H = 16
ICON_W = 20  # icon column width, text starts after it
ROWS = (0, 16, 32, 48)
SCROLL_PX_PER_S = 60
MARQUEE_PAUSE_S = 1.0


class Fonts:
    def __init__(self, family="PixelOperator"):
        regular, bold = FAMILIES.get(family, FAMILIES["PixelOperator"])
        self._files = {"regular": regular, "bold": bold, "icon": ICON_FONT}
        self._cache = {}

    def get(self, size=16, style="regular"):
        key = (size, style)
        if key not in self._cache:
            path = os.path.join(FONT_DIR, self._files[style])
            self._cache[key] = ImageFont.truetype(path, size)
        return self._cache[key]


class Canvas:
    def __init__(self, fonts):
        self.fonts = fonts
        self.width = WIDTH
        self.height = HEIGHT
        self.image = Image.new("1", (WIDTH, HEIGHT))
        self.draw = ImageDraw.Draw(self.image)

    def clear(self):
        self.draw.rectangle((0, 0, self.width, self.height), fill=0)

    def text_width(self, text, size=16, style="regular"):
        return self.draw.textlength(text, font=self.fonts.get(size, style))

    def text(self, x, y, text, size=16, style="regular", anchor="l"):
        """Draw text; anchor 'l' = x is the left edge, 'r' = right edge, 'm' = centre"""
        width = self.text_width(text, size, style)
        if anchor == "r":
            x -= width
        elif anchor == "m":
            x -= width / 2
        self.draw.text((x, y), text, font=self.fonts.get(size, style), fill=255)

    def icon(self, x, y, name, size=16):
        self.draw.text((x, y), chr(ICONS[name]), font=self.fonts.get(size, "icon"), fill=255)

    def bar(self, x, y, width, height, percent):
        percent = max(0.0, min(100.0, percent))
        self.draw.rectangle((x, y, x + width - 1, y + height - 1), outline=255, fill=0)
        inner = int((width - 4) * percent / 100)
        if inner > 0:
            self.draw.rectangle((x + 2, y + 2, x + 1 + inner, y + height - 3), fill=255)

    def marquee(self, x, y, width, text, elapsed, size=16, style="regular"):
        """Text clipped to `width`; scrolls back and forth when it does not fit"""
        font = self.fonts.get(size, style)
        text_w = int(self.draw.textlength(text, font=font))
        strip = Image.new("1", (width, ROW_H))
        offset = 0
        if text_w > width:
            overflow = text_w - width
            travel = overflow / SCROLL_PX_PER_S
            cycle = 2 * (travel + MARQUEE_PAUSE_S)
            phase = elapsed % cycle
            if phase < MARQUEE_PAUSE_S:
                offset = 0
            elif phase < MARQUEE_PAUSE_S + travel:
                offset = (phase - MARQUEE_PAUSE_S) * SCROLL_PX_PER_S
            elif phase < 2 * MARQUEE_PAUSE_S + travel:
                offset = overflow
            else:
                offset = overflow - (phase - 2 * MARQUEE_PAUSE_S - travel) * SCROLL_PX_PER_S
        ImageDraw.Draw(strip).text((-int(offset), 0), text, font=font, fill=255)
        self.image.paste(strip, (x, y))

    def scroll_period(self, text):
        """Seconds a text needs to cross the whole screen"""
        return (self.width + self.text_width(text)) / SCROLL_PX_PER_S

    def sine_text(self, text, elapsed, amplitude=6, size=16):
        """Draw text travelling right to left on a sine wave"""
        font = self.fonts.get(size)
        x = self.width - elapsed * SCROLL_PX_PER_S
        base = (self.height - size) // 2
        for char in text:
            char_w = self.draw.textlength(char, font=font)
            if -char_w <= x <= self.width:
                y = base + math.floor(amplitude * math.sin(x / self.width * 2 * math.pi))
                self.draw.text((x, y), char, font=font, fill=255)
            x += char_w

    def wrapped_text(self, text, size=16, style="regular"):
        """Word-wrap `text` and centre the block on the screen"""
        font = self.fonts.get(size, style)
        lines, current = [], ""
        for word in text.split():
            candidate = f"{current} {word}".strip()
            if self.draw.textlength(candidate, font=font) <= self.width or not current:
                current = candidate
            else:
                lines.append(current)
                current = word
        lines.append(current)
        lines = lines[: self.height // size]
        top = (self.height - len(lines) * size) // 2
        for index, line in enumerate(lines):
            self.text(self.width / 2, top + index * size, line, size, style, anchor="m")
