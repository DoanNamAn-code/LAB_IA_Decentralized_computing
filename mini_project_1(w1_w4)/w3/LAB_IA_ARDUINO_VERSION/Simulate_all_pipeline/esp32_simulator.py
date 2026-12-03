import hashlib
import json
import os
import random
import threading
import time
from collections import deque

import cv2
import numpy as np
import paho.mqtt.client as mqtt
import requests

# Tự động nhận thư viện TFLite có sẵn trên máy
Interpreter = None
for mod_name in ("ai_edge_litert.interpreter", "tflite_runtime.interpreter", "tensorflow.lite"):
    try:
        mod = __import__(mod_name, fromlist=["Interpreter"])
        Interpreter = mod.Interpreter
        print(f"[EDGE] Su dung TFLite backend: {mod_name}")
        break
    except ImportError:
        continue

# ===== CẤU HÌNH GIẢ LẬP ESP32 + CAMERA GIÁM SÁT 24/7 =====
DEVICE_ID   = "esp32_ov7670_sim"
BROKER_HOST = "127.0.0.1"
BROKER_PORT = 1883
SERVER_HTTP = "http://127.0.0.1:5000"

TOPIC_TELEMETRY = "esp32/cam/telemetry"
TOPIC_STATUS    = "esp32/cam/status"
TOPIC_CMD       = "esp32/cam/cmd"
TOPIC_OTA       = "esp32/cam/ota"

OV7670_W, OV7670_H = 160, 120
MODEL_INPUT_SIZE   = 96
CONF_THRESHOLD     = 0.80   # Gửi HTTP khi conf <= 0.80
AUDIT_RATE         = 0.05   # 5% random kiểm toán

# --- TẦNG 1: KeyFrame Extraction (32x24 = 768 bytes RAM trên ESP32) ---
SURVEILLANCE_DEFAULT   = True   # True: bật lên là tự giám sát 24/7 ngay
KF_W, KF_H             = 32, 24
KF_CHECK_INTERVAL_SEC  = 0.25   # Kiểm tra chuyển động 4 lần/giây
KF_PIXEL_DIFF_THRESH   = 15     # Độ lệch sáng tối thiểu trên mỗi ô 5x5
KF_MOTION_RATIO_THRESH = 0.05   # > 5% diện tích khung hình đổi mới kích hoạt AI

# --- TẦNG 2: Event-Driven MQTT + Heartbeat ---
HEARTBEAT_INTERVAL_SEC = 30.0   # Cảnh tĩnh vẫn báo 1 lần mỗi 30 giây

# --- TẦNG 3: HTTP Cooldown + Exponential Backoff + Rate Cap ---
HTTP_BASE_COOLDOWN_SEC = 5.0    # Khoảng nghỉ tối thiểu giữa 2 lần gửi ảnh
HTTP_MAX_COOLDOWN_SEC  = 60.0   # Trần thời gian lùi tối đa khi vật gây nhiễu đứng yên
HTTP_MAX_PER_HOUR      = 60     # Trần cứng số ảnh HTTP mỗi giờ

BASE_DIR   = os.path.dirname(os.path.abspath(__file__))
MODELS_DIR = os.path.join(BASE_DIR, "models")
MODEL_PATH = os.path.join(MODELS_DIR, "person_detect_int8.tflite")
os.makedirs(MODELS_DIR, exist_ok=True)


