"""Thin GPIO wrapper over lgpio (character-device based, works inside a container)"""

import logging

log = logging.getLogger("gpio")


class Gpio:
    def __init__(self, chip=0):
        import lgpio

        self._lg = lgpio
        self._handle = lgpio.gpiochip_open(chip)

    def claim_output(self, pin, level=0):
        self._lg.gpio_claim_output(self._handle, pin, level)

    def claim_input(self, pin, pull_down=True):
        flags = self._lg.SET_PULL_DOWN if pull_down else 0
        self._lg.gpio_claim_input(self._handle, pin, flags)

    def read(self, pin):
        return self._lg.gpio_read(self._handle, pin)

    def write(self, pin, level):
        self._lg.gpio_write(self._handle, pin, level)

    def pwm(self, pin, frequency, duty):
        """Software PWM timed by lgpio; duty is a percentage (0 = off)"""
        self._lg.tx_pwm(self._handle, pin, frequency, duty)

    def close(self):
        try:
            self._lg.gpiochip_close(self._handle)
        except Exception as err:  # best effort during shutdown
            log.debug("gpiochip_close failed: %s", err)
