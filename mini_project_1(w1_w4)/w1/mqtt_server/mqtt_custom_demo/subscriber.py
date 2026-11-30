import paho.mqtt.client as mqtt

BROKER_HOST = "127.0.0.1"
BROKER_PORT = 1883
TOPIC = "lab/demo/text"


def on_connect(client, userdata, flags, reason_code, properties=None):
    print(f"[SUBSCRIBER] Da ket noi Broker (code={reason_code})")
    client.subscribe(TOPIC, qos=0)
    print(f"[SUBSCRIBER] Dang lang nghe topic '{TOPIC}'...\n")


def on_message(client, userdata, msg):
    text = msg.payload.decode("utf-8", errors="replace")
    print(f"[NHAN DUOC] Topic: {msg.topic} | Noi dung: {text}")


def main():
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="sub_client_01")
    client.on_connect = on_connect
    client.on_message = on_message

    client.connect(BROKER_HOST, BROKER_PORT, keepalive=60)
    client.loop_forever()


if __name__ == "__main__":
    main()