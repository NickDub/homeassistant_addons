"""X-C1 power button decoding.

The board does not expose a plain push button: it raises the SHUTDOWN line for a
duration that encodes the action (same thresholds as the vendor x-c1-pwr.sh):
  200 ms..600 ms  -> reboot
  > 600 ms        -> shutdown
Shorter pulses are treated as glitches.
"""

import logging
import threading
import time

log = logging.getLogger("button")

REBOOT = "reboot"
SHUTDOWN = "shutdown"

REBOOT_MIN_S = 0.2
SHUTDOWN_MIN_S = 0.6
POLL_INTERVAL_S = 0.02


class PulseDecoder:
    def __init__(self):
        self._start = None
        self._fired = False

    def update(self, level, now):
        """Feed the line level; returns REBOOT / SHUTDOWN once an action is decided"""
        if level:
            if self._start is None:
                self._start = now
                self._fired = False
            elif not self._fired and now - self._start > SHUTDOWN_MIN_S:
                self._fired = True
                return SHUTDOWN
            return None

        start, fired = self._start, self._fired
        self._start = None
        self._fired = False
        if start is not None and not fired and now - start > REBOOT_MIN_S:
            return REBOOT
        return None


class ButtonWatcher(threading.Thread):
    def __init__(self, gpio, pin, callback, stop_event):
        super().__init__(name="button", daemon=True)
        self._gpio = gpio
        self._pin = pin
        self._callback = callback
        self._stop_event = stop_event
        self._decoder = PulseDecoder()

    def run(self):
        while not self._stop_event.is_set():
            try:
                action = self._decoder.update(self._gpio.read(self._pin), time.monotonic())
                if action:
                    log.info("Power button action: %s", action)
                    self._callback(action)
            except Exception:
                log.exception("Button handling failed")
            self._stop_event.wait(POLL_INTERVAL_S)
