"""MQTT bridge: Home Assistant discovery, sensors, fan control and power button events"""

import json
import logging

import paho.mqtt.client as mqtt

from fan import MODE_AUTO, MODE_MANUAL
from system_info import supervisor_request

log = logging.getLogger("mqtt")

SENSORS = (
    # object id, name, value attribute, unit, device_class
    ("cpu_temperature", "CPU temperature", "temperature", "°C", "temperature"),
    ("cpu_usage", "CPU usage", "cpu", "%", None),
    ("memory_usage", "Memory usage", "memory", "%", None),
    ("disk_usage", "Disk usage", "disk", "%", None),
)


def resolve_credentials(cfg):
    """Manual options win; otherwise ask the Supervisor for the MQTT service"""
    if cfg.mqtt_host:
        return {"host": cfg.mqtt_host, "port": cfg.mqtt_port,
                "username": cfg.mqtt_username, "password": cfg.mqtt_password}
    data = supervisor_request("services/mqtt")
    if not data:
        return None
    return {"host": data.get("host"), "port": data.get("port", 1883),
            "username": data.get("username"), "password": data.get("password")}


class MqttBridge:
    def __init__(self, cfg, credentials, fan):
        self._cfg = cfg
        self._fan = fan
        self._credentials = credentials
        node = cfg.node_id
        self._base = f"naspi_control/{node}"
        self._availability = f"{self._base}/availability"
        self._client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"naspi_control_{node}")
        if credentials.get("username"):
            self._client.username_pw_set(credentials["username"], credentials.get("password"))
        self._client.will_set(self._availability, "offline", retain=True)
        self._client.on_connect = self._on_connect
        self._client.on_message = self._on_message

    def start(self):
        self._client.connect_async(self._credentials["host"], int(self._credentials["port"]))
        self._client.loop_start()

    def stop(self):
        self._client.publish(self._availability, "offline", retain=True).wait_for_publish(2)
        self._client.loop_stop()
        self._client.disconnect()

    def _device(self):
        return {
            "identifiers": [f"naspi_control_{self._cfg.node_id}"],
            "name": self._cfg.device_name,
            "manufacturer": "Geekworm",
            "model": "X-C1",
        }

    def _discovery_topic(self, component, object_id):
        return f"{self._cfg.mqtt_discovery_prefix}/{component}/{self._cfg.node_id}/{object_id}/config"

    def _publish_discovery(self, component, object_id, name, **extra):
        payload = {
            "name": name,
            "unique_id": f"naspi_control_{self._cfg.node_id}_{object_id}",
            "has_entity_name": True,
            "availability_topic": self._availability,
            "device": self._device(),
            **extra,
        }
        self._client.publish(self._discovery_topic(component, object_id), json.dumps(payload), retain=True)

    def _on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            log.error("MQTT connection refused: %s", reason_code)
            return
        log.info("Connected to MQTT broker %s", self._credentials["host"])
        client.publish(self._availability, "online", retain=True)

        for object_id, name, attr, unit, device_class in SENSORS:
            extra = {
                "state_topic": f"{self._base}/sensor/{object_id}",
                "unit_of_measurement": unit,
                "state_class": "measurement",
            }
            if device_class:
                extra["device_class"] = device_class
            self._publish_discovery("sensor", object_id, name, **extra)

        self._publish_discovery(
            "event", "power_button", "Power button",
            state_topic=f"{self._base}/button", event_types=["reboot", "shutdown"],
            device_class="button",
        )

        if self._fan:
            fan = f"{self._base}/fan"
            self._publish_discovery(
                "sensor", "fan_speed", "Fan speed",
                state_topic=f"{self._base}/sensor/fan_speed",
                unit_of_measurement="%", state_class="measurement", icon="mdi:fan",
            )
            self._publish_discovery(
                "fan", "fan", "Fan",
                command_topic=f"{fan}/set", state_topic=f"{fan}/state",
                payload_on="ON", payload_off="OFF",
                percentage_command_topic=f"{fan}/percentage/set",
                percentage_state_topic=f"{fan}/percentage",
                preset_mode_command_topic=f"{fan}/preset/set",
                preset_mode_state_topic=f"{fan}/preset",
                preset_modes=[MODE_AUTO, MODE_MANUAL],
                speed_range_min=1, speed_range_max=100,
            )
            client.subscribe([(f"{fan}/set", 0), (f"{fan}/percentage/set", 0), (f"{fan}/preset/set", 0)])
            self.publish_fan()

    def _on_message(self, client, userdata, message):
        payload = message.payload.decode("utf-8", errors="replace").strip()
        topic = message.topic.removeprefix(f"{self._base}/fan/")
        log.info("Fan command %s = %s", topic, payload)
        try:
            if topic == "set":
                self._command_power(payload.upper() == "ON")
            elif topic == "percentage/set":
                self._fan.set_manual(int(float(payload)))
            elif topic == "preset/set":
                if payload == MODE_AUTO:
                    self._fan.set_auto()
                else:
                    self._fan.set_manual(self._fan.manual_target or self._fan.last_manual)
        except ValueError:
            log.warning("Ignoring invalid fan command %s=%r", topic, payload)
            return
        self.publish_fan()

    def _command_power(self, on):
        if not on:
            self._fan.set_manual(0)
        elif self._fan.mode == MODE_MANUAL:
            self._fan.set_manual(self._fan.last_manual)

    def publish_fan(self):
        fan = f"{self._base}/fan"
        speed = self._fan.speed
        self._client.publish(f"{fan}/state", "ON" if speed > 0 else "OFF", retain=True)
        self._client.publish(f"{fan}/percentage", speed, retain=True)
        self._client.publish(f"{fan}/preset", self._fan.mode, retain=True)

    def publish_state(self, stats):
        for object_id, _name, attr, _unit, _device_class in SENSORS:
            value = getattr(stats, attr)
            if value is not None:
                self._client.publish(f"{self._base}/sensor/{object_id}", round(value, 1))
        if self._fan:
            self._client.publish(f"{self._base}/sensor/fan_speed", self._fan.speed)
            self.publish_fan()

    def publish_button(self, action):
        self._client.publish(f"{self._base}/button", json.dumps({"event_type": action}))
