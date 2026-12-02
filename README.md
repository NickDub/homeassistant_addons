# Home Assistant Add-ons

Add-ons for Home Assistant, allow you to extend the functionality around your Home Assistant setup.

Add-ons can be installed and configured via the Home Assistant frontend on systems that have installed Home Assistant.

[![release][release-badge]][release-url]
![downloads][downloads-badge]

## Install this Repository

Easiest way to install these addons is to add the repository to Home Assistant:

1. Go to Settings > Add-ons
2. In the bottom right, select Add-on store
3. Top right, select the 3 dots and select 'Repositories'
4. In the add field enter the repository: `https://github.com/NickDub/homeassistant_addons`, and select add
5. Restart Home Assistant
6. In the Add-on store, you should now see Home Assistant Add-ons, with a selection of supported addons

## Add-ons provided by this repository

### I2C OLED

Project for displaying onto an I2C OLED 0.91" 128x32 on a RPi

### NASPi Control

Geekworm X-C1 case add-on: fan control, power button events and stats on a 128x64 SSD1306 OLED, exposed to Home Assistant through MQTT. See [naspi_control](./naspi_control/README.md).

<!-- Badges -->

[release-badge]: https://img.shields.io/github/v/release/NickDub/homeassistant_addons?style=flat-square
[downloads-badge]: https://img.shields.io/github/downloads/NickDub/homeassistant_addons/total?style=flat-square
[release-url]: https://github.com/NickDub/homeassistant_addons/releases
