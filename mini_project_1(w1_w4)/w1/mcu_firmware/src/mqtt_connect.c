#include "connection.h"

static const char *TAG = "MQTT_CLIENT";

static esp_mqtt_client_handle_t mqtt_client = NULL;
static EventGroupHandle_t mqtt_event_group = NULL;

#define MQTT_CONNECTED_BIT BIT0
#define CAPTURE_CMD_BIT    BIT1

static void mqtt_event_handler(void *handler_args, esp_event_base_t base, int32_t event_id, void *event_data) {
    esp_mqtt_event_handle_t event = (esp_mqtt_event_handle_t)event_data;

    switch ((esp_mqtt_event_id_t)event_id) {
        case MQTT_EVENT_CONNECTED:
            ESP_LOGI(TAG, "Da ket noi toi MQTT Broker!");
            xEventGroupSetBits(mqtt_event_group, MQTT_CONNECTED_BIT);

            // Báo trạng thái online (Retain = 1) và đăng ký kênh nhận lệnh từ PC
            esp_mqtt_client_publish(mqtt_client, TOPIC_CAM_STATUS, "online", 0, 1, 1);
            esp_mqtt_client_subscribe(mqtt_client, TOPIC_CAM_CMD, 1);
            break;

        case MQTT_EVENT_DISCONNECTED:
            ESP_LOGW(TAG, "Mat ket noi MQTT Broker!");
            xEventGroupClearBits(mqtt_event_group, MQTT_CONNECTED_BIT);
            break;

        case MQTT_EVENT_DATA:
            ESP_LOGI(TAG, "Nhan lenh [%.*s]: %.*s",
                     event->topic_len, event->topic,
                     event->data_len, event->data);

            // Nếu nhận lệnh "CAPTURE" từ PC -> bật cờ kích hoạt chụp 1 tấm
            if (event->data_len >= 7 && strncmp(event->data, "CAPTURE", 7) == 0) {
                xEventGroupSetBits(mqtt_event_group, CAPTURE_CMD_BIT);
            }
            break;

        case MQTT_EVENT_ERROR:
            ESP_LOGE(TAG, "Loi giao thuc/ket noi MQTT!");
            break;

        default:
            break;
    }
}

void mqtt_app_start(void) {
    if (mqtt_event_group == NULL) {
        mqtt_event_group = xEventGroupCreate();
    }

    // Chờ Wi-Fi tối đa 10s để không treo luồng app_main
    xEventGroupWaitBits(wifi_event_group, WIFI_CONNECTED_BIT, pdFALSE, pdTRUE, pdMS_TO_TICKS(10000));

    esp_mqtt_client_config_t mqtt_cfg = {
        .broker.address.uri = MQTT_BROKER_URI,
        .credentials.client_id = "esp32_ov7670_01",
        .session.keepalive = 15,
        .session.last_will = {
            .topic = TOPIC_CAM_STATUS,
            .msg = "offline",
            .msg_len = 7,
            .qos = 1,
            .retain = 1,
        },
        .buffer.size = 1024,
        .buffer.out_size = 20480, // Đủ chứa trọn 1 frame QQVGA Grayscale (19,200 bytes)
    };

    mqtt_client = esp_mqtt_client_init(&mqtt_cfg);
    if (mqtt_client == NULL) {
        ESP_LOGE(TAG, "Khong the khoi tao MQTT Client!");
        return;
    }

    esp_mqtt_client_register_event(mqtt_client, ESP_EVENT_ANY_ID, mqtt_event_handler, NULL);
    esp_mqtt_client_start(mqtt_client);
}

void mqtt_publish_task(void *pvParameters) {
    ring_buffer *cam_buffer = (ring_buffer *)pvParameters;
    camera_fb_t *fb = NULL;

    while (1) {
        // 1. Đợi có Wi-Fi, đã nối Broker VÀ nhận được lệnh "CAPTURE" từ PC
        // (pdTRUE ở tham số thứ 3 giúp tự động xóa CAPTURE_CMD_BIT ngay sau khi nhận lệnh)
        xEventGroupWaitBits(wifi_event_group, WIFI_CONNECTED_BIT, pdFALSE, pdTRUE, portMAX_DELAY);
        xEventGroupWaitBits(mqtt_event_group, MQTT_CONNECTED_BIT | CAPTURE_CMD_BIT, pdTRUE, pdTRUE, portMAX_DELAY);
        xEventGroupSetBits(mqtt_event_group, MQTT_CONNECTED_BIT); // Giữ lại bit trạng thái kết nối MQTT

        // 2. Lấy khung hình mới nhất từ ring_buffer và bắn lên PC
        if (rb_pop(cam_buffer, &fb) && fb != NULL) {
            int msg_id = esp_mqtt_client_publish(
                mqtt_client,
                TOPIC_CAM_IMAGE,
                (const char *)fb->buf,
                fb->len,
                0, // QoS 0
                0  // Retain = false
            );

            if (msg_id >= 0) {
                ESP_LOGI(TAG, "Da chup va gui anh theo lenh (%zu bytes)", fb->len);
            } else {
                ESP_LOGE(TAG, "Gui anh that bai (ma loi: %d)", msg_id);
            }

            esp_camera_fb_return(fb);
            fb = NULL;
        } else {
            ESP_LOGW(TAG, "Ring buffer dang trong, chua co anh de gui!");
        }
    }
}