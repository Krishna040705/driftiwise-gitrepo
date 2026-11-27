from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import math
import random
from typing import Any, Dict, List, Optional

from app.db.base import SessionLocal
from app.models.entities import Device
from app.services.ingestion.telemetry import ingest_telemetry_reading, reset_device_detector
from app.services.ws_manager import ws_manager


SCENARIOS: Dict[str, Dict[str, Any]] = {
    "stable_environment": {
        "label": "Stable Environment",
        "description": "Nominal indoor smart-building telemetry matching baseline training distribution.",
        "is_drift": False,
    },
    "sudden_temperature_shift": {
        "label": "Sudden Temperature Shift",
        "description": "Abrupt +7.5 °C HVAC fault / thermal step change causing sudden prediction drift.",
        "is_drift": True,
    },
    "gradual_humidity_shift": {
        "label": "Gradual Humidity Shift",
        "description": "Progressive +22% RH moisture buildup with coupled thermal drift.",
        "is_drift": True,
    },
    "pressure_shift": {
        "label": "Pressure Shift",
        "description": "Barometric drop (-28 hPa) affecting indoor airflow and sensor correlation.",
        "is_drift": True,
    },
    "gas_concentration_shift": {
        "label": "Gas Concentration Shift",
        "description": "VOC/gas resistance drop (-95 kOhm) indicating occupancy or ventilation anomaly.",
        "is_drift": True,
    },
    "light_level_shift": {
        "label": "Light-Level Shift",
        "description": "Sudden solar/lighting spike (+650 lux) altering thermal coupling.",
        "is_drift": True,
    },
    "sensor_noise_increase": {
        "label": "Sensor Noise Increase",
        "description": "High-variance electrical noise injected across environmental channels.",
        "is_drift": True,
    },
    "missing_sensor": {
        "label": "Missing / Failed Sensor",
        "description": "Simulated dropout on humidity/gas channels alongside flatline temperature fault.",
        "is_drift": True,
    },
    "combined_multi_sensor_shift": {
        "label": "Combined Multi-Sensor Shift",
        "description": "Compound HVAC + VOC + lighting shift simulating severe concept drift.",
        "is_drift": True,
    },
}


