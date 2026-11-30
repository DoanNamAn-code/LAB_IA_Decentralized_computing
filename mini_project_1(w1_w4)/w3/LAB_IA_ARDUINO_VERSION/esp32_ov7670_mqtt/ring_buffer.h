#ifndef RING_BUFFER_H
#define RING_BUFFER_H

#include <stdbool.h>
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "esp_camera.h"

#define BUFFER_CAPACITY 1

typedef struct {
    camera_fb_t *data[BUFFER_CAPACITY];
    int head;
    int tail;
    int count;
    SemaphoreHandle_t mutex;
} ring_buffer;

void rb_init(ring_buffer *rb);
bool rb_push(ring_buffer *rb, camera_fb_t *item);
bool rb_push_over(ring_buffer *rb, camera_fb_t *item);
bool rb_pop(ring_buffer *rb, camera_fb_t **item);

#endif