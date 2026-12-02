"""Screens shown on the OLED. Each one draws a full frame from a shared Context."""

import math
import re
import time
from dataclasses import dataclass

from system_info import format_size, format_uptime
from ui import HEIGHT, ICON_W, ROWS, WIDTH

DEFAULT_STATIC_TEXT = "{hostname} - {ip}"
PLACEHOLDER = re.compile(r"\{([a-z_.]+)\}")
BAR_TEXT_W = 36


@dataclass
class Context:
    stats: object
    fan_speed: int = None
    fan_mode: str = ""
    cfg: object = None

    def temperature(self, precision=1):
        temp = self.stats.temperature
        if temp is None:
            return "--"
        if self.cfg and self.cfg.temperature_unit == "F":
            return f"{temp * 9 / 5 + 32:.{precision}f}°F"
        return f"{temp:.{precision}f}°C"

    def values(self):
        stats = self.stats
        return {
            "hostname": stats.hostname, "ip": stats.ip,
            "uptime": format_uptime(stats.uptime_s),
            "temperature": self.temperature(), "cpu": f"{stats.cpu:.0f}%",
            "memory": f"{stats.memory:.0f}%", "disk": f"{stats.disk:.0f}%",
            "fan_speed": "--" if self.fan_speed is None else f"{self.fan_speed}%",
            "fan_mode": self.fan_mode,
            "os_version": stats.os_version, "core_version": stats.core_version,
            "hassio.os.version": stats.os_version, "hassio.core.version": stats.core_version,
            "datetime": time.strftime(self.cfg.datetime_format if self.cfg else "%d/%m/%Y %H:%M:%S"),
        }

    def render_text(self, template):
        """Replace {placeholders}; unknown ones are left untouched"""
        values = self.values()
        return PLACEHOLDER.sub(lambda m: str(values.get(m.group(1), m.group(0))), template)


class Screen:
    name = ""
    title = ""
    icon = ""
    show_dots = True  # page indicator in the header

    def __init__(self, cfg):
        self.cfg = cfg

    def header(self, canvas):
        canvas.icon(0, ROWS[0], self.icon)
        canvas.text(ICON_W, ROWS[0], self.title, style="bold")

    def row(self, canvas, index, icon, text, elapsed):
        canvas.icon(0, ROWS[index], icon)
        canvas.marquee(ICON_W, ROWS[index], WIDTH - ICON_W, text, elapsed)

    def bar_row(self, canvas, index, icon, percent):
        canvas.icon(0, ROWS[index], icon)
        canvas.bar(ICON_W, ROWS[index] + 2, WIDTH - ICON_W - BAR_TEXT_W, 11, percent)
        canvas.text(WIDTH, ROWS[index], f"{percent:.0f}%", anchor="r")

    def draw(self, canvas, ctx, elapsed):
        raise NotImplementedError

    def done(self, elapsed, duration):
        return elapsed >= duration


class ScrollingScreen(Screen):
    """Loops its text across the screen, and ends on the first complete pass
    after `duration`"""

    show_dots = False

    def __init__(self, cfg):
        super().__init__(cfg)
        self._period = None

    def scroll(self, canvas, text, elapsed):
        self._period = canvas.scroll_period(text)
        canvas.sine_text(text, elapsed % self._period, self.cfg.scroll_amplitude)

    def done(self, elapsed, duration):
        if self._period is None:
            return elapsed >= duration
        return elapsed >= max(1, math.ceil(duration / self._period)) * self._period


class StaticScreen(ScrollingScreen):
    name = "static"

    def draw(self, canvas, ctx, elapsed):
        text = ctx.render_text(self.cfg.static_text or DEFAULT_STATIC_TEXT)
        if self.cfg.static_text_scroll and canvas.text_width(text) > WIDTH:
            self.scroll(canvas, text, elapsed)
        else:
            canvas.wrapped_text(text)


class NetworkScreen(Screen):
    name = "network"
    title = "NETWORK"
    icon = "network"

    def draw(self, canvas, ctx, elapsed):
        stats = ctx.stats
        self.header(canvas)
        self.row(canvas, 1, "server", stats.hostname, elapsed)
        self.row(canvas, 2, "at", stats.ip, elapsed)
        link = " ".join(part for part in (stats.iface, stats.iface_type) if part)
        if link:
            self.row(canvas, 3, "wifi" if stats.iface_type == "wireless" else "ethernet", link, elapsed)


