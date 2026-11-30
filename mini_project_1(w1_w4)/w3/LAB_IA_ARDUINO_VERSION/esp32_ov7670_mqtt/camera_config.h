#ifndef CAMERA_CONFIG_H
#define CAMERA_CONFIG_H

#include <Arduino.h>
#include "esp_camera.h"

// Bật dòng này khi nạp cho ESP32-CAM; thêm // phía trước nếu nạp cho ESP32 + OV7670
//#define USE_ESP32_CAM

#ifdef USE_ESP32_CAM
  // --- CẤU HÌNH CHO AI-THINKER ESP32-CAM (OV2640) ---
  #define CAM_PIN_PWDN    32
  #define CAM_PIN_RESET   -1
  #define CAM_PIN_XCLK     0
  #define CAM_PIN_SIOD    26
  #define CAM_PIN_SIOC    27
  #define CAM_PIN_D7      35
  #define CAM_PIN_D6      34
  #define CAM_PIN_D5      39
  #define CAM_PIN_D4      36
  #define CAM_PIN_D3      21
  #define CAM_PIN_D2      19
  #define CAM_PIN_D1      18
  #define CAM_PIN_D0       5
  #define CAM_PIN_VSYNC   25
  #define CAM_PIN_HREF    23
  #define CAM_PIN_PCLK    22
  #define CAM_XCLK_FREQ   20000000
#else
  // --- CẤU HÌNH CHO ESP32 THƯỜNG + OV7670 ---
  #define CAM_PIN_PWDN    -1
  #define CAM_PIN_RESET   -1
  #define CAM_PIN_XCLK    21
  #define CAM_PIN_SIOD    26
  #define CAM_PIN_SIOC    27
  #define CAM_PIN_D7      35
  #define CAM_PIN_D6      34
  #define CAM_PIN_D5      39
  #define CAM_PIN_D4      36
  #define CAM_PIN_D3      19
  #define CAM_PIN_D2      18
  #define CAM_PIN_D1      17
  #define CAM_PIN_D0      16
  #define CAM_PIN_VSYNC   25
  #define CAM_PIN_HREF    23
  #define CAM_PIN_PCLK    22
  #define CAM_XCLK_FREQ   10000000
#endif

inline esp_err_t camera_init(void) {
    camera_config_t config = {};
    config.pin_pwdn     = CAM_PIN_PWDN;
    config.pin_reset    = CAM_PIN_RESET;
    config.pin_xclk     = CAM_PIN_XCLK;
    config.pin_sccb_sda = CAM_PIN_SIOD;
    config.pin_sccb_scl = CAM_PIN_SIOC;

    config.pin_d7       = CAM_PIN_D7;
    config.pin_d6       = CAM_PIN_D6;
    config.pin_d5       = CAM_PIN_D5;
    config.pin_d4       = CAM_PIN_D4;
    config.pin_d3       = CAM_PIN_D3;
    config.pin_d2       = CAM_PIN_D2;
    config.pin_d1       = CAM_PIN_D1;
    config.pin_d0       = CAM_PIN_D0;
    config.pin_vsync    = CAM_PIN_VSYNC;
    config.pin_href     = CAM_PIN_HREF;
    config.pin_pclk     = CAM_PIN_PCLK;

    config.xclk_freq_hz = CAM_XCLK_FREQ;
    config.ledc_timer   = LEDC_TIMER_0;
    config.ledc_channel = LEDC_CHANNEL_0;

    config.pixel_format = PIXFORMAT_GRAYSCALE; // 160x120 (19,200 bytes)
    config.frame_size   = FRAMESIZE_QQVGA;
    config.jpeg_quality = 12;
    config.fb_count     = 2;
    config.fb_location  = psramFound() ? CAMERA_FB_IN_PSRAM : CAMERA_FB_IN_DRAM;
    config.grab_mode    = CAMERA_GRAB_LATEST;

    esp_err_t err = esp_camera_init(&config);
    if (err != ESP_OK) {
        Serial.printf("[CAMERA] Khoi tao that bai! Ma loi: 0x%x\n", err);
        return err;
    }

    Serial.println("[CAMERA] Khoi tao thanh cong!");
    return ESP_OK;
}

#endif