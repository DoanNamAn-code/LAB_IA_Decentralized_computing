#include <WiFi.h>
#include <WiFiProv.h>
#include <esp_wifi.h>
#include <esp_heap_caps.h>
#include "ring_buffer.h"
#include "camera_config.h"
#include "mqtt_connect.h"

#if defined(ESP_ARDUINO_VERSION_MAJOR) && ESP_ARDUINO_VERSION_MAJOR >= 3
#include <esp_srp.h>
#endif

// ================= CẤU HÌNH PROVISIONING =================
const char *PROV_USERNAME     = "wifiprov";     // Username nhập trong app ESP SoftAP Prov (Security 2)
const char *PROV_POP          = "abcd1234";     // Password / PoP nhập trong app ESP SoftAP Prov
const char *PROV_SERVICE_NAME = "PROV_CAM_01";  // Tên Wi-Fi tạm do ESP32 phát ra
const char *PROV_SERVICE_KEY  = "12345678";     // Mật khẩu Wi-Fi tạm (8-63 ký tự, hoặc NULL nếu để mở)

#define RESET_WIFI_PIN 0      // GPIO 0 là nút BOOT (đổi chân khác nếu mạch bạn không có nút BOOT)
#define RESET_HOLD_MS  3000   // Nhấn giữ liên tục 3 giây để xóa Wi-Fi cũ
// =========================================================

EventGroupHandle_t wifi_event_group = NULL;
static ring_buffer shared_buffer;

static volatile bool prov_in_progress = false;
static unsigned long btn_press_start  = 0;
static bool btn_holding               = false;

#if defined(ESP_ARDUINO_VERSION_MAJOR) && ESP_ARDUINO_VERSION_MAJOR >= 3
static char *sec2_salt     = NULL;
static char *sec2_verifier = NULL;
static int   sec2_ver_len  = 0;
static network_prov_security2_params_t sec2_params;

void free_sec2_params() {
    if (sec2_salt != NULL) {
        free(sec2_salt);
        sec2_salt = NULL;
    }
    if (sec2_verifier != NULL) {
        free(sec2_verifier);
        sec2_verifier = NULL;
    }
}
#endif

void check_reset_wifi_button() {
    if (digitalRead(RESET_WIFI_PIN) == LOW) {
        if (!btn_holding) {
            btn_holding = true;
            btn_press_start = millis();
        } else if (millis() - btn_press_start >= RESET_HOLD_MS) {
            Serial.println("\n[WIFI] Da giu nut 3s -> Xoa Wi-Fi trong NVS va khoi dong lai...");
            WiFi.disconnect(true, true);
            esp_wifi_restore();   // Xóa sạch SSID/Pass trong NVS ngay cả khi chưa kết nối được Wi-Fi
            delay(500);
            ESP.restart();
        }
    } else {
        btn_holding = false;
    }
}

void SysProvEvent(arduino_event_t *sys_event) {
    switch (sys_event->event_id) {
        case ARDUINO_EVENT_WIFI_STA_GOT_IP:
            Serial.printf("\n[WIFI] Da ket noi! IP: %s\n",
                          IPAddress(sys_event->event_info.got_ip.ip_info.ip.addr).toString().c_str());
            if (wifi_event_group != NULL) {
                xEventGroupSetBits(wifi_event_group, WIFI_CONNECTED_BIT);
            }
            break;

        case ARDUINO_EVENT_WIFI_STA_DISCONNECTED:
            Serial.println("[WIFI] Mat ket noi Wi-Fi!");
            if (wifi_event_group != NULL) {
                xEventGroupClearBits(wifi_event_group, WIFI_CONNECTED_BIT);
            }
            // Chỉ tự động kết nối lại khi không đang ở giữa quá trình Provisioning
            if (!prov_in_progress) {
                esp_wifi_connect();
            }
            break;

        case ARDUINO_EVENT_PROV_START:
            prov_in_progress = true;
            Serial.printf("[PROV] Chua co Wi-Fi -> Phat SoftAP \"%s\" (Pass: %s)\n",
                          PROV_SERVICE_NAME, PROV_SERVICE_KEY);
            Serial.printf("[PROV] Security 2 -> Username: %s | PoP/Password: %s\n",
                          PROV_USERNAME, PROV_POP);
            break;

        case ARDUINO_EVENT_PROV_CRED_RECV:
            Serial.printf("[PROV] Da nhan SSID: %s\n",
                          (const char *)sys_event->event_info.prov_cred_recv.ssid);
            break;

        case ARDUINO_EVENT_PROV_CRED_FAIL:
            Serial.println("[PROV] Ket noi that bai (sai pass hoac khong thay mang). Hay thu lai tren App!");
#if defined(ESP_ARDUINO_VERSION_MAJOR) && ESP_ARDUINO_VERSION_MAJOR >= 3
            // Đặt lại trạng thái để cho phép nhập lại mật khẩu ngay trên app mà không cần reset mạch
            network_prov_mgr_reset_wifi_sm_state_on_failure();
#endif
            break;

        case ARDUINO_EVENT_PROV_CRED_SUCCESS:
            Serial.println("[PROV] Cau hinh Wi-Fi thanh cong!");
            break;

        case ARDUINO_EVENT_PROV_END:
            prov_in_progress = false;
#if defined(ESP_ARDUINO_VERSION_MAJOR) && ESP_ARDUINO_VERSION_MAJOR >= 3
            free_sec2_params();
#endif
            Serial.println("[PROV] Da tat SoftAP va giai phong RAM Provisioning.");
            break;

        default:
            break;
    }
}