class DriftSimulatorManager:
    def __init__(self) -> None:
        self.running: bool = False
        self.paused: bool = False
        self.device_id: Optional[str] = None
        self.scenario: str = "stable_environment"
        self.speed_hz: float = 1.0
        self.step_count: int = 0
        self.last_payload: Optional[Dict[str, Any]] = None
        self.last_result: Optional[Dict[str, Any]] = None
        self._task: Optional[asyncio.Task] = None
        self._rng = random.Random(42)

    def _generate_reading(self, step: int) -> Dict[str, Any]:
        # Smooth diurnal indoor baseline matching our synthetic Bristol-style profile
        phase = step * 0.12
        temp = 22.5 + 1.8 * math.sin(phase) + self._rng.gauss(0, 0.15)
        hum = 47.0 - 2.5 * math.sin(phase) + self._rng.gauss(0, 0.4)
        pres = 1012.5 + 0.8 * math.cos(phase * 0.5) + self._rng.gauss(0, 0.15)
        gas = 240.0 + 12.0 * math.cos(phase) + self._rng.gauss(0, 1.5)
        light = max(20.0, 320.0 + 180.0 * math.sin(phase * 0.7) + self._rng.gauss(0, 5.0))
        motion = max(0.0, abs(0.15 * math.sin(phase * 2.0) + self._rng.gauss(0, 0.05)))

        sc = self.scenario
        if sc == "sudden_temperature_shift":
            temp += 7.5 + self._rng.gauss(0, 0.3)
        elif sc == "gradual_humidity_shift":
            ramp = min(1.0, step / 25.0)
            hum = min(98.0, hum + 24.0 * ramp)
            temp += 3.5 * ramp
        elif sc == "pressure_shift":
            pres -= 28.0
            temp += 3.2
        elif sc == "gas_concentration_shift":
            gas = max(25.0, gas - 110.0)
            temp += 2.8
        elif sc == "light_level_shift":
            light += 680.0
            temp += 3.8
        elif sc == "sensor_noise_increase":
            temp += self._rng.gauss(0, 3.2)
            hum = min(99.0, max(5.0, hum + self._rng.gauss(0, 8.0)))
            gas = max(10.0, gas + self._rng.gauss(0, 25.0))
        elif sc == "missing_sensor":
            # Flatline/corrupted reading producing high error against dynamic model
            temp = 14.0
            hum = 0.0
            gas = 0.0
        elif sc == "combined_multi_sensor_shift":
            temp += 6.8 + self._rng.gauss(0, 0.6)
            hum = min(95.0, hum + 18.0)
            pres -= 18.0
            gas = max(30.0, gas - 95.0)
            light += 450.0

        return {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "temperature": round(temp, 3),
            "humidity": round(hum, 3),
            "pressure": round(pres, 3),
            "gas_resistance": round(gas, 3),
            "light_lux": round(light, 2),
            "motion_accel": round(motion, 4),
            "simulated_label": "SIMULATED",
            "scenario": sc,
        }

    def step_once(self, device_id: Optional[str] = None, scenario: Optional[str] = None) -> Dict[str, Any]:
        if device_id:
            self.device_id = device_id
        if scenario and scenario in SCENARIOS:
            self.scenario = scenario

        db = SessionLocal()
        try:
            dev = None
            if self.device_id:
                dev = db.query(Device).filter(Device.id == self.device_id).first()
            if dev is None:
                dev = db.query(Device).filter(Device.is_simulated.is_(True)).first()
            if dev is None:
                raise ValueError("No virtual ESP32 device registered for simulation.")

            self.device_id = dev.id
            self.step_count += 1
            payload = self._generate_reading(self.step_count)
            self.last_payload = payload

            res = ingest_telemetry_reading(
                db,
                device=dev,
                payload=payload,
                source="simulator",
                is_simulated=True,
                scenario_name=self.scenario,
            )
            self.last_result = {
                "step": self.step_count,
                "scenario": self.scenario,
                "is_simulated": True,
                "payload": payload,
                "ingestion": res,
            }
            return self.last_result
        finally:
            db.close()

    async def _run_loop(self) -> None:
        while self.running:
            if not self.paused:
                try:
                    result = self.step_once()
                    await ws_manager.broadcast({"type": "simulator_tick", "data": result})
                except Exception as exc:
                    await ws_manager.broadcast({"type": "simulator_error", "error": str(exc)})
            delay = max(0.25, min(5.0, 1.0 / max(self.speed_hz, 0.2)))
            await asyncio.sleep(delay)

    def start(self, device_id: str, scenario: str, speed_hz: float = 1.0) -> Dict[str, Any]:
        if scenario not in SCENARIOS:
            raise ValueError(f"Unknown scenario '{scenario}'")
        self.device_id = device_id
        self.scenario = scenario
        self.speed_hz = max(0.2, min(4.0, speed_hz))
        self.paused = False
        if not self.running:
            self.running = True
            try:
                loop = asyncio.get_running_loop()
                self._task = loop.create_task(self._run_loop())
            except RuntimeError:
                pass
        return self.status()

    def pause(self) -> Dict[str, Any]:
        self.paused = not self.paused
        return self.status()

    def stop(self) -> Dict[str, Any]:
        self.running = False
        self.paused = False
        if self._task and not self._task.done():
            self._task.cancel()
        self._task = None
        return self.status()

    def reset(self) -> Dict[str, Any]:
        self.stop()
        self.step_count = 0
        self.last_payload = None
        self.last_result = None
        self.scenario = "stable_environment"
        if self.device_id:
            reset_device_detector(self.device_id)
        return self.status()

    def status(self) -> Dict[str, Any]:
        return {
            "running": self.running,
            "paused": self.paused,
            "device_id": self.device_id,
            "scenario": self.scenario,
            "scenario_meta": SCENARIOS.get(self.scenario, {}),
            "speed_hz": self.speed_hz,
            "step_count": self.step_count,
            "is_simulated": True,
            "last_payload": self.last_payload,
            "last_result": self.last_result,
            "available_scenarios": [
                {"id": k, **v} for k, v in SCENARIOS.items()
            ],
        }


simulator_manager = DriftSimulatorManager()
