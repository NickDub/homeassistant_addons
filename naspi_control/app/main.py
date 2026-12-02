"""NASPi Control: Geekworm X-C1 fan, power button and OLED for Home Assistant"""

import logging
import signal
import threading
import time

import button
import config
import system_info
from display import DisplayManager, build_entries
from fan import FanController, FanCurve
from gpio import Gpio
from mqtt_bridge import MqttBridge, resolve_credentials
from oled import SSD1306, find_display_address
from screens import Context

log = logging.getLogger("main")

SOFT_SHUTDOWN_HOLD_S = 4
TICK_S = 1
BUTTON_NOTICE_S = 3


class App:
    def __init__(self, cfg):
        self.cfg = cfg
        self.stop_event = threading.Event()
        self.gpio = Gpio(cfg.gpio_chip)
        self.collector = system_info.StatsCollector()
        self.fan = None
        self.mqtt = None
        self.display = None
        self.latest = None  # (stats, fan speed) shared with the display thread
        self._with_versions = any(e.name == "system" for e in build_entries(cfg))
        self._setup_fan()
        self._setup_button()
        self._setup_display()
        self._setup_mqtt()

    def _setup_fan(self):
        if not self.cfg.fan_enabled:
            return
        curve = FanCurve(self.cfg.fan_curve, self.cfg.fan_hysteresis)
        self.fan = FanController(self.gpio, config.FAN_PIN, self.cfg.fan_pwm_frequency,
                                 curve, config.STATE_PATH)
        log.info("Fan control enabled on GPIO%d (mode: %s)", config.FAN_PIN, self.fan.mode)

    def _setup_button(self):
        if not self.cfg.button_enabled:
            return
        self.gpio.claim_input(config.BUTTON_PIN, pull_down=True)
        # Tells the X-C1 that the Pi is up, as the vendor x-c1-pwr.sh does
        self.gpio.claim_output(config.BOOT_PIN, 1)
        if self.cfg.soft_shutdown:
            self.gpio.claim_output(config.SOFT_SHUTDOWN_PIN, 0)
        button.ButtonWatcher(self.gpio, config.BUTTON_PIN, self.on_button, self.stop_event).start()
        log.info("Power button watched on GPIO%d (action: %s)", config.BUTTON_PIN, self.cfg.button_action)

    def _setup_display(self):
        if not self.cfg.display_enabled:
            return
        try:
            from smbus2 import SMBus

            bus = SMBus(self.cfg.i2c_bus)
            addr = find_display_address(bus)
            panel = SSD1306(bus, addr, self.cfg.flip_display, self.cfg.contrast)
            self.display = DisplayManager(panel, self.cfg, self.context, self.stop_event)
            self.display.start()
            log.info("OLED ready on /dev/i2c-%d at 0x%02x", self.cfg.i2c_bus, addr)
        except (OSError, ImportError) as err:
            log.error("OLED unavailable, continuing without it: %s", err)

    def _setup_mqtt(self):
        credentials = resolve_credentials(self.cfg)
        if not credentials or not credentials.get("host"):
            log.warning("No MQTT broker available: Home Assistant entities are disabled")
            return
        self.mqtt = MqttBridge(self.cfg, credentials, self.fan)
        self.mqtt.start()

    def context(self):
        latest = self.latest
        if latest is None:
            return None
        stats, fan_speed = latest
        return Context(stats, fan_speed, self.fan.mode if self.fan else "", self.cfg)

    def on_button(self, action):
        if self.mqtt:
            self.mqtt.publish_button(action)

        if self.cfg.button_action != "system":
            if self.display:
                self.display.show_message("power", ["Button", action.capitalize()], BUTTON_NOTICE_S)
            return

        if self.display:
            verb = "Rebooting" if action == button.REBOOT else "Shutting down"
            self.display.show_message("sync" if action == button.REBOOT else "power", [verb, "Please wait..."])
        if action == button.REBOOT:
            ok = system_info.reboot_host()
        else:
            if self.cfg.soft_shutdown:
                self.gpio.write(config.SOFT_SHUTDOWN_PIN, 1)
            ok = system_info.shutdown_host()
            if self.cfg.soft_shutdown:
                time.sleep(SOFT_SHUTDOWN_HOLD_S)
                self.gpio.write(config.SOFT_SHUTDOWN_PIN, 0)
        if not ok and self.display:
            self.display.show_message("alert", ["Request failed", "Check the log"], BUTTON_NOTICE_S)

    def run(self):
        last_publish = 0.0
        while not self.stop_event.is_set():
            stats = self.collector.collect(self._with_versions)
            fan_speed = self.fan.tick(stats.temperature) if self.fan else None
            self.latest = (stats, fan_speed)

            now = time.monotonic()
            if self.mqtt and now - last_publish >= self.cfg.publish_interval:
                self.mqtt.publish_state(stats)
                last_publish = now

            self.stop_event.wait(TICK_S)

    def close(self):
        self.stop_event.set()
        if self.mqtt:
            self.mqtt.stop()
        if self.display:
            ctx = self.context()
            text = ctx.render_text(self.cfg.graceful_exit_text) if ctx and self.cfg.graceful_exit_text else None
            self.display.finish(text)
        self.gpio.close()


def main():
    cfg = config.load_config()
    logging.basicConfig(level=cfg.log_level.upper(), format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
                        datefmt="%H:%M:%S")
    app = App(cfg)
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: app.stop_event.set())
    try:
        app.run()
    finally:
        app.close()


if __name__ == "__main__":
    main()
