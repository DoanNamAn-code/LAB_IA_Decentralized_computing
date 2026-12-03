import asyncio
import struct
from datetime import datetime

HOST = "0.0.0.0"
PORT = 1883


def log(msg: str):
    ts = datetime.now().strftime("%H:%M:%S")
    print(f"[{ts}][BROKER] {msg}", flush=True)


def encode_remaining_length(length: int) -> bytes:
    out = bytearray()
    while True:
        byte = length % 128
        length //= 128
        if length > 0:
            byte |= 0x80
        out.append(byte)
        if length == 0:
            break
    return bytes(out)


async def read_remaining_length(reader: asyncio.StreamReader) -> int:
    multiplier = 1
    value = 0
    for _ in range(4):
        b = (await reader.readexactly(1))[0]
        value += (b & 0x7F) * multiplier
        if (b & 0x80) == 0:
            return value
        multiplier *= 128
    raise ValueError("Malformed Remaining Length")


def topic_matches(sub_filter: str, topic: str) -> bool:
    f_parts = sub_filter.split("/")
    t_parts = topic.split("/")
    for i, f in enumerate(f_parts):
        if f == "#":
            return True
        if i >= len(t_parts):
            return False
        if f != "+" and f != t_parts[i]:
            return False
    return len(f_parts) == len(t_parts)


def build_publish_packet(topic: str, payload: bytes) -> bytes:
    topic_bytes = topic.encode("utf-8")
    body = struct.pack("!H", len(topic_bytes)) + topic_bytes + payload
    return b"\x30" + encode_remaining_length(len(body)) + body


class ClientSession:
    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        self.reader = reader
        self.writer = writer
        self.client_id = "unknown"
        self.subscriptions: set[str] = set()
        self.peer = writer.get_extra_info("peername")

    async def send(self, data: bytes):
        self.writer.write(data)
        await self.writer.drain()


class MiniMQTTBroker:
    def __init__(self):
        self.clients: set[ClientSession] = set()
        self.retained: dict[str, bytes] = {}

    async def dispatch_publish(self, topic: str, msg: bytes):
        packet = build_publish_packet(topic, msg)
        dead_clients = []
        for client in list(self.clients):
            if any(topic_matches(f, topic) for f in client.subscriptions):
                try:
                    await client.send(packet)
                except Exception:
                    dead_clients.append(client)
        for dc in dead_clients:
            self.clients.discard(dc)

    async def handle_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        session = ClientSession(reader, writer)
        self.clients.add(session)
        try:
            while True:
                first_byte = (await reader.readexactly(1))[0]
                pkt_type = (first_byte >> 4) & 0x0F
                flags = first_byte & 0x0F
                rem_len = await read_remaining_length(reader)
                payload = await reader.readexactly(rem_len) if rem_len > 0 else b""

                # 1. CONNECT -> CONNACK
                if pkt_type == 1:
                    proto_len = struct.unpack("!H", payload[0:2])[0]
                    idx = 2 + proto_len + 4  # level(1) + flags(1) + keepalive(2)
                    cid_len = struct.unpack("!H", payload[idx:idx + 2])[0]
                    session.client_id = payload[idx + 2:idx + 2 + cid_len].decode("utf-8", errors="ignore")
                    await session.send(b"\x20\x02\x00\x00")
                    log(f"CONNECT: '{session.client_id}' tu {session.peer}")

                # 3. PUBLISH -> (PUBACK neu QoS 1) -> Broadcast toi Subscribers
                elif pkt_type == 3:
                    qos = (flags >> 1) & 0x03
                    retain = bool(flags & 0x01)
                    tlen = struct.unpack("!H", payload[0:2])[0]
                    topic = payload[2:2 + tlen].decode("utf-8", errors="ignore")
                    idx = 2 + tlen
                    if qos > 0:
                        pid = struct.unpack("!H", payload[idx:idx + 2])[0]
                        idx += 2
                        if qos == 1:
                            await session.send(struct.pack("!BBH", 0x40, 2, pid))
                    msg = payload[idx:]
                    if retain:
                        if msg:
                            self.retained[topic] = msg
                        else:
                            self.retained.pop(topic, None)
                    log(f"PUBLISH [{topic}] ({len(msg)}B) tu '{session.client_id}'")
                    await self.dispatch_publish(topic, msg)

                # 8. SUBSCRIBE -> SUBACK + gui lai Retained messages neu khop
                elif pkt_type == 8:
                    pid = struct.unpack("!H", payload[0:2])[0]
                    idx = 2
                    granted = bytearray()
                    new_filters = []
                    while idx < len(payload):
                        tlen = struct.unpack("!H", payload[idx:idx + 2])[0]
                        idx += 2
                        tfilter = payload[idx:idx + tlen].decode("utf-8", errors="ignore")
                        idx += tlen
                        _req_qos = payload[idx]
                        idx += 1
                        session.subscriptions.add(tfilter)
                        new_filters.append(tfilter)
                        granted.append(0)  # Cap QoS 0 chuan MQTT 3.1.1
                    body = struct.pack("!H", pid) + bytes(granted)
                    await session.send(b"\x90" + encode_remaining_length(len(body)) + body)
                    log(f"SUBSCRIBE '{session.client_id}' -> {new_filters}")
                    for r_topic, r_msg in list(self.retained.items()):
                        if any(topic_matches(f, r_topic) for f in new_filters):
                            await session.send(build_publish_packet(r_topic, r_msg))

                # 10. UNSUBSCRIBE -> UNSUBACK
                elif pkt_type == 10:
                    pid = struct.unpack("!H", payload[0:2])[0]
                    idx = 2
                    while idx < len(payload):
                        tlen = struct.unpack("!H", payload[idx:idx + 2])[0]
                        idx += 2
                        tfilter = payload[idx:idx + tlen].decode("utf-8", errors="ignore")
                        idx += tlen
                        session.subscriptions.discard(tfilter)
                    await session.send(struct.pack("!BBH", 0xB0, 2, pid))

                # 12. PINGREQ -> PINGRESP
                elif pkt_type == 12:
                    await session.send(b"\xD0\x00")

                # 14. DISCONNECT
                elif pkt_type == 14:
                    log(f"DISCONNECT: '{session.client_id}'")
                    break

        except (asyncio.IncompleteReadError, ConnectionResetError):
            log(f"MAT KET NOI: '{session.client_id}'")
        except Exception as exc:
            log(f"LOI '{session.client_id}': {exc}")
        finally:
            self.clients.discard(session)
            writer.close()
            try:
                await writer.wait_closed()
            except Exception:
                pass

    async def start(self):
        server = await asyncio.start_server(self.handle_client, HOST, PORT)
        log(f"Mini MQTT v3.1.1 Broker dang chay tai {HOST}:{PORT} (khong can Mosquitto)")
        async with server:
            await server.serve_forever()


if __name__ == "__main__":
    try:
        asyncio.run(MiniMQTTBroker().start())
    except KeyboardInterrupt:
        log("Da dung Broker.")