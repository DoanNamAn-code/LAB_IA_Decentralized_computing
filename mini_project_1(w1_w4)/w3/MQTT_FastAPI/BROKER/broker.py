import asyncio
from amqtt.broker import Broker

async def main():
    config = {
        "listeners": {
            "default": {
                "type": "tcp",
                "bind": "127.0.0.1:1883"
            }
        },
        "sys_interval": 0,
        "auth": {
            "allow-anonymous": True
        }
    }

    broker = Broker(config)
    await broker.start()

    print("MQTT Broker is running on port 1883!")

    try:
        await asyncio.Event().wait()
    finally:
        await broker.shutdown()

asyncio.run(main())
