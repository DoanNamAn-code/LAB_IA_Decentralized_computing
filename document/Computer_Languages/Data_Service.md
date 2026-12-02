# Python -- Dịch vụ dữ liệu

## 1. Tổng quan

Dịch vụ dữ liệu nhận yêu cầu, xử lý dữ liệu, lưu trữ và trả kết quả cho
client.

``` text
Client → FastAPI → Xử lý dữ liệu → SQLite/PostgreSQL
          │
       Pydantic
     kiểm tra dữ liệu
```

## 2. `socket` -- Giao tiếp mạng

Socket là điểm cuối để các chương trình gửi và nhận dữ liệu qua mạng.
Với TCP, server lắng nghe tại một IP/port; client kết nối đến server.

Các bước cơ bản của TCP server: `socket()` tạo socket, `bind()` gắn địa
chỉ, `listen()` chờ kết nối, `accept()` nhận kết nối, rồi gửi/nhận dữ
liệu.

``` python
import socket

with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
    s.bind(("127.0.0.1", 9000))
    s.listen()
    conn, addr = s.accept()
    with conn:
        data = conn.recv(1024)
        conn.sendall(b"Received: " + data)
```

TCP truyền một luồng byte, không giữ ranh giới thông điệp. Ứng dụng cần
quy ước cách chia thông điệp, chẳng hạn kết thúc bằng `\n` hoặc gửi kèm
độ dài.

## 3. `asyncio` -- Bất đồng bộ

`asyncio` giúp một luồng xử lý nhiều tác vụ I/O bằng cách chuyển sang
tác vụ khác khi tác vụ hiện tại đang chờ.

-   `async def`: khai báo coroutine.
-   `await`: chờ thao tác bất đồng bộ và nhường quyền điều khiển.
-   `asyncio.run()`: chạy coroutine chính.

``` python
import asyncio

async def work():
    await asyncio.sleep(1)
    return "Done"

async def main():
    result = await work()
    print(result)

asyncio.run(main())
```

Bất đồng bộ hữu ích khi chờ mạng hoặc I/O; không tự làm phép tính CPU
nặng chạy nhanh hơn.

## 4. FastAPI: Routing và Pydantic

**FastAPI** là framework xây dựng API HTTP. **Routing** ánh xạ đường dẫn
và phương thức HTTP đến hàm xử lý.

``` python
from fastapi import FastAPI

app = FastAPI()

@app.get("/items/{item_id}")
def get_item(item_id: int):
    return {"item_id": item_id}
```

`GET /items/5` gọi hàm với `item_id = 5`. Các phương thức thường gặp:
`GET` đọc, `POST` tạo/gửi dữ liệu, `PUT` thay thế, `PATCH` cập nhật một
phần, `DELETE` xóa.

**Pydantic** mô tả và kiểm tra cấu trúc dữ liệu đầu vào:

``` python
from pydantic import BaseModel

class Message(BaseModel):
    topic: str
    payload: str
```

Khi dùng `Message` làm kiểu dữ liệu đầu vào của endpoint, FastAPI kiểm
tra request body theo model. Pydantic không tự lưu dữ liệu vào database.

## 5. Lưu dữ liệu: SQLite và PostgreSQL

Cơ sở dữ liệu quan hệ lưu dữ liệu trong bảng. SQL thường dùng để tạo,
thêm, đọc, sửa và xóa bản ghi.

``` sql
CREATE TABLE messages (
    id INTEGER PRIMARY KEY,
    topic TEXT NOT NULL,
    payload TEXT NOT NULL
);

INSERT INTO messages (topic, payload)
VALUES ('chat/message', 'Hello');

SELECT * FROM messages;
```

**SQLite** lưu database trong một file, dễ dùng cho học tập và ứng dụng
nhỏ. Python có sẵn module `sqlite3`:

``` python
import sqlite3

with sqlite3.connect("messages.db") as db:
    db.execute(
        "INSERT INTO messages (topic, payload) VALUES (?, ?)",
        ("chat/message", "Hello"),
    )
```

Dấu `?` là placeholder để truyền dữ liệu an toàn hơn so với ghép chuỗi
SQL trực tiếp.

**PostgreSQL** là database server riêng, ứng dụng kết nối qua mạng hoặc
socket bằng driver như `psycopg`. Phù hợp với dịch vụ cần lưu trữ tập
trung, nhiều client và quản lý quyền.

  SQLite                             PostgreSQL
  ---------------------------------- -----------------------------------
  Database là file                   Database chạy trên server
  Cài đặt đơn giản                   Cần server và driver
  Hợp với ứng dụng nhỏ, thử nghiệm   Hợp với hệ thống nhiều người dùng

## 6. Cách phối hợp

1.  Client gửi HTTP request đến FastAPI.
2.  Routing chọn endpoint; Pydantic kiểm tra dữ liệu đầu vào.
3.  Hàm xử lý thực hiện nghiệp vụ và đọc/ghi database.
4.  FastAPI trả kết quả về cho client.

`socket` giúp hiểu nền tảng giao tiếp mạng; `asyncio` hỗ trợ I/O bất
đồng bộ. FastAPI và database là các thành phần thường dùng để xây dựng
dịch vụ dữ liệu thực tế.