# ===== BỌC BỘ THÔNG DỊCH TFLITE INT8 (HỖ TRỢ HOT-RELOAD OTA) =====
class EdgePersonAI:
    def __init__(self, model_path: str):
        self.lock = threading.Lock()
        self.version = 1
        self.interpreter = None
        self.input_details = None
        self.output_details = None
        self.load_model(model_path, version=1)

    def load_model(self, path: str, version: int) -> bool:
        with self.lock:
            self.version = version
            if Interpreter is None or not os.path.exists(path):
                print(f"[EDGE][WARN] Khong tim thay '{path}' hoac TFLite -> chay che do MOCK AI (v{version})")
                self.interpreter = None
                return False
            try:
                interp = Interpreter(model_path=path)
                interp.allocate_tensors()
                self.interpreter = interp
                self.input_details = interp.get_input_details()[0]
                self.output_details = interp.get_output_details()[0]
                print(f"[EDGE] Da nap model v{version}: {os.path.basename(path)} ({os.path.getsize(path)} bytes)")
                return True
            except Exception as exc:
                print(f"[EDGE][WARN] File '{path}' khong phai TFLite hop le ({exc}) -> giu model cu/MOCK")
                return False

    def preprocess_ov7670(self, gray_160x120: np.ndarray) -> np.ndarray:
        h, w = gray_160x120.shape
        crop = min(w, h)
        ox = (w - crop) // 2
        oy = (h - crop) // 2
        cropped = gray_160x120[oy:oy + crop, ox:ox + crop]
        resized = cv2.resize(cropped, (MODEL_INPUT_SIZE, MODEL_INPUT_SIZE), interpolation=cv2.INTER_NEAREST)
        int8_img = (resized.astype(np.int16) - 128).astype(np.int8)
        return int8_img.reshape(1, MODEL_INPUT_SIZE, MODEL_INPUT_SIZE, 1)

    def infer(self, gray_160x120: np.ndarray) -> dict:
        t0 = time.perf_counter()
        with self.lock:
            ver = self.version
            if self.interpreter is None:
                time.sleep(0.04)
                p_score = round(random.uniform(0.25, 0.95), 3)
                np_score = round(1.0 - p_score, 3)
            else:
                inp = self.preprocess_ov7670(gray_160x120)
                if self.input_details["dtype"] == np.float32:
                    inp = (inp.astype(np.float32) + 128.0) / 255.0
                self.interpreter.set_tensor(self.input_details["index"], inp)
                self.interpreter.invoke()
                raw_out = self.interpreter.get_tensor(self.output_details["index"])[0]
                if self.output_details["dtype"] == np.int8:
                    scale, zp = self.output_details["quantization"]
                    probs = np.clip((raw_out.astype(np.float32) - zp) * scale, 0.0, 1.0)
                else:
                    probs = raw_out.astype(np.float32)
                np_score = float(probs[0])
                p_score = float(probs[1])

        solving_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        if p_score >= np_score:
            label, conf = "person", p_score
        else:
            label, conf = "non_person", np_score

        return {
            "label": label,
            "conf": round(conf, 3),
            "person_score": round(p_score, 3),
            "time_solving_ms": solving_ms,
            "model_version": ver,
        }


