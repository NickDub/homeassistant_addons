"""Add-on options, read from the Supervisor-generated /data/options.json"""

import json
import os
from dataclasses import dataclass, field

OPTIONS_PATH = os.getenv("OPTIONS_PATH", "/data/options.json")
STATE_PATH = os.getenv("STATE_PATH", "/data/state.json")

# Fixed by the Geekworm X-C1 wiring
FAN_PIN = 18
BUTTON_PIN = 4
BOOT_PIN = 17
SOFT_SHUTDOWN_PIN = 27

DEFAULT_SCREENS = [
    {"name": "network"}, {"name": "cpu"}, {"name": "memory"},
    {"name": "storage"}, {"name": "fan"}, {"name": "system"},
]
DEFAULT_CURVE = [(25, 40), (32, 45), (40, 50), (50, 60), (60, 85), (70, 100)]


@dataclass
class Config:
    device_name: str = "NASPi"
    gpio_chip: int = 0
    i2c_bus: int = 1
    fan_enabled: bool = True
    fan_pwm_frequency: int = 2000
    fan_hysteresis: int = 2
    fan_curve: list = field(default_factory=lambda: list(DEFAULT_CURVE))
    button_enabled: bool = True
    button_action: str = "system"
    soft_shutdown: bool = False
    display_enabled: bool = True
    flip_display: bool = False
    contrast: int = 143
    font: str = "PixelOperator"
    default_duration: int = 5
    screens: list = field(default_factory=lambda: [dict(item) for item in DEFAULT_SCREENS])
    temperature_unit: str = "C"
    datetime_format: str = "%d/%m/%Y %H:%M:%S"
    static_text: str = "{hostname} - {ip}"
    static_text_scroll: bool = True
    scroll_amplitude: int = 6
    graceful_exit_text: str = "Exited at {datetime}"
    mqtt_host: str = ""
    mqtt_port: int = 1883
    mqtt_username: str = ""
    mqtt_password: str = ""
    mqtt_discovery_prefix: str = "homeassistant"
    publish_interval: int = 10
    log_level: str = "info"

    @property
    def node_id(self):
        slug = "".join(c if c.isalnum() else "_" for c in self.device_name.lower())
        return slug.strip("_") or "naspi"


def load_config(path=OPTIONS_PATH):
    try:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
    except FileNotFoundError:
        raw = {}

    cfg = Config()
    for key, value in raw.items():
        if not hasattr(cfg, key) or value is None:
            continue
        if key == "fan_curve":
            value = [(int(p["temp"]), int(p["speed"])) for p in value]
        setattr(cfg, key, value)
    return cfg
