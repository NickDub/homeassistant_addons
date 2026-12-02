"""Fan control: temperature curve with hysteresis, auto/manual modes, PWM output"""

import json
import logging
import threading

log = logging.getLogger("fan")

MODE_AUTO = "auto"
MODE_MANUAL = "manual"
DEFAULT_MANUAL_SPEED = 50


class FanCurve:
    """Step curve: a speed applies once temp is strictly above its threshold"""

    def __init__(self, points, hysteresis=0):
        self.points = sorted(points)
        self.hysteresis = hysteresis

    def speed_for(self, temp):
        speed = 0
        for threshold, value in self.points:
            if temp > threshold:
                speed = max(speed, value)
        return speed

    def next_speed(self, current, temp):
        """Ramp up immediately, ramp down only once temp is `hysteresis` below the step"""
        target = self.speed_for(temp)
        if target >= current:
            return target
        return min(current, self.speed_for(temp + self.hysteresis))


class FanController:
    def __init__(self, gpio, pin, frequency, curve, state_path=None):
        self._gpio = gpio
        self._pin = pin
        self._frequency = frequency
        self._curve = curve
        self._state_path = state_path
        self._lock = threading.Lock()
        self.mode = MODE_AUTO
        self.manual_target = 0  # speed used in manual mode, 0 = off
        self.last_manual = DEFAULT_MANUAL_SPEED  # speed restored when switched back on
        self.speed = 0
        self._load_state()
        gpio.claim_output(pin, 0)

    def _load_state(self):
        if not self._state_path:
            return
        try:
            with open(self._state_path, encoding="utf-8") as f:
                state = json.load(f).get("fan", {})
        except (OSError, ValueError):
            return
        if state.get("mode") in (MODE_AUTO, MODE_MANUAL):
            self.mode = state["mode"]
        self.manual_target = _clamp(state.get("manual_target", 0))
        self.last_manual = _clamp(state.get("last_manual", DEFAULT_MANUAL_SPEED)) or DEFAULT_MANUAL_SPEED

    def _save_state(self):
        if not self._state_path:
            return
        state = {"mode": self.mode, "manual_target": self.manual_target, "last_manual": self.last_manual}
        try:
            with open(self._state_path, "w", encoding="utf-8") as f:
                json.dump({"fan": state}, f)
        except OSError as err:
            log.warning("Cannot persist fan state: %s", err)

    def _apply(self, speed):
        self._gpio.pwm(self._pin, self._frequency, speed)
        self.speed = speed

    def set_auto(self):
        with self._lock:
            self.mode = MODE_AUTO
            self._save_state()
        log.info("Fan mode: auto")

    def set_manual(self, percent):
        percent = _clamp(percent)
        with self._lock:
            self.mode = MODE_MANUAL
            self.manual_target = percent
            if percent > 0:
                self.last_manual = percent
            self._save_state()
            self._apply(percent)
        log.info("Fan mode: manual at %d%%", percent)

    def tick(self, temp):
        """Apply the speed matching the current mode; returns the effective speed"""
        with self._lock:
            if self.mode == MODE_MANUAL:
                target = self.manual_target
            elif temp is None:
                target = 100  # fail safe when the sensor cannot be read
            else:
                target = self._curve.next_speed(self.speed, temp)
            if target != self.speed:
                log.info("Fan speed %d%% -> %d%% (CPU %s)", self.speed, target,
                         "n/a" if temp is None else f"{temp:.1f}C")
                self._apply(target)
            return self.speed


def _clamp(value):
    return max(0, min(100, int(value)))
