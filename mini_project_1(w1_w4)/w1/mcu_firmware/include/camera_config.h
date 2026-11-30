#ifndef CAMERA_CONFIG_H
#define CAMERA_CONFIG_H

#include "base_lib.h"
#define CAM_PIN_PWDN    -1   // Nối cứng chân PWDN của OV7670 xuống GND
#define CAM_PIN_RESET   -1   // Nối cứng chân RET của OV7670 lên 3V3
#define CAM_PIN_XCLK    21   // Nối vào chân XLK của OV7670
#define CAM_PIN_SIOD    26   // Nối vào chân SIOD (SDA)
#define CAM_PIN_SIOC    27   // Nối vào chân SIOC (SCL)

#define CAM_PIN_D7      35
#define CAM_PIN_D6      34
#define CAM_PIN_D5      39
#define CAM_PIN_D4      36
#define CAM_PIN_D3      19
#define CAM_PIN_D2      18
#define CAM_PIN_D1      17
#define CAM_PIN_D0      16

#define CAM_PIN_VSYNC   25   // Nối vào chân VS (VSYNC)
#define CAM_PIN_HREF    23   // Nối vào chân HS (HREF)
#define CAM_PIN_PCLK    22   // Nối vào chân PLK (PCLK)


esp_err_t camera_init(void);
#endif
