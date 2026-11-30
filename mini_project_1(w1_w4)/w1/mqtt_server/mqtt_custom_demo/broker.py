import socket
import threading

HOST = "0.0.0.0"
PORT = 1883

lock = threading.Lock()
# Lưu danh sách (client_socket, topic_filter)
subscriptions = []


def recv_exact(sock: socket.socket, n: int) -> bytes:
    """Đọc chính xác n byte từ TCP stream."""
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("Client ngat ket noi")
        buf.extend(chunk)
    return bytes(buf)


def read_remaining_length(sock: socket.socket) -> int:
    """Giải mã độ dài gói tin MQTT (Variable Byte Integer)."""
    multiplier = 1
    value = 0
    while True:
        encoded = recv_exact(sock, 1)[0]
        value += (encoded & 127) * multiplier
        if (encoded & 128) == 0:
            break
        multiplier *= 128
    return value


def encode_remaining_length(length: int) -> bytes:
    """Mã hóa độ dài gói tin MQTT."""
    out = bytearray()
    while True:
        digit = length % 128
        length //= 128
        if length > 0:
            digit |= 0x80
        out.append(digit)
        if length == 0:
            break
    return bytes(out)


def topic_matches(sub_filter: str, topic: str) -> bool:
    """Khớp topic chính xác hoặc wildcard '#' ở cuối."""
    if sub_filter == "#" or sub_filter == topic:
        return True
    if sub_filter.endswith("/#"):
        prefix = sub_filter[:-2]
        return topic == prefix or topic.startswith(prefix + "/")
    return False


def build_publish_packet(topic: str, message: bytes) -> bytes:
    """Đóng gói bản tin PUBLISH (QoS 0) để đẩy tới Subscriber."""
    topic_bytes = topic.encode("utf-8")
    body = len(topic_bytes).to_bytes(2, "big") + topic_bytes + message
    return b"\x30" + encode_remaining_length(len(body)) + body


def remove_client(sock: socket.socket):
    with lock:
        subscriptions[:] = [(s, t) for (s, t) in subscriptions if s != sock]
    try:
        sock.close()
    except OSError:
        pass


def handle_client(sock: socket.socket, addr):
    print(f"[BROKER] Ket noi moi tu {addr[0]}:{addr[1]}")
    try:
        while True:
            header = recv_exact(sock, 1)[0]
            packet_type = header >> 4
            flags = header & 0x0F
            rem_len = read_remaining_length(sock)
            payload = recv_exact(sock, rem_len) if rem_len > 0 else b""

            # 1. CONNECT -> Trả về CONNACK
            if packet_type == 1:
                sock.sendall(b"\x20\x02\x00\x00")
                print(f"[BROKER] Da chap nhan Client {addr[0]}:{addr[1]}")

            # 3. PUBLISH -> Nhận tin từ Publisher và chuyển tiếp tới Subscriber
            elif packet_type == 3:
                qos = (flags >> 1) & 0x03
                topic_len = int.from_bytes(payload[0:2], "big")
                topic = payload[2 : 2 + topic_len].decode("utf-8")
                idx = 2 + topic_len

                if qos > 0:
                    packet_id = payload[idx : idx + 2]
                    idx += 2
                    if qos == 1:
                        sock.sendall(b"\x40\x02" + packet_id)  # PUBACK

                msg_bytes = payload[idx:]
                print(f"[BROKER] Chuyen tiep [{topic}]: {msg_bytes.decode('utf-8', errors='replace')}")

                out_pkt = build_publish_packet(topic, msg_bytes)
                with lock:
                    targets = [s for (s, f) in subscriptions if topic_matches(f, topic)]

                for target_sock in targets:
                    try:
                        target_sock.sendall(out_pkt)
                    except OSError:
                        remove_client(target_sock)

            # 8. SUBSCRIBE -> Lưu topic đăng ký và trả về SUBACK
            elif packet_type == 8:
                packet_id = payload[0:2]
                idx = 2
                granted_qos = []
                while idx < len(payload):
                    t_len = int.from_bytes(payload[idx : idx + 2], "big")
                    t_filter = payload[idx + 2 : idx + 2 + t_len].decode("utf-8")
                    idx += 2 + t_len + 1  # Bỏ qua 1 byte requested QoS
                    with lock:
                        subscriptions.append((sock, t_filter))
                    granted_qos.append(0)
                    print(f"[BROKER] {addr[0]}:{addr[1]} dang ky topic: '{t_filter}'")

                suback_body = packet_id + bytes(granted_qos)
                sock.sendall(b"\x90" + encode_remaining_length(len(suback_body)) + suback_body)

            # 12. PINGREQ -> Trả về PINGRESP giữ kết nối
            elif packet_type == 12:
                sock.sendall(b"\xD0\x00")

            # 14. DISCONNECT -> Ngắt kết nối sạch
            elif packet_type == 14:
                break

    except (ConnectionError, OSError):
        pass
    finally:
        print(f"[BROKER] Ngat ket noi {addr[0]}:{addr[1]}")
        remove_client(sock)


def main():
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind((HOST, PORT))
    server.listen(10)
    print(f"[BROKER] Dang chay MQTT Broker tu code tai {HOST}:{PORT}...")

    try:
        while True:
            client_sock, addr = server.accept()
            threading.Thread(target=handle_client, args=(client_sock, addr), daemon=True).start()
    except KeyboardInterrupt:
        print("\n[BROKER] Da dung Broker.")
    finally:
        server.close()


if __name__ == "__main__":
    main()