class CpuScreen(Screen):
    name = "cpu"
    title = "CPU"
    icon = "chip"

    def draw(self, canvas, ctx, elapsed):
        stats = ctx.stats
        self.header(canvas)
        self.bar_row(canvas, 1, "gauge", stats.cpu)
        self.row(canvas, 2, "thermometer", ctx.temperature(), elapsed)
        self.row(canvas, 3, "bolt", f"{stats.load:.2f} {stats.load5:.2f} {stats.load15:.2f}", elapsed)


class MemoryScreen(Screen):
    name = "memory"
    title = "MEMORY"
    icon = "memory"

    def draw(self, canvas, ctx, elapsed):
        stats = ctx.stats
        self.header(canvas)
        self.row(canvas, 1, "stack",
                 f"{format_size(stats.memory_used)}/{format_size(stats.memory_total)}", elapsed)
        self.bar_row(canvas, 2, "pie", stats.memory)
        swap = f"{format_size(stats.swap_used)}/{format_size(stats.swap_total)}" if stats.swap_total else "none"
        self.row(canvas, 3, "sync", f"Swap {swap}", elapsed)


class StorageScreen(Screen):
    name = "storage"
    title = "STORAGE"
    icon = "disk"

    def draw(self, canvas, ctx, elapsed):
        stats = ctx.stats
        self.header(canvas)
        self.row(canvas, 1, "stack",
                 f"{format_size(stats.disk_used)}/{format_size(stats.disk_total)}", elapsed)
        self.bar_row(canvas, 2, "pie", stats.disk)
        self.row(canvas, 3, "sdcard", f"Free {format_size(stats.disk_free)}", elapsed)


class FanScreen(Screen):
    name = "fan"
    title = "FAN"
    icon = "fan"

    def draw(self, canvas, ctx, elapsed):
        self.header(canvas)
        if ctx.fan_speed is None:
            self.row(canvas, 1, "alert", "Disabled", elapsed)
            return
        self.bar_row(canvas, 1, "wind", ctx.fan_speed)
        self.row(canvas, 2, "sync", ctx.fan_mode.capitalize(), elapsed)
        step = self.next_step(ctx)
        if step:
            self.row(canvas, 3, "thermometer", f"{step[1]}% >{step[0]}°C", elapsed)

    def next_step(self, ctx):
        """Next curve step above the current speed, only meaningful in auto mode"""
        if ctx.fan_mode != "auto":
            return None
        higher = [(temp, speed) for temp, speed in sorted(ctx.cfg.fan_curve) if speed > ctx.fan_speed]
        return higher[0] if higher else None


class SystemScreen(Screen):
    name = "system"
    title = "SYSTEM"
    icon = "home"

    def draw(self, canvas, ctx, elapsed):
        stats = ctx.stats
        self.header(canvas)
        if stats.os_version or stats.core_version:
            os_version = stats.os_version + ("*" if stats.os_update else "")
            core_version = stats.core_version + ("*" if stats.core_update else "")
            self.row(canvas, 1, "terminal", f"OS {os_version}", elapsed)
            self.row(canvas, 2, "info", f"Core {core_version}", elapsed)
        else:
            self.row(canvas, 1, "alert", "Versions n/a", elapsed)
        self.row(canvas, 3, "hourglass", f"Up {format_uptime(stats.uptime_s)}", elapsed)


class ClockScreen(Screen):
    name = "clock"
    show_dots = False

    def draw(self, canvas, ctx, elapsed):
        canvas.text(WIDTH / 2, 8, time.strftime("%H:%M"), size=32, style="bold", anchor="m")
        canvas.text(WIDTH / 2, HEIGHT - 18, time.strftime("%d/%m/%Y"), anchor="m")


SCREENS = {cls.name: cls for cls in (
    NetworkScreen, CpuScreen, MemoryScreen,
    StorageScreen, FanScreen, SystemScreen, ClockScreen, StaticScreen,
)}