void get_camera_data(void *pvParameters) {
    ring_buffer *cam_rb = (ring_buffer *)pvParameters;
    while (1) {
        camera_fb_t *fb = esp_camera_fb_get();
        if (!fb) {
            vTaskDelay(pdMS_TO_TICKS(100));
            continue;
        }
        rb_push_over(cam_rb, fb);
        vTaskDelay(pdMS_TO_TICKS(200));
    }
}

void setup() {
    Serial.begin(115200);
    delay(500);
    Serial.println("\n[MAIN] Khoi dong he thong OV7670 tren Arduino IDE...");

    pinMode(RESET_WIFI_PIN, INPUT_PULLUP);
    rb_init(&shared_buffer);

    // 1. Khởi tạo Camera trước để lấy vùng RAM DMA sạch (tạm khóa khi test Wi-Fi)
    // if (camera_init() != ESP_OK) {
    //     Serial.println("[MAIN] Dung chuong trinh do loi Camera!");
    //     return;
    // }

    // 2. Khởi tạo Wi-Fi Provisioning (tự dùng Wi-Fi cũ trong NVS nếu đã lưu)
    wifi_event_group = xEventGroupCreate();
    WiFi.onEvent(SysProvEvent);

#if defined(ESP_ARDUINO_VERSION_MAJOR) && ESP_ARDUINO_VERSION_MAJOR >= 3
    Serial.println("[PROV] Dang sinh khoa bao mat SRP6a (Security 2)...");
    esp_err_t srp_err = esp_srp_gen_salt_verifier(
        PROV_USERNAME, (int)strlen(PROV_USERNAME),
        PROV_POP,      (int)strlen(PROV_POP),
        &sec2_salt,    16,
        &sec2_verifier, &sec2_ver_len
    );

    if (srp_err != ESP_OK) {
        Serial.printf("[PROV] Loi sinh khoa SRP6a! Ma loi: 0x%x\n", srp_err);
        return;
    }

    sec2_params.salt         = sec2_salt;
    sec2_params.salt_len     = 16;
    sec2_params.verifier     = sec2_verifier;
    sec2_params.verifier_len = (uint16_t)sec2_ver_len;

    WiFiProv.beginProvision(
        NETWORK_PROV_SCHEME_SOFTAP,
        NETWORK_PROV_SCHEME_HANDLER_NONE,
        NETWORK_PROV_SECURITY_2,
        (const char *)&sec2_params,  // Truyền con trỏ cấu trúc sec2_params thay vì chuỗi thô
        PROV_SERVICE_NAME,
        PROV_SERVICE_KEY,
        NULL,
        false
    );
#else
    WiFiProv.beginProvision(
        WIFI_PROV_SCHEME_SOFTAP,
        WIFI_PROV_SCHEME_HANDLER_NONE,
        WIFI_PROV_SECURITY_1,
        PROV_POP,
        PROV_SERVICE_NAME,
        PROV_SERVICE_KEY,
        NULL,
        false
    );
#endif

    // Chờ đến khi vừa có IP vừa tắt xong SoftAP (trả RAM trước khi mở MQTT)
    // Vẫn kiểm tra nút BOOT ngay lúc chờ để đổi Wi-Fi được khi mang sang nơi khác
    Serial.println("[WIFI] Dang cho ket noi Wi-Fi hoac cau hinh moi...");
    while (((xEventGroupGetBits(wifi_event_group) & WIFI_CONNECTED_BIT) == 0) || prov_in_progress) {
        check_reset_wifi_button();
        vTaskDelay(pdMS_TO_TICKS(50));
    }

#if defined(ESP_ARDUINO_VERSION_MAJOR) && ESP_ARDUINO_VERSION_MAJOR >= 3
    // Đảm bảo giải phóng bộ nhớ khóa ngay cả khi bỏ qua bước Provisioning (đã có Wi-Fi trong NVS)
    free_sec2_params();
#endif

    Serial.printf("[RAM] Tong Heap trong: %lu bytes | Heap DMA trong: %lu bytes\n",
                  (unsigned long)ESP.getFreeHeap(),
                  (unsigned long)heap_caps_get_free_size(MALLOC_CAP_DMA));

    // 3. Khởi động MQTT và tạo 2 Task chạy trên 2 nhân
    // mqtt_app_start();
    // xTaskCreatePinnedToCore(get_camera_data, "get_camera_data", 4096, &shared_buffer, 5, NULL, 1);
    // xTaskCreatePinnedToCore(mqtt_publish_task, "mqtt_publish_task", 4096, &shared_buffer, 4, NULL, 0);
}

void loop() {
    // Theo dõi nút BOOT để xóa Wi-Fi bất cứ lúc nào mà không cản trở 2 Task FreeRTOS
    check_reset_wifi_button();
    vTaskDelay(pdMS_TO_TICKS(50));
}