# DRIFTWISE ESP32-WROOM-32 Firmware Integration

## Purpose
Hardware integration template for an ESP32-WROOM-32 node connecting physical environmental sensors (e.g., BME680, BH1750, MPU6050) to the DRIFTWISE ingestion API or MQTT broker, with optional TensorFlow Lite Micro INT8 inference using `model_data.h` exported from **Module 8 (Edge Deployment)**.

## Validation Status (Honest Reporting)
- **TFLite INT8 Export & CPU Equivalence Check:** Verified in backend automated tests (`tf.lite.Interpreter`).
- **Physical ESP32-WROOM-32 Board Flashing:** Pending physical board & sensor wiring validation at hardware bench. This project provides the complete PlatformIO firmware scaffold; do not claim on-board hardware execution until flashed and verified over Serial monitor (`115200` baud).

## Hardware Validation Checklist
1. Configure `include/config.h` with local Wi-Fi SSID/password, server IP, device UID, and I2C pin assignments (`PIN_I2C_SDA`, `PIN_I2C_SCL`).
2. Copy `model_data.h` from the downloaded DRIFTWISE INT8 deployment ZIP into `firmware/esp32/include/model_data.h`.
3. Connect sensor drivers inside `readConfiguredSensors()` in `src/main.cpp`.
4. Build and flash using PlatformIO:
   ```bash
   cd firmware/esp32
   pio run --target upload
   pio device monitor -b 115200
   ```
5. Verify device telemetry arrives in DRIFTWISE (`/devices` and `/telemetry`) tagged `HARDWARE` (`is_simulated=false`).
