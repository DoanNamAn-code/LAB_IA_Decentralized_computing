#ifndef MQTT_CONNECT_H
#define MQTT_CONNECT_H

#include "freertos/FreeRTOS.h"
#include "freertos/event_groups.h"
#include "ring_buffer.h"

#define MQTT_BROKER_URI   "mqtt://172.20.10.2:1883"
#define TOPIC_CAM_IMAGE   "team_ia/doi2/esp32cam/image"
#define TOPIC_CAM_STATUS  "lab/cam/status"
#define TOPIC_CAM_CMD     "lab/cam/cmd"

extern EventGroupHandle_t wifi_event_group;
#define WIFI_CONNECTED_BIT BIT0

void mqtt_app_start(void);
void mqtt_publish_task(void *pvParameters);

#endif