import json
import os
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import button  # noqa: E402
import config  # noqa: E402
import display  # noqa: E402
import oled  # noqa: E402
import screens  # noqa: E402
import ui  # noqa: E402
from PIL import Image  # noqa: E402
import system_info  # noqa: E402
from fan import FanController, FanCurve  # noqa: E402

CURVE = [(25, 40), (32, 45), (40, 50), (50, 60), (60, 85), (70, 100)]


class FakeGpio:
    def __init__(self):
        self.calls = []

    def claim_output(self, pin, level=0):
        self.calls.append(("claim", pin, level))

    def pwm(self, pin, frequency, duty):
        self.calls.append(("pwm", pin, frequency, duty))


class FanCurveTest(unittest.TestCase):
    def test_vendor_thresholds(self):
        curve = FanCurve(CURVE)
        self.assertEqual(curve.speed_for(20), 0)
        self.assertEqual(curve.speed_for(25), 0)  # strictly above the threshold
        self.assertEqual(curve.speed_for(26), 40)
        self.assertEqual(curve.speed_for(61), 85)
        self.assertEqual(curve.speed_for(90), 100)

    def test_hysteresis_holds_speed_until_temp_drops_enough(self):
        curve = FanCurve(CURVE, hysteresis=2)
        self.assertEqual(curve.next_speed(60, 51), 60)  # 50.x would fall to 50 without hysteresis
        self.assertEqual(curve.next_speed(60, 48), 50)
        self.assertEqual(curve.next_speed(60, 61), 85)  # ramp up is immediate

    def test_unsorted_points_are_handled(self):
        self.assertEqual(FanCurve(list(reversed(CURVE))).speed_for(55), 60)


class FanControllerTest(unittest.TestCase):
    def make(self, state_path=None):
        gpio = FakeGpio()
        return gpio, FanController(gpio, 18, 2000, FanCurve(CURVE, 0), state_path)

    def test_auto_follows_curve_and_fails_safe_without_sensor(self):
        gpio, fan = self.make()
        self.assertEqual(fan.tick(55), 60)
        self.assertEqual(gpio.calls[-1], ("pwm", 18, 2000, 60))
        self.assertEqual(fan.tick(None), 100)

    def test_manual_ignores_temperature(self):
        _, fan = self.make()
        fan.set_manual(30)
        self.assertEqual(fan.tick(80), 30)
        fan.set_manual(0)
        self.assertEqual(fan.tick(80), 0)
        self.assertEqual(fan.last_manual, 30)

    def test_state_survives_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "state.json")
            _, fan = self.make(path)
            fan.set_manual(70)
            _, restored = self.make(path)
            self.assertEqual((restored.mode, restored.manual_target), ("manual", 70))


class PulseDecoderTest(unittest.TestCase):
    def feed(self, samples):
        decoder = button.PulseDecoder()
        return [a for t, level in samples if (a := decoder.update(level, t))]

    def test_short_glitch_is_ignored(self):
        self.assertEqual(self.feed([(0, 1), (0.1, 1), (0.15, 0)]), [])

    def test_medium_pulse_is_reboot_on_release(self):
        self.assertEqual(self.feed([(0, 1), (0.3, 1), (0.4, 0)]), [button.REBOOT])

    def test_long_pulse_is_shutdown_once(self):
        actions = self.feed([(0, 1), (0.3, 1), (0.7, 1), (1.0, 1), (1.2, 0)])
        self.assertEqual(actions, [button.SHUTDOWN])


