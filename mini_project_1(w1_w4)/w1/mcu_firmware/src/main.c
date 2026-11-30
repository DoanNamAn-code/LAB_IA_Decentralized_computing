
#include "ring_buffer.h"
#include "connection.h"
#include "data.h"
#include "camera_config.h"
void app_main(void){
    ESP_LOGI("RAM", "thành công");
    esp_err_t ret = nvs_flash_init();
    if (ret == ESP_ERR_NVS_NO_FREE_PAGES || ret == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_ERROR_CHECK(nvs_flash_erase());
        ret = nvs_flash_init();
    }
    ESP_ERROR_CHECK(ret);
    static ring_buffer shared_buffer;
    init(&shared_buffer);
    wifi_event_group = xEventGroupCreate();
    if (camera_init() != ESP_OK){
        return;
    }
    wifi_init_sta();
    mqtt_app_start();
    ESP_LOGI("RAM", "Tong Heap con trong: %lu bytes", esp_get_free_heap_size());
    ESP_LOGI("RAM", "Heap ho tro DMA con trong: %lu bytes", heap_caps_get_free_size(MALLOC_CAP_DMA));
    xTaskCreatePinnedToCore(get_camera_data, "get_camera_data", 4096, &shared_buffer, 5, NULL, 1);
    xTaskCreatePinnedToCore(mqtt_publish_task, "tcp_client_task", 4096, &shared_buffer, 4, NULL, 0);
    
}

