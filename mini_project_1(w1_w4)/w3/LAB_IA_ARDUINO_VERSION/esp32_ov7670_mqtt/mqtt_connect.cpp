#include <Arduino.h>
#include <string.h>
#include "mqtt_client.h"
#include "mqtt_connect.h"

static esp_mqtt_client_handle_t mqtt_client = NULL;
static EventGroupHandle_t mqtt_event_group = NULL;

#define MQTT_CONNECTED_BIT BIT0
#define CAPTURE_CMD_BIT    BIT1

static void mqtt_event_handler(void *handler_args, esp_event_base_t base, int32_t event_id, void *event_data) {
    esp_mqtt_event_handle_t event = (esp_mqtt_event_handle_t)event_data;

    switch ((esp_mqtt_event_id_t)event_id) {
        case MQTT_EVENT_CONNECTED:
            Serial.println("[MQTT] Da ket noi toi Broker!");
            xEventGroupSetBits(mqtt_event_group, MQTT_CONNECTED_BIT);
            esp_mqtt_client_publish(mqtt_client, TOPIC_CAM_STATUS, "online", 0, 1, 1);
            esp_mqtt_client_subscribe(mqtt_client, TOPIC_CAM_CMD, 1);
            break;

        case MQTT_EVENT_DISCONNECTED:
            Serial.println("[MQTT] Mat ket noi Broker!");
            xEventGroupClearBits(mqtt_event_group, MQTT_CONNECTED_BIT);
            break;

        case MQTT_EVENT_DATA:
            Serial.printf("[MQTT] Nhan lenh [%.*s]: %.*s\n",
                          event->topic_len, event->topic,
                          event->data_len, event->data);
            if (event->data_len >= 7 && strncmp(event->data, "CAPTURE", 7) == 0) {
                xEventGroupSetBits(mqtt_event_group, CAPTURE_CMD_BIT);
            }
            break;

        default:
            break;
    }
}

void mqtt_app_start(void) {
    if (mqtt_event_group == NULL) {
        mqtt_event_group = xEventGroupCreate();
    }

    xEventGroupWaitBits(wifi_event_group, WIFI_CONNECTED_BIT, pdFALSE, pdTRUE, pdMS_TO_TICKS(10000));

    esp_mqtt_client_config_t mqtt_cfg = {};
    mqtt_cfg.broker.address.uri = MQTT_BROKER_URI;
    mqtt_cfg.credentials.client_id = "esp32_ov7670_01";
    mqtt_cfg.session.keepalive = 15;
    mqtt_cfg.session.last_will.topic = TOPIC_CAM_STATUS;
    mqtt_cfg.session.last_will.msg = "offline";
    mqtt_cfg.session.last_will.msg_len = 7;
    mqtt_cfg.session.last_will.qos = 1;
    mqtt_cfg.session.last_will.retain = 1;
    mqtt_cfg.buffer.size = 1024;
    mqtt_cfg.buffer.out_size = 20480; // Đủ chứa trọn 19,200 bytes ảnh QQVGA

    mqtt_client = esp_mqtt_client_init(&mqtt_cfg);
    if (mqtt_client == NULL) {
        Serial.println("[MQTT] Loi khoi tao MQTT Client!");
        return;
    }

    esp_mqtt_client_register_event(mqtt_client, (esp_mqtt_event_id_t)ESP_EVENT_ANY_ID, mqtt_event_handler, NULL);
    esp_mqtt_client_start(mqtt_client);
}

void mqtt_publish_task(void *pvParameters) {
    ring_buffer *cam_buffer = (ring_buffer *)pvParameters;
    camera_fb_t *fb = NULL;

    while (1) {
        xEventGroupWaitBits(wifi_event_group, WIFI_CONNECTED_BIT, pdFALSE, pdTRUE, portMAX_DELAY);
        xEventGroupWaitBits(mqtt_event_group, MQTT_CONNECTED_BIT | CAPTURE_CMD_BIT, pdTRUE, pdTRUE, portMAX_DELAY);
        xEventGroupSetBits(mqtt_event_group, MQTT_CONNECTED_BIT);

        if (rb_pop(cam_buffer, &fb) && fb != NULL) {
            int msg_id = esp_mqtt_client_publish(
                mqtt_client,
                TOPIC_CAM_IMAGE,
                (const char *)fb->buf,
                fb->len,
                0,
                0
            );
            if (msg_id >= 0) {
                Serial.printf("[MQTT] Da gui anh (%u bytes)\n", fb->len);
            } else {
                Serial.printf("[MQTT] Gui anh that bai (ma loi: %d)\n", msg_id);
            }
            esp_camera_fb_return(fb);
            fb = NULL;
        } else {
            Serial.println("[MQTT] Ring buffer dang trong!");
        }
    }
}