class ConfigTest(unittest.TestCase):
    def test_load_converts_curve_and_ignores_unknown_keys(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump({"fan_curve": [{"temp": 30, "speed": 50}], "bogus": 1, "device_name": "My NAS!"}, f)
        try:
            cfg = config.load_config(f.name)
        finally:
            os.unlink(f.name)
        self.assertEqual(cfg.fan_curve, [(30, 50)])
        self.assertEqual(cfg.node_id, "my_nas")


class SystemInfoTest(unittest.TestCase):
    def test_uptime_format(self):
        self.assertEqual(system_info.format_uptime(5 * 60), "5m")
        self.assertEqual(system_info.format_uptime(3600 * 5 + 120), "5h 02m")
        self.assertEqual(system_info.format_uptime(86400 * 3 + 3600 * 4), "3d 4h")

    def test_primary_interface_prefers_primary_and_keeps_link_details(self):
        network = {"interfaces": [
            {"primary": False, "interface": "hassio", "type": "bridge", "ipv4": {"address": ["172.30.32.1/23"]}},
            {"primary": True, "interface": "end0", "type": "ethernet",
             "ipv4": {"address": ["192.168.1.20/24"], "gateway": "192.168.1.1"}},
        ]}
        self.assertEqual(system_info._primary_interface(network),
                         ("192.168.1.20", "end0", "ethernet", "192.168.1.1"))
        self.assertIsNone(system_info._primary_interface({"interfaces": [{"ipv4": {"address": []}}]}))


STATS = system_info.Stats("naspi", "192.168.1.20", 90000, 12.0, 40.0, 30.0, 47.3, 0.4,
                          1.6 * 1024 ** 3, 3.7 * 1024 ** 3, 12 * 1024 ** 3, 58 * 1024 ** 3,
                          "15.2", True, "2025.1.2", False, 0.3, 0.2,
                          0.0, 0.0, 46 * 1024 ** 3, "end0", "ethernet", "192.168.1.1")


class OledTest(unittest.TestCase):
    def test_pack_image_uses_page_ordering(self):
        image = Image.new("1", (128, 64))
        image.putpixel((3, 9), 1)  # page 1, bit 1
        data = oled.pack_image(image)
        self.assertEqual(len(data), 128 * 64 // 8)
        self.assertEqual(data[128 + 3], 0b10)
        self.assertEqual(sum(data), 0b10)

    def test_address_detection_falls_back_to_primary(self):
        bus = mock.Mock()
        bus.read_byte.side_effect = OSError
        self.assertEqual(oled.find_display_address(bus), 0x3C)
        bus.read_byte.side_effect = [OSError, 0]
        self.assertEqual(oled.find_display_address(bus), 0x3D)

    def test_frame_is_sent_page_by_page_and_only_when_changed(self):
        bus = mock.Mock()
        panel = oled.SSD1306(bus, 0x3C)
        image = Image.new("1", (128, 64))
        bus.reset_mock()
        self.assertTrue(panel.show(image))
        data_msgs = [c for c in bus.i2c_rdwr.call_args_list if bytes(c.args[0])[0] == 0x40]
        self.assertEqual(len(data_msgs), 8)
        self.assertEqual(sum(len(bytes(c.args[0])) - 1 for c in data_msgs), 128 * 64 // 8)
        bus.reset_mock()
        self.assertFalse(panel.show(image))
        bus.i2c_rdwr.assert_not_called()
        image.putpixel((0, 0), 1)
        self.assertTrue(panel.show(image))


class ScreensTest(unittest.TestCase):
    def setUp(self):
        self.cfg = config.Config()
        self.canvas = ui.Canvas(ui.Fonts("PixelOperator"))
        self.ctx = screens.Context(STATS, 60, "auto", self.cfg)

    def test_every_screen_renders_something_for_both_fonts(self):
        for family in ui.FAMILIES:
            canvas = ui.Canvas(ui.Fonts(family))
            for name, cls in screens.SCREENS.items():
                for fan in (60, None):
                    canvas.clear()
                    cls(self.cfg).draw(canvas, screens.Context(STATS, fan, "auto", self.cfg), 1.0)
                    self.assertEqual(canvas.image.size, (128, 64))
                    self.assertTrue(canvas.image.getbbox(), f"{name} blank with {family}")

    def test_every_icon_exists_in_the_font(self):
        canvas = ui.Canvas(ui.Fonts())
        blank = canvas.image.getbbox()
        self.assertIsNone(blank)
        for name in ui.ICONS:
            canvas.clear()
            canvas.icon(0, 0, name)
            self.assertTrue(canvas.image.getbbox(), name)

    def test_placeholders(self):
        text = self.ctx.render_text("{hostname} {ip} {hassio.os.version} {fan_speed} {nope}")
        self.assertEqual(text, "naspi 192.168.1.20 15.2 60% {nope}")

    def test_temperature_unit(self):
        self.assertEqual(self.ctx.temperature(), "47.3°C")
        self.cfg.temperature_unit = "F"
        self.assertEqual(self.ctx.temperature(), "117.1°F")

    def test_long_text_marquee_moves_and_short_text_does_not(self):
        def strip(text, elapsed):
            canvas = ui.Canvas(ui.Fonts())
            canvas.marquee(0, 0, 60, text, elapsed)
            return canvas.image.tobytes()

        long_text = "a very long hostname that cannot fit"
        self.assertNotEqual(strip(long_text, 0), strip(long_text, 2.0))
        self.assertEqual(strip("ok", 0), strip("ok", 2.0))

    def test_scrolling_screen_ends_after_a_complete_pass(self):
        self.cfg.static_text = "x" * 40
        screen = screens.StaticScreen(self.cfg)
        screen.draw(self.canvas, self.ctx, 0)
        period = self.canvas.scroll_period("x" * 40)
        self.assertFalse(screen.done(period - 0.5, 1))
        self.assertTrue(screen.done(period, 1))

    def test_fan_screen_announces_next_curve_step_in_auto_only(self):
        screen = screens.FanScreen(self.cfg)
        self.assertEqual(screen.next_step(screens.Context(STATS, 60, "auto", self.cfg)), (60, 85))
        self.assertIsNone(screen.next_step(screens.Context(STATS, 100, "auto", self.cfg)))
        self.assertIsNone(screen.next_step(screens.Context(STATS, 60, "manual", self.cfg)))

    def test_static_text_that_fits_is_not_scrolled(self):
        self.cfg.static_text = "hi"
        screen = screens.StaticScreen(self.cfg)
        screen.draw(self.canvas, self.ctx, 0)
        self.assertTrue(screen.done(5, 5))
        self.assertFalse(screen.done(4, 5))


class SchedulerTest(unittest.TestCase):
    def make(self, screen_items):
        cfg = config.Config(screens=screen_items, default_duration=5)
        panel = mock.Mock()
        ctx = screens.Context(STATS, 60, "auto", cfg)
        return display.DisplayManager(panel, cfg, lambda: ctx, mock.Mock()), panel

    def test_entries_use_default_duration_and_skip_unknown_screens(self):
        cfg = config.Config(screens=[{"name": "cpu"}, {"name": "bogus"}, {"name": "fan", "duration": 9, "limit": 2}])
        entries = display.build_entries(cfg)
        self.assertEqual([(e.name, e.duration, e.remaining) for e in entries],
                         [("cpu", 5, None), ("fan", 9, 2)])

    def test_rotation_follows_order_and_limits_then_falls_back(self):
        manager, _ = self.make([{"name": "cpu", "limit": 1}, {"name": "fan", "limit": 1}])
        shown = []
        for step in range(3):
            manager._advance(step)
            shown.append(manager._entry.name)
        self.assertEqual(shown, ["cpu", "fan", display.FALLBACK_SCREEN])

    def test_overlay_replaces_screens_and_expires(self):
        manager, panel = self.make([{"name": "cpu"}])
        manager.show_message("power", ["Rebooting", "Please wait..."], seconds=0.05)
        manager._frame()
        overlay_frame = manager._canvas.image.tobytes()
        time.sleep(0.1)
        manager._frame()
        self.assertNotEqual(overlay_frame, manager._canvas.image.tobytes())
        self.assertIsNone(manager._overlay)

    def test_finish_leaves_exit_text_on_panel(self):
        manager, panel = self.make([{"name": "cpu"}])
        manager.finish("Bye")
        shown = panel.show.call_args.args[0]
        self.assertTrue(shown.getbbox())


class MqttCommandTest(unittest.TestCase):
    def setUp(self):
        sys.modules.setdefault("paho", mock.MagicMock())
        sys.modules.setdefault("paho.mqtt", mock.MagicMock())
        sys.modules.setdefault("paho.mqtt.client", mock.MagicMock())
        import mqtt_bridge

        self.mqtt_bridge = mqtt_bridge
        self.gpio = FakeGpio()
        self.fan = FanController(self.gpio, 18, 2000, FanCurve(CURVE))
        cfg = config.Config()
        self.bridge = mqtt_bridge.MqttBridge(cfg, {"host": "h", "port": 1883}, self.fan)
        self.bridge._client = mock.Mock()

    def send(self, suffix, payload):
        message = SimpleNamespace(topic=f"{self.bridge._base}/fan/{suffix}", payload=payload.encode())
        self.bridge._on_message(None, None, message)

    def test_percentage_switches_to_manual(self):
        self.send("percentage/set", "40")
        self.assertEqual((self.fan.mode, self.fan.speed), ("manual", 40))

    def test_off_then_on_restores_last_speed_and_preset_auto_resumes_curve(self):
        self.send("percentage/set", "40")
        self.send("set", "OFF")
        self.assertEqual(self.fan.speed, 0)
        self.send("set", "ON")
        self.assertEqual(self.fan.speed, 40)
        self.send("preset/set", "auto")
        self.assertEqual(self.fan.mode, "auto")

    def test_invalid_payload_is_ignored(self):
        self.send("percentage/set", "abc")
        self.assertEqual(self.fan.mode, "auto")


if __name__ == "__main__":
    unittest.main()
