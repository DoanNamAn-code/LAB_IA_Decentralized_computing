import time
import paho.mqtt.client as mqtt

BROKER_HOST = "127.0.0.1"
BROKER_PORT = 1883
TOPIC = "lab/demo/text"


def on_connect(client, userdata, flags, reason_code, properties=None):
    print(f"[PUBLISHER] Da ket noi Broker (code={reason_code})")


def main():
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="pub_client_01")
    client.on_connect = on_connect
    client.connect(BROKER_HOST, BROKER_PORT, keepalive=60)
    client.loop_start()
    time.sleep(0.5)

    # 1. Tự động gửi 1 đoạn text mẫu ngay khi chạy
    sample_text = "Xin chao! Day la doan text mau gui qua MQTT Broker tu code."
    client.publish(TOPIC, sample_text, qos=0)
    print(f"[PUBLISHER] Da gui mau: '{sample_text}'")

    # 2. Cho phép nhập thêm text từ bàn phím để test liên tục
    try:
        while True:
            user_text = input("\nNhap text muon gui (hoac go 'exit' de thoat): ").strip()
            if user_text.lower() == "exit":
                break
            if user_text:
                client.publish(TOPIC, user_text, qos=0)
                print(f"[PUBLISHER] Da gui: '{user_text}'")
    except KeyboardInterrupt:
        pass
    finally:
        client.loop_stop()
        client.disconnect()


if __name__ == "__main__":
    main()