# NASPi Control (Geekworm X-C1)

Home Assistant add-on for a Raspberry Pi in a Geekworm X-C1 NAS case:

- **Fan**: PWM on GPIO18, automatic temperature curve (vendor `fan-rpi.py` steps, with hysteresis) or manual speed from Home Assistant.
- **Power button**: decodes the X-C1 signal on GPIO4 (short pulse = reboot, long pulse = shutdown), publishes it as an `event` entity and optionally reboots / shuts down the host.
- **OLED**: SSD1306 128x64 over I2C with the I2C_OLED look (Line Awesome icons, PixelOperator / DotMatrix fonts), plus progress bars, marquee for long texts, page dots, per-screen duration and limit, and notices for the power button.
- **Home Assistant entities** through MQTT discovery: CPU temperature, CPU / memory / disk usage, fan speed, a `fan` entity (on/off, percentage, `auto`/`manual` preset) and the power button event.

Based on the scripts of [pimlie/geekworm-x-c1](https://github.com/pimlie/geekworm-x-c1) and inspired by [oled_system_info](https://github.com/PhyberApex/home-assistant-add-on-repo/tree/main/oled_system_info).

## Requirements

1. I2C enabled on the host (see the [I2C OLED add-on](../I2C_OLED/README.md) for the procedure) and `/dev/i2c-1` present.
2. The MQTT integration with a broker (e.g. Mosquitto add-on). Without MQTT the fan, button and OLED still work, only the entities are missing.
3. The add-on uses `hassio_role: manager` to call `host/reboot` and `host/shutdown`, and declares `/dev/i2c-1` and `/dev/gpiochip0` (Raspberry Pi 3/4). Another I2C bus or GPIO chip (Pi 5) needs a matching `devices` entry in `config.yaml`.

## Wiring (X-C1)

| Function | GPIO | Direction |
| --- | --- | --- |
| Fan PWM | 18 | out |
| Power button / shutdown request | 4 | in |
| Boot signal (kept high while running) | 17 | out |
| Soft shutdown (power cut) | 27 | out |
| OLED SDA / SCL | 2 / 3 | I2C |

## Options

| Option | Default | Description |
| --- | --- | --- |
| `device_name` | `NASPi` | Device name in Home Assistant |
| `gpio_chip` | `0` | `/dev/gpiochipN` |
| `i2c_bus` | `1` | OLED I2C bus |
| `fan_enabled` | `true` | Enable fan control |
| `fan_pwm_frequency` | `2000` | Software PWM frequency (Hz) |
| `fan_hysteresis` | `2` | °C below a step before slowing down |
| `fan_curve` | vendor steps | List of `temp` / `speed` (speed applies above `temp`) |
| `button_enabled` | `true` | Watch the power button |
| `button_action` | `system` | `system` (reboot/shutdown host) or `event_only` |
| `soft_shutdown` | `false` | Pulse GPIO27 after a shutdown request (experimental) |
| `display_enabled` | `true` | Enable the OLED |
| `flip_display` | `false` | Rotate 180° |
| `contrast` | `143` | OLED brightness (0-255) |
| `font` | `PixelOperator` | `PixelOperator` or `DotMatrix` |
| `default_duration` | `5` | Seconds per screen when it has no `duration` |
| `screens` | see below | Screens in rotation, in order, each with optional `duration` and `limit` |
| `temperature_unit` | `C` | `C` or `F` (OLED only) |
| `datetime_format` | `%d/%m/%Y %H:%M:%S` | Format of `{datetime}` |
| `static_text` | `{hostname} - {ip}` | Text of the `static` screen |
| `static_text_scroll` | `true` | Scroll the static text when too wide, else wrap it |
| `scroll_amplitude` | `6` | Sine-wave height of scrolling text (px) |
| `graceful_exit_text` | `Exited at {datetime}` | Left on the OLED when the add-on stops (empty = blank) |
| `mqtt_host`, `mqtt_port`, `mqtt_username`, `mqtt_password` | empty | Manual broker, otherwise the Supervisor MQTT service is used |
| `mqtt_discovery_prefix` | `homeassistant` | Discovery prefix |
| `publish_interval` | `10` | Seconds between sensor updates |
| `log_level` | `info` | `debug`, `info`, `warning`, `error` |

## OLED screens

Available names for `screens`. Each value is shown on one screen only:

| Screen | Content |
| --- | --- |
| `network` | Hostname, IP address, interface and link type |
| `cpu` | CPU bar, temperature, load average (1/5/15 min) |
| `memory` | Used / total, bar, swap |
| `storage` | Used / total, bar, free space |
| `fan` | Speed bar, mode, next curve step (auto mode) |
| `system` | HA OS and Core versions (`*` = update available), uptime |
| `clock` | Time and date |
| `static` | Your `static_text` |

```yaml
screens:
  - name: cpu
    duration: 8
  - name: fan
    limit: 3   # shown 3 times, then dropped
```

Once every screen has reached its limit, `system` is shown. Texts too wide for the display (hostname, IP...) scroll back and forth. `static_text` and `graceful_exit_text` accept `{hostname}`, `{ip}`, `{uptime}`, `{temperature}`, `{cpu}`, `{memory}`, `{disk}`, `{fan_speed}`, `{fan_mode}`, `{os_version}`, `{core_version}`, `{datetime}`. A notice replaces the rotation when the power button is used.

Icons and fonts come from [I2C_OLED](../I2C_OLED) (Line Awesome, PixelOperator, DotMatrix). The display is 128x64 only.

## Fan behaviour

- `auto`: follows `fan_curve`. Stopped below the first step, and set to 100 % if the temperature cannot be read.
- `manual`: set by changing the percentage or the preset in Home Assistant, the curve is ignored. The mode and speed are kept across restarts.
- Turning the fan entity off sets manual mode at 0 %; turning it on again restores the last manual speed; the `auto` preset gives control back to the curve.

## Power button

The X-C1 raises GPIO4 for 0.2 – 0.6 s to request a reboot and for more than 0.6 s to request a shutdown (same thresholds as the vendor `x-c1-pwr.sh`). Each action is published on the `Power button` event entity (`reboot` / `shutdown`), which you can use in automations, for instance with `button_action: event_only`.

Do not run the vendor `x-c1-pwr.sh` / `fan.py` services on the host at the same time.

## Development

```bash
python3 -m venv .venv && .venv/bin/pip install pillow smbus2 psutil paho-mqtt
.venv/bin/python -m unittest discover -s tests
```
