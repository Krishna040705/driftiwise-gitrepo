#ifndef DRIFTWISE_CONFIG_H
#define DRIFTWISE_CONFIG_H

// Copy or override these values in a local untracked header before flashing.
// NEVER commit real Wi-Fi passwords or production API tokens.

#define WIFI_SSID "YOUR_WIFI_SSID"
#define WIFI_PASSWORD "YOUR_WIFI_PASSWORD"

// Device identification registered in DRIFTWISE console
#define DEVICE_UID "ESP32-HW-01"
#define FIRMWARE_VERSION "1.0.0-tflm-ready"
#define ACTIVE_MODEL_VERSION "v1.0.0-tcn"

// Telemetry ingestion mode: HTTP REST or MQTT
#define USE_MQTT 0
#define DRIFTWISE_API_URL "http://192.168.1.100:8000/api/v1/devices/DEVICE_ID/telemetry"
#define DRIFTWISE_AUTH_TOKEN "SET_SHORT_LIVED_OPERATOR_JWT_HERE"

#define MQTT_BROKER_HOST "192.168.1.100"
#define MQTT_BROKER_PORT 1883
#define MQTT_TOPIC "driftwise/devices/ESP32-HW-01/telemetry"

// Configurable sensor pin assignments (do not assume fixed board wiring)
#define PIN_I2C_SDA 21
#define PIN_I2C_SCL 22
#define PIN_STATUS_LED 2
#define TELEMETRY_INTERVAL_MS 10000

// Set to 1 when TensorFlowLite_ESP32 and exported model_data.h are linked
#define ENABLE_TFLM_INFERENCE 0

#endif // DRIFTWISE_CONFIG_H
