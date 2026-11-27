"""Configurable MQTT adapter for ESP32-WROOM-32 hardware telemetry ingestion."""

from __future__ import annotations

import json
import logging
from typing import Optional

from app.core.config import settings
from app.db.base import SessionLocal
from app.models.entities import Device
from app.services.ingestion.telemetry import ingest_telemetry_reading

logger = logging.getLogger("driftwise.mqtt")


class MQTTTelemetryAdapter:
    def __init__(self) -> None:
        self._client = None

    def start(self) -> None:
        if not settings.MQTT_ENABLED:
            return
        try:
            import paho.mqtt.client as mqtt

            client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)

            def on_connect(c, _userdata, _flags, _rc, _props=None):
                topic = f"{settings.MQTT_TOPIC_PREFIX}/+/telemetry"
                c.subscribe(topic)
                logger.info("MQTT subscribed to %s", topic)

            def on_message(_c, _userdata, msg):
                try:
                    parts = msg.topic.split("/")
                    device_uid = parts[-2] if len(parts) >= 2 else ""
                    payload = json.loads(msg.payload.decode("utf-8"))
                    db = SessionLocal()
                    try:
                        dev = db.query(Device).filter(Device.device_uid == device_uid).first()
                        if dev and dev.is_enabled:
                            ingest_telemetry_reading(
                                db,
                                device=dev,
                                payload=payload,
                                source="mqtt",
                                is_simulated=bool(payload.get("is_simulated", dev.is_simulated)),
                            )
                    finally:
                        db.close()
                except Exception as exc:
                    logger.warning("Failed processing MQTT message on %s: %s", msg.topic, exc)

            client.on_connect = on_connect
            client.on_message = on_message
            client.connect_async(settings.MQTT_BROKER_HOST, settings.MQTT_BROKER_PORT, keepalive=60)
            client.loop_start()
            self._client = client
        except Exception as exc:
            logger.warning("MQTT adapter could not start: %s", exc)

    def stop(self) -> None:
        if self._client is not None:
            try:
                self._client.loop_stop()
                self._client.disconnect()
            except Exception:
                pass
            self._client = None


mqtt_adapter = MQTTTelemetryAdapter()
