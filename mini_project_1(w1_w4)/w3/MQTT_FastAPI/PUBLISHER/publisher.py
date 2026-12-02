import paho.mqtt.client as mqtt

client = mqtt.Client(
    callback_api_version=mqtt.CallbackAPIVersion.VERSION2
)

client.connect("127.0.0.1", 1883, 60)
client.loop_start()

print("MQTT Publisher")
print("Type your message (type 'exit' to quit)")

try:
    while True:
        message = input("You: ")

        if message.lower() == "exit":
            break

        client.publish("chat/message", message)

finally:
    client.loop_stop()
    client.disconnect()