# ===== BỘ LỌC 3 TẦNG TẠI EDGE (KEYFRAME + EVENT-DRIVEN + HTTP BACKOFF) =====
class SurveillanceGate:
    def __init__(self):
        self.prev_kf_grid: np.ndarray | None = None
        self.last_mqtt_ts: float = 0.0
        self.last_reported_label: str | None = None

        # Trạng thái kiểm soát HTTP (Tầng 3)
        self.last_http_ts: float = 0.0
        self.last_http_grid: np.ndarray | None = None
        self.similar_low_conf_streak: int = 0
        self.backoff_level: int = 0
        self.http_timestamps: deque[float] = deque()

    @staticmethod
    def to_grid_32x24(gray_160x120: np.ndarray) -> np.ndarray:
        # Gộp trung bình mỗi ô 5x5 -> mảng 32x24 (768 bytes) chống nhiễu hạt OV7670
        return cv2.resize(gray_160x120, (KF_W, KF_H), interpolation=cv2.INTER_AREA)

    @staticmethod
    def motion_ratio(grid_a: np.ndarray, grid_b: np.ndarray | None) -> float:
        if grid_b is None:
            return 1.0
        diff = np.abs(grid_a.astype(np.int16) - grid_b.astype(np.int16))
        return float(np.mean(diff > KF_PIXEL_DIFF_THRESH))

    def check_keyframe(self, grid: np.ndarray, now: float) -> tuple[bool, str, float]:
        ratio = self.motion_ratio(grid, self.prev_kf_grid)
        if ratio >= KF_MOTION_RATIO_THRESH:
            self.prev_kf_grid = grid.copy()
            return True, "MOTION_KEYFRAME", ratio
        if (now - self.last_mqtt_ts) >= HEARTBEAT_INTERVAL_SEC:
            self.prev_kf_grid = grid.copy()
            return True, "HEARTBEAT", ratio
        return False, "STATIC_SKIP", ratio

    def current_cooldown_sec(self) -> float:
        return min(HTTP_BASE_COOLDOWN_SEC * (2 ** self.backoff_level), HTTP_MAX_COOLDOWN_SEC)

    def prune_hourly_window(self, now: float):
        while self.http_timestamps and (now - self.http_timestamps[0]) > 3600.0:
            self.http_timestamps.popleft()

    def evaluate_http_permission(self, grid: np.ndarray, now: float, force: bool) -> tuple[bool, str]:
        self.prune_hourly_window(now)
        if force:
            return True, "MANUAL_FORCE"

        if len(self.http_timestamps) >= HTTP_MAX_PER_HOUR:
            return False, f"RATE_CAP ({HTTP_MAX_PER_HOUR}/h)"

        # Nếu cảnh hiện tại khác hẳn ảnh HTTP gần nhất -> vật thể mới xuất hiện -> reset backoff
        if self.last_http_grid is not None:
            scene_change = self.motion_ratio(grid, self.last_http_grid)
            if scene_change >= KF_MOTION_RATIO_THRESH:
                self.similar_low_conf_streak = 0
                self.backoff_level = 0

        cd = self.current_cooldown_sec()
        remain = cd - (now - self.last_http_ts)
        if remain > 0:
            return False, f"COOLDOWN ({remain:.1f}s / {cd:.0f}s)"

        return True, "ALLOWED"

    def record_http_sent(self, grid: np.ndarray, now: float, is_low_conf: bool):
        if is_low_conf and self.last_http_grid is not None:
            scene_change = self.motion_ratio(grid, self.last_http_grid)
            if scene_change < KF_MOTION_RATIO_THRESH:
                self.similar_low_conf_streak += 1
                if self.similar_low_conf_streak >= 2:
                    self.backoff_level = min(self.backoff_level + 1, 4)  # 5 -> 10 -> 20 -> 40 -> 60s
            else:
                self.similar_low_conf_streak = 0
                self.backoff_level = 0

        self.last_http_ts = now
        self.last_http_grid = grid.copy()
        self.http_timestamps.append(now)

    def should_publish_mqtt(self, label: str, now: float, trigger_reason: str, force: bool) -> tuple[bool, str]:
        if force:
            return True, "MANUAL"
        if label != self.last_reported_label:
            return True, "STATE_CHANGE"
        if trigger_reason == "HEARTBEAT" or (now - self.last_mqtt_ts) >= HEARTBEAT_INTERVAL_SEC:
            return True, "HEARTBEAT"
        return False, "UNCHANGED_STATE"

    def record_mqtt_sent(self, label: str, now: float):
        self.last_reported_label = label
        self.last_mqtt_ts = now


# ===== MQTT CLIENT + OTA HANDLER =====
def create_mqtt_client(client_id: str):
    if hasattr(mqtt, "CallbackAPIVersion"):
        return mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id)
    return mqtt.Client(client_id=client_id)


ai_engine = EdgePersonAI(MODEL_PATH)
gate = SurveillanceGate()
manual_capture_trigger = threading.Event()

last_hud = {
    "edge": "---",
    "final": "---",
    "route": "Dang khoi dong 24/7...",
    "ms": 0.0,
    "motion_pct": 0.0,
}


def compute_image_metrics(gray_img: np.ndarray) -> tuple[float, float]:
    bright = round(float(np.mean(gray_img)), 2)
    sharpness = round(float(cv2.Laplacian(gray_img, cv2.CV_64F).var()), 2)
    return bright, sharpness


def handle_ota_download(ota_info: dict):
    new_ver = int(ota_info.get("model_version", 0))
    url = ota_info.get("url", "")
    expected_sha = ota_info.get("sha256", "")
    if new_ver <= ai_engine.version or not url:
        return

    print(f"[EDGE][OTA] Nhan thong bao model v{new_ver}. Dang tai tu {url} ...")
    try:
        resp = requests.get(url, timeout=15)
        resp.raise_for_status()
        data = resp.content
        actual_sha = hashlib.sha256(data).hexdigest()
        if expected_sha and actual_sha != expected_sha:
            print("[EDGE][OTA] LOI SHA-256 khong khop! Huy cap nhat.")
            return

        save_path = os.path.join(MODELS_DIR, f"active_model_v{new_ver}.tflite")
        with open(save_path, "wb") as f:
            f.write(data)

        ai_engine.load_model(save_path, version=new_ver)
        print(f"[EDGE][OTA] Cap nhat & hot-reload thanh cong len model v{new_ver}!")
    except Exception as exc:
        print(f"[EDGE][OTA] That bai: {exc}")


def on_connect(client, userdata, flags, reason_code, properties=None):
    print(f"[EDGE][MQTT] Da ket noi Broker ({BROKER_HOST}:{BROKER_PORT})")
    client.subscribe([(TOPIC_CMD, 0), (TOPIC_OTA, 0)])
    client.publish(TOPIC_STATUS, "ONLINE", qos=0, retain=True)


def on_message(client, userdata, msg):
    text = msg.payload.decode("utf-8", errors="replace").strip()
    if msg.topic == TOPIC_CMD and text.upper() == "CAPTURE":
        print("[EDGE][MQTT] Nhan lenh CAPTURE thu cong tu Web!")
        manual_capture_trigger.set()
    elif msg.topic == TOPIC_OTA:
        try:
            ota_info = json.loads(text)
            threading.Thread(target=handle_ota_download, args=(ota_info,), daemon=True).start()
        except json.JSONDecodeError:
            pass


mqtt_client = create_mqtt_client(DEVICE_ID)
mqtt_client.on_connect = on_connect
mqtt_client.on_message = on_message


# ===== PIPELINE XỬ LÝ 1 KEYFRAME =====
def process_keyframe(gray_ov7670: np.ndarray, grid_32x24: np.ndarray, trigger_reason: str, force: bool):
    now = time.time()

    # 1. Tính 100% thông số chất lượng ảnh ngay tại Edge (< 1 ms)
    photo_bright, photo_sharpness = compute_image_metrics(gray_ov7670)

    # 2. Chạy suy luận Tiny-CNN INT8 tại biên
    res = ai_engine.infer(gray_ov7670)
    is_low_conf = res["conf"] <= CONF_THRESHOLD
    is_audit = (not is_low_conf) and (random.random() < AUDIT_RATE)
    wants_http = is_low_conf or is_audit

    # 3. Kiểm tra Tầng 3 (Cooldown / Exponential Backoff / Rate Cap) cho nhánh HTTP
    send_http = False
    http_block_reason = ""
    if wants_http:
        send_http, http_block_reason = gate.evaluate_http_permission(grid_32x24, now, force=force)

    # 4. Kiểm tra Tầng 2 (Event-Driven MQTT + Heartbeat)
    should_mqtt, mqtt_reason = gate.should_publish_mqtt(res["label"], now, trigger_reason, force=force)
    if send_http:
        should_mqtt = True  # Vẫn bắn telemetry đánh dấu sent_to_server=True

    final_label = res["label"]
    route_desc = ""

    # 5. Gửi MQTT Telemetry nếu vượt Tầng 2
    if should_mqtt:
        channel_hint = "MQTT_THROTTLED" if (wants_http and not send_http) else "MQTT_HIGH_CONF"
        telemetry = {
            "device_id": DEVICE_ID,
            "label": res["label"],
            "conf": res["conf"],
            "time_solving_ms": res["time_solving_ms"],
            "sent_ts_ms": round(time.time() * 1000.0, 2),
            "photo_bright": photo_bright,
            "photo_sharpness": photo_sharpness,
            "model_version": res["model_version"],
            "sent_to_server": send_http,
            "channel_hint": channel_hint,
            "trigger": trigger_reason if not force else "MANUAL",
        }
        mqtt_client.publish(TOPIC_TELEMETRY, json.dumps(telemetry), qos=0)
        if not send_http:
            gate.record_mqtt_sent(res["label"], now)

    # 6. Thực thi nhánh HTTP nếu được phép
    if send_http:
        reason = "low_conf" if is_low_conf else "random_audit"
        http_sent_ms = time.time() * 1000.0
        try:
            resp = requests.post(
                f"{SERVER_HTTP}/api/infer_hard",
                files={"photo": ("frame.raw", gray_ov7670.tobytes(), "application/octet-stream")},
                data={
                    "device_id": DEVICE_ID,
                    "edge_label": res["label"],
                    "edge_conf": str(res["conf"]),
                    "time_solving_ms": str(res["time_solving_ms"]),
                    "sent_ts_ms": str(http_sent_ms),
                    "reason": reason,
                    "model_version": str(res["model_version"]),
                    "width": str(OV7670_W),
                    "height": str(OV7670_H),
                },
                timeout=5,
            )
            srv = resp.json()
            final_label = srv.get("final_label", res["label"])
            gate.record_http_sent(grid_32x24, now, is_low_conf=is_low_conf)
            gate.record_mqtt_sent(final_label, now)
            route_desc = f"HTTP {reason.upper()} -> Large:{srv.get('large_label')} (CD:{gate.current_cooldown_sec():.0f}s)"
            print(
                f"[HTTP RESCUE] ({trigger_reason}) Edge={res['label']}({res['conf']:.2f}) "
                f"-> Final={final_label} (Match={srv.get('match_edge')}) | NextCD={gate.current_cooldown_sec():.0f}s"
            )
        except Exception as exc:
            route_desc = f"HTTP LOI -> Fallback Edge"
            print(f"[EDGE][WARN] Khong goi duoc HTTP Server: {exc}")
    else:
        if wants_http:
            route_desc = f"HTTP BLOCKED: {http_block_reason} | MQTT:{mqtt_reason}"
            print(f"[THROTTLED] Edge={res['label']}({res['conf']:.2f}) | {http_block_reason}")
        elif should_mqtt:
            route_desc = f"MQTT {mqtt_reason} (conf>0.8, 0B photo)"
            print(
                f"[EDGE MQTT] ({mqtt_reason}) {final_label} (conf={res['conf']:.3f}) | "
                f"{res['time_solving_ms']}ms | Bright={photo_bright} Sharp={photo_sharpness}"
            )
        else:
            route_desc = f"EDGE ONLY (Trang thai khong doi -> khong ghi DB)"

    last_hud["edge"] = f"{res['label']} ({res['conf']:.2f})"
    last_hud["final"] = final_label
    last_hud["route"] = route_desc
    last_hud["ms"] = res["time_solving_ms"]


def main():
    mqtt_client.connect_async(BROKER_HOST, BROKER_PORT, 60)
    mqtt_client.loop_start()

    cap = cv2.VideoCapture(1)
    use_mock_cam = not cap.isOpened()
    if use_mock_cam:
        print("[EDGE][WARN] Khong mo duoc Webcam -> dung khung hinh gia lap.")
    else:
        print("[EDGE] Camera 24/7 san sang! Phim: [M]=Bat/Tat 24/7 | [SPACE]=Ep chup | [Q]=Thoat")

    surveillance_mode = SURVEILLANCE_DEFAULT
    last_kf_check_ts = 0.0

    try:
        while True:
            if use_mock_cam:
                frame = np.random.randint(40, 210, (240, 320, 3), dtype=np.uint8)
                cv2.putText(frame, "MOCK OV7670 CAM", (45, 120), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
            else:
                ok, frame = cap.read()
                if not ok:
                    time.sleep(0.05)
                    continue

            now = time.time()
            force_manual = manual_capture_trigger.is_set()

            if force_manual or (surveillance_mode and (now - last_kf_check_ts >= KF_CHECK_INTERVAL_SEC)):
                last_kf_check_ts = now
                gray_ov7670 = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                gray_ov7670 = cv2.resize(gray_ov7670, (OV7670_W, OV7670_H), interpolation=cv2.INTER_AREA)
                grid = gate.to_grid_32x24(gray_ov7670)

                if force_manual:
                    manual_capture_trigger.clear()
                    gate.prev_kf_grid = grid.copy()
                    last_hud["motion_pct"] = 100.0
                    process_keyframe(gray_ov7670, grid, trigger_reason="MANUAL", force=True)
                else:
                    is_kf, kf_reason, ratio = gate.check_keyframe(grid, now)
                    last_hud["motion_pct"] = round(ratio * 100.0, 1)
                    if is_kf:
                        process_keyframe(gray_ov7670, grid, trigger_reason=kf_reason, force=False)

            # Hiển thị HUD giám sát trực quan
            gate.prune_hourly_window(now)
            preview = cv2.resize(frame, (600, 450))
            cv2.rectangle(preview, (0, 0), (600, 118), (18, 22, 32), -1)

            mode_txt = "24/7 SURVEILLANCE" if surveillance_mode else "MANUAL ONLY"
            cv2.putText(
                preview,
                f"ESP32 SIM | {mode_txt} | Model v{ai_engine.version} | {last_hud['ms']}ms",
                (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.54, (0, 255, 255), 1,
            )
            cv2.putText(
                preview,
                f"KeyFrame Motion: {last_hud['motion_pct']:4.1f}% (Thr:{KF_MOTION_RATIO_THRESH*100:.0f}%) | "
                f"HTTP Quota: {len(gate.http_timestamps)}/{HTTP_MAX_PER_HOUR} | CD: {gate.current_cooldown_sec():.0f}s",
                (10, 48), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (255, 200, 80), 1,
            )
            cv2.putText(
                preview,
                f"Edge: {last_hud['edge']}  ==>  OUTPUT: {last_hud['final']}",
                (10, 76), cv2.FONT_HERSHEY_SIMPLEX, 0.58, (0, 255, 100), 2,
            )
            cv2.putText(
                preview,
                f"Route: {last_hud['route']}",
                (10, 102), cv2.FONT_HERSHEY_SIMPLEX, 0.46, (210, 210, 210), 1,
            )
            cv2.imshow("ESP32 24/7 Camera Simulator (M: 24/7 | SPACE: Chup | Q: Thoat)", preview)

            key = cv2.waitKey(30) & 0xFF
            if key == ord("q"):
                break
            elif key == ord(" "):
                manual_capture_trigger.set()
            elif key == ord("m"):
                surveillance_mode = not surveillance_mode
                print(f"[EDGE] Che do giam sat 24/7: {'BAT' if surveillance_mode else 'TAT'}")
    finally:
        mqtt_client.publish(TOPIC_STATUS, "OFFLINE", qos=0, retain=True)
        time.sleep(0.2)
        mqtt_client.loop_stop()
        if not use_mock_cam:
            cap.release()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()