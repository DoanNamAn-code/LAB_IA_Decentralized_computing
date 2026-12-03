#pragma once

#include <Arduino.h>
#include <Chirale_TensorFlowLite.h>
#include "tensorflow/lite/micro/micro_mutable_op_resolver.h"
#include "tensorflow/lite/micro/micro_interpreter.h"
#include "tensorflow/lite/schema/schema_generated.h"

#include "model_data.h"

// ===== CẤU HÌNH BỘ NHỚ & NGƯỠNG =====
// Đỉnh RAM của Tiny-CNN (96x96x1 -> 48x48x16) khoảng ~48-55 KB.
// Cấp tạm 68 KB, sau khi chạy lần đầu xem log "Arena used" để cắt sát lại.
constexpr int kTensorArenaSize = 68 * 1024;
constexpr int kModelInputW     = 96;
constexpr int kModelInputH     = 96;
constexpr float kPersonThresh  = 0.60f;  // Ngưỡng báo có người (0.55 - 0.70)

// Mảng tĩnh nằm ở .bss (DRAM nội), căn lề 16-byte cho TFLM
alignas(16) static uint8_t g_tensor_arena[kTensorArenaSize];

// Các con trỏ tĩnh quản lý Interpreter
static const tflite::Model*       g_model       = nullptr;
static tflite::MicroInterpreter*  g_interpreter = nullptr;
static TfLiteTensor*              g_input       = nullptr;
static TfLiteTensor*              g_output      = nullptr;

// Kết quả suy luận gọn nhẹ
struct PersonDetectResult {
    bool     ok;
    bool     is_person;
    float    person_score;
    float    non_person_score;
    uint32_t preprocess_us;
    uint32_t inference_ms;
};

// =========================================================================
// 1. KHỞI TẠO MÔ HÌNH TFLITE MICRO (Gọi 1 lần trong setup() trước khi bật Wi-Fi)
// =========================================================================
inline bool person_ai_init() {
    g_model = tflite::GetModel(g_person_detect_model_data);
    if (g_model->version() != TFLITE_SCHEMA_VERSION) {
        Serial.printf("[AI] Sai phien ban schema: %d != %d\n",
                      g_model->version(), TFLITE_SCHEMA_VERSION);
        return false;
    }

    // Chỉ đăng ký đúng 6 toán tử có trong TinyCNN_Person_96x96
    static tflite::MicroMutableOpResolver<6> resolver;
    resolver.AddConv2D();
    resolver.AddDepthwiseConv2D();
    resolver.AddAveragePool2D();
    resolver.AddReshape();
    resolver.AddFullyConnected();
    resolver.AddSoftmax();

    static tflite::MicroInterpreter static_interpreter(
        g_model, resolver, g_tensor_arena, kTensorArenaSize
    );
    g_interpreter = &static_interpreter;

    if (g_interpreter->AllocateTensors() != kTfLiteOk) {
        Serial.println("[AI] AllocateTensors THAT BAI! Hay tang kTensorArenaSize.");
        return false;
    }

    g_input  = g_interpreter->input(0);
    g_output = g_interpreter->output(0);

    // Kiểm tra khớp shape [1, 96, 96, 1] và kiểu INT8
    if (g_input->type != kTfLiteInt8 ||
        g_input->dims->data[1] != kModelInputH ||
        g_input->dims->data[2] != kModelInputW ||
        g_input->dims->data[3] != 1) {
        Serial.println("[AI] Input tensor khong khop 96x96x1 INT8!");
        return false;
    }

    Serial.printf("[AI] Khoi tao OK! Arena used: %u / %d bytes | Free Heap: %u bytes\n",
                  (unsigned int)g_interpreter->arena_used_bytes(),
                  kTensorArenaSize,
                  (unsigned int)ESP.getFreeHeap());
    return true;
}

// =========================================================================
// 2. TIỀN XỬ LÝ: Center-crop 120x120 từ ảnh 160x120 -> Resize 96x96 -> INT8
//    Tách riêng bước này để bạn trả buffer DMA camera NGAY trước khi Invoke()
// =========================================================================
inline uint32_t person_ai_preprocess(const uint8_t* src_gray, int src_w, int src_h) {
    uint32_t t0 = micros();

    int8_t* dst = g_input->data.int8;

    // Lấy khung vuông lớn nhất ở giữa ảnh (120x120 từ 160x120) để không méo tỉ lệ người
    const int crop_size = (src_w < src_h) ? src_w : src_h;
    const int offset_x  = (src_w - crop_size) / 2;
    const int offset_y  = (src_h - crop_size) / 2;

    for (int y = 0; y < kModelInputH; ++y) {
        const int src_y = offset_y + (y * crop_size) / kModelInputH;
        const uint8_t* row_ptr = src_gray + (src_y * src_w);
        int8_t* dst_row = dst + (y * kModelInputW);

        for (int x = 0; x < kModelInputW; ++x) {
            const int src_x = offset_x + (x * crop_size) / kModelInputW;
            // Khớp chính xác scale = 1/255, zero_point = -128 -> chỉ cần trừ 128
            dst_row[x] = static_cast<int8_t>(static_cast<int>(row_ptr[src_x]) - 128);
        }
    }

    return micros() - t0;
}

// =========================================================================
// 3. CHẠY SUY LUẬN & GIẢI LƯỢNG TỬ HÓA ĐẦU RA (INT8 -> Xác suất [0.0..1.0])
// =========================================================================
inline PersonDetectResult person_ai_invoke(uint32_t preprocess_us = 0) {
    PersonDetectResult res = {false, false, 0.0f, 0.0f, preprocess_us, 0};

    uint32_t t0 = millis();
    if (g_interpreter->Invoke() != kTfLiteOk) {
        Serial.println("[AI] Invoke() THAT BAI!");
        return res;
    }
    res.inference_ms = millis() - t0;

    // Classes: {0: 'non_person', 1: 'person'}
    const int8_t raw_non_person = g_output->data.int8[0];
    const int8_t raw_person     = g_output->data.int8[1];

    const float out_scale = g_output->params.scale;
    const int   out_zp    = g_output->params.zero_point;

    res.non_person_score = constrain((raw_non_person - out_zp) * out_scale, 0.0f, 1.0f);
    res.person_score     = constrain((raw_person     - out_zp) * out_scale, 0.0f, 1.0f);
    res.is_person        = (res.person_score >= kPersonThresh);
    res.ok               = true;
    return res;
}

// =========================================================================
// 4. ĐÓNG GÓI KẾT QUẢ THÀNH CHUỖI JSON (Không dùng String để chống phân mảnh RAM)
// =========================================================================
inline size_t person_ai_to_json(const PersonDetectResult& res, char* out_buf, size_t buf_size) {
    return snprintf(
        out_buf, buf_size,
        "{\"person\":%s,\"score\":%.3f,\"non_person\":%.3f,\"pre_us\":%lu,\"infer_ms\":%lu,\"free_heap\":%u}",
        res.is_person ? "true" : "false",
        res.person_score,
        res.non_person_score,
        (unsigned long)res.preprocess_us,
        (unsigned long)res.inference_ms,
        (unsigned int)ESP.getFreeHeap()
    );
}