# HTTP/HTTPS

Hiểu đơn giản:

-   HTTP là "ngôn ngữ chung" nhằm phục vụ trình duyệt và máy chủ nói chuyện với nhau.
-   HTTPS là HTTP được bỏ vào phong bì khóa kín.

## 1\. HTTP là gì?

HTTP (HyperText Transfer Protocol) là bộ quy tắc để client xin dữ liệu và server trả dữ liệu.

"Protocol" (giao thức) nghĩa đơn giản là _luật giao tiếp mà hai bên đã thống nhất_, giống như luật viết địa chỉ trên phong bì thư: ai cũng viết đúng mẫu thì bưu điện mới chuyển được.

Ba tính chất cần nhớ:

-   Client luôn hỏi trước. Server không tự gửi gì nếu không được hỏi.
-   Dạng văn bản, người dùng đọc được.
-   Stateless (không nhớ). Mỗi lần gọi món là độc lập; người phục vụ không nhớ bạn là ai từ lần trước. Muốn được "nhớ" thì phải tự mang theo thông tin mỗi lần (cookie, token, …).

Về phiên bản: HTTP/1.1 (1997) là bản nền tảng, HTTP/2 (2015) và HTTP/3 (2022) chạy nhanh hơn nhưng

## 2\. Mô hình request/response

Mỗi lần nói chuyện qua HTTP gồm đúng một cặp: client gửi 1 request, server trả 1 response.

Cả request và response đều có chung bộ khung 3 phần, giống một lá thư:

| Phần | Trong lá thư | Trong HTTP |
| --- | --- | --- |
| Dòng đầu | Tiêu đề thư | Được chia ra làm 02 phần: Request: method + đường dẫn + phiên bản.Response: phiên bản + mã trạng thái |
| Header | Thông tin ghi ngoài phong bì | Các dòng Tên: Giá trị mô tả thêm |
| Body (thân) | Nội dung bên trong thư | Dữ liệu thật: HTML, JSON, ảnh... (có thể trống) |

Giữa header và body luôn có **một dòng trống** để đánh dấu " bắt đầu nội dung".

**Ví dụ request** (xin thông tin người dùng số 42):

GET /users/42 HTTP/1.1  
Host: api.example.com  
Accept: application/json  
User-Agent: Mozilla/5.0

Dịch từng dòng: _"Tôi muốn LẤY (GET) thứ ở địa chỉ /users/42, dùng HTTP/1.1, gửi tới máy api.example.com, làm ơn trả về dạng JSON."_ GET không có body nên request kết thúc ở đây.

**Ví dụ response** server trả về:

HTTP/1.1 200 OK  
Content-Type: application/json  
Content-Length: 52  
  
{"id": 42, "name": "Lan", "email": "lan@example.com"}

Đọc: _"Thành công (200 OK), nội dung là JSON dài 52 byte, đây là dữ liệu."_

Mẹo thực hành: mở trình duyệt, nhấn **F12 → tab Network**, tải lại trang. Mỗi dòng hiện ra là một cặp request/response; bấm vào sẽ thấy đủ method, status, header như trên. Hoặc gõ trong terminal: curl -v https://example.com để xem toàn bộ cuộc hội thoại.

## 3\. URL

**URL cho biết đi bằng đường nào, tới nhà ai, vào phòng nào, lấy món gì.**

https://shop.example.com:443/products/123?color=red&size=M#reviews  
\\\_\_\_/ \\\_\_\_\_\_\_\_\_\_\_\_\_\_\_/ \\\_/\\\_\_\_\_\_\_\_\_\_\_\_/\\\_\_\_\_\_\_\_\_\_\_\_\_\_\_\_/\\\_\_\_\_\_\_/  
scheme host port path query fragment

| Thành phần | Ví dụ | Ý nghĩa đời thường |
| --- | --- | --- |
| Scheme | https | Phương tiện đi: thư thường (http) hay thư bảo đảm có khóa (https). |
| Host | shop.example.com | Tên tòa nhà. DNS sẽ đổi tên này thành địa chỉ IP, giống tra danh bạ. |
| Port | 443 | Mặc định http là 80, https là 443 nên thường được bỏ qua. |
| Path | /products/123 | Phòng nào, món nào: sản phẩm số 123 |
| Query | ?color=red&size=M | Ghi chú thêm dạng khóa=giá trị, nối bằng &. Hay dùng để lọc, tìm kiếm, phân trang |
| Fragment | #reviews | Cuộn tới mục "đánh giá" trong trang. Chỉ trình duyệt dùng, không gửi lên server |

Lưu ý: URL chỉ chứa được một số ký tự an toàn. Dấu cách, tiếng Việt có dấu... sẽ được mã hóa thành dạng %XX, ví dụ Hà Nội thành H%C3%A0%20N%E1%BB%99i. Đó là lý do bạn hay thấy những chuỗi %20 lạ trên thanh địa chỉ.

## 4\. Phương thức (Method)

| Method | Ý nghĩa | Ví dụ nhà hàng | Ví dụ API | Có body? |
| --- | --- | --- | --- | --- |
| GET | Lấy dữ liệu | Xem thực đơn | GET /orders/7 → xem đơn số 7 | Không |
| POST | Tạo mới / gửi dữ liệu để xử lý | Gọi một món mới | POST /orders → tạo đơn mới | Có |
| PUT | Thay thế toàn bộ | Hủy đĩa cũ, làm lại đĩa mới y hệt mô tả | PUT /orders/7 → gửi cả đơn mới để thay đơn 7 | Có |
| PATCH | Sửa một phần | "Cho thêm ít hành" | PATCH /orders/7 → chỉ đổi số lượng | Có |
| DELETE | Xóa | Hủy món | DELETE /orders/7 → Hủy đơn số 7 | Thường không |
| HEAD | Như GET nhưng chỉ lấy header, không lấy body | Hỏi "món này còn không?" mà không lấy món | Kiểm tra file có tồn tại, dung lượng bao nhiêu | Không |
| OPTIONS | Hỏi server cho phép làm gì ở địa chỉ này | Hỏi "quán nhận những kiểu gọi món nào?" | Trình duyệt dùng để kiểm tra CORS | Không |

### Tính chất: Safe và Idempotent

-   **Safe (an toàn)**: chỉ đọc, không làm thay đổi gì trên server.
-   **Idempotent (lặp lại không sao)**: gửi 1 lần hay 10 lần thì kết quả cuối cùng trên server **như nhau**.

| Method | Safe | Idempotent | Vì sao |
| --- | --- | --- | --- |
| GET, HEAD, OPTIONS | Có | Có | Chỉ đọc |
| PUT | Không | Có | Thay bằng cùng nội dung 10 lần thì vẫn là nội dung đó |
| DELETE | Không | Có | Xóa đơn 7 rồi, xóa thêm lần nữa thì đơn 7 vẫn là "đã bị xóa" |
| POST | Không | Không | Gửi 3 lần có thể tạo 3 đơn hàng |
| PATCH | Không | Không bắt buộc | Tùy cách viết: "đặt số lượng = 2" thì lặp được, "tăng số lượng thêm 1" thì không |

Vì sao hai tính chất này lại quan trọng? → Khi mạng chập chờn, client (hoặc trình duyệt) có thể **tự gửi lại** request.

Ví dụ: Gửi lại GET, PUT, DELETE thì yên tâm; gửi lại POST có thể khiến bạn bị dính chưởng thanh toán hai lần. Đó là lý do trình duyệt hỏi _"Bạn có muốn gửi lại biểu mẫu?"_ khi bạn tải lại trang sau khi bấm thanh toán.

## 5\. Mã trạng thái (status code): kết quả ra sao?

Status code là con số 3 chữ số ở dòng đầu response; chỉ cần nhìn chữ số đầu là biết ngay chuyện gì xảy ra:

| Nhóm | Ý nghĩa | Câu nói ở nhà hàng |
| --- | --- | --- |
| 1xx | Thông tin, đang xử lý | "Dạ em nghe rồi, anh nói tiếp đi" |
| 2xx | Thành công | "Món của anh đây" |
| 3xx | Chuyển hướng | "Món này giờ bán ở quầy bên kia" |
| 4xx | Lỗi do client | "Anh gọi món không có trong thực đơn" |
| 5xx | Lỗi do server | "Bếp đang cháy, xin lỗi anh" |

Mẹo nhớ: 4xx là lỗi của bạn, 5xx là lỗi của họ. Gặp 4xx thì sửa request; gặp 5xx thì thường chờ rồi thử lại, hoặc báo bên server.

### Các mã hay gặp:

| Mã | Tên | Khi nào gặp |
| --- | --- | --- |
| 200 | OK | Thành công, có dữ liệu trả về (GET thành công) |
| 201 | Created | Đã tạo mới thành công (sau POST), thường kèm header Location chỉ tới thứ vừa tạo |
| 204 | No Content | Thành công nhưng không có gì để trả (hay gặp sau DELETE) |
| 301 | Moved Permanently | Địa chỉ đã chuyển hẳn sang chỗ mới, hãy cập nhật |
| 302 | Found | Tạm thời chuyển sang chỗ khác (ví dụ đăng nhập xong chuyển về trang chủ) |
| 304 | Not Modified | "Bản bạn đang có vẫn mới, dùng tiếp đi", không gửi lại dữ liệu (liên quan cache) |
| 400 | Bad Request | Request viết sai: JSON hỏng, thiếu trường bắt buộc |
| 401 | Unauthorized | Chưa đăng nhập hoặc token sai: "Anh là ai?" |
| 403 | Forbidden | Biết bạn là ai nhưng bạn không có quyền: "Anh không được vào bếp" |
| 404 | Not Found | Không có thứ bạn tìm |
| 405 | Method Not Allowed | Địa chỉ đúng nhưng method không được phép (ví dụ DELETE vào chỗ chỉ cho GET) |
| 409 | Conflict | Xung đột dữ liệu, ví dụ đăng ký email đã tồn tại |
| 422 | Unprocessable Content | Cú pháp đúng nhưng dữ liệu không hợp lệ (ví dụ tuổi = -5) |
| 429 | Too Many Requests | Gọi quá nhiều, quá nhanh: "Anh gọi chậm thôi" |
| 500 | Internal Server Error | Server bị lỗi code bên trong |
| 502 | Bad Gateway | Máy trung gian nhận được trả lời hỏng từ server phía sau |
| 503 | Service Unavailable | Server quá tải hoặc đang bảo trì |
| 504 | Gateway Timeout | Máy trung gian chờ server phía sau quá lâu |

## 6\. Header: các ghi chú kèm theo

Header là các dòng Tên: Giá trị đi kèm request/response, mô tả _về_ nội dung chứ không phải nội dung.

### Header trong request (client nói với server)

| Header | Ví dụ | Ý nghĩa |
| --- | --- | --- |
| Host | Host: api.example.com | Gửi tới trang nào (một máy có thể chứa nhiều trang). Bắt buộc trong HTTP/1.1 |
| User-Agent | User-Agent: Mozilla/5.0 ... | "Tôi là trình duyệt/app gì" |
| Accept | Accept: application/json | "Tôi muốn nhận về định dạng này" |
| Authorization | Authorization: Bearer eyJhbGci... | Giấy tờ tùy thân: chứng minh bạn là ai |
| Cookie | Cookie: session\_id=abc123 | Trả lại thông tin client mà server đã đưa lần trước, giúp lần này client vào được session của bản thân. |
| Content-Type | Content-Type: application/json | Body tôi gửi là loại gì. |

### Header trong response (server nói với client)

| Header | Ví dụ | Ý nghĩa |
| --- | --- | --- |
| Content-Type | Content-Type: text/html; charset=utf-8 | Body trả về là loại gì, để client biết cách đọc |
| Content-Length | Content-Length: 52 | Body dài bao nhiêu byte |
| Set-Cookie | Set-Cookie: session\_id=abc123; HttpOnly; Secure | "Cầm lấy vé này, lần sau mang theo" |
| Cache-Control | Cache-Control: max-age=3600 | Được lưu bản sao bao lâu |
| Location | Location: /orders/8 | Thứ vừa tạo nằm ở đâu (201), hoặc chuyển hướng đi đâu (3xx) |
| ETag | ETag: "v5" | "Số phiên bản" của dữ liệu, dùng để kiểm tra đã đổi chưa |

## 7\. HTTPS

**HTTPS = HTTP chạy bên trong một đường ống được mã hóa bằng TLS.** Nội dung request/response giữ nguyên, chỉ khác là bên ngoài không ai đọc trộm hay sửa được.

TLS (Transport Layer Security, trước đây gọi là SSL) mang lại 3 điều:

| Bảo vệ | Nghĩa là |
| --- | --- |
| Mã hóa (bí mật) | Người ngoài chỉ thấy chuỗi ký tự vô nghĩa |
| Toàn vẹn | Bị sửa giữa đường là bị phát hiện ngay |
| Xác thực | Đúng là nói chuyện với trang web thật, không phải trang giả |

### Chứng chỉ (certificate): "căn cước" của trang web

Mỗi trang HTTPS có một chứng chỉ , do một **CA** (Certificate Authority, tổ chức cấp chứng chỉ) ký xác nhận. Trình duyệt có sẵn danh sách CA đáng tin. Chứng chỉ hết hạn, sai tên miền hay do CA lạ ký thì trình duyệt hiện cảnh báo đỏ _"Kết nối của bạn không riêng tư"_.

### TLS handshake: bắt tay trước khi nói chuyện

Trước request HTTP đầu tiên, hai bên "bắt tay" để thống nhất chìa khóa. Phiên bản đơn giản hóa:

1.  **Client chào:** "Tôi hỗ trợ các kiểu mã hóa này, kèm nửa nguyên liệu để tạo khóa."
2.  **Server đáp:** "Chọn kiểu này, đây là nửa nguyên liệu của tôi, và đây là chứng chỉ của tôi."
3.  **Client kiểm tra chứng chỉ:** đúng tên miền, còn hạn, CA đáng tin.
4.  **Cả hai tự tính ra cùng một khóa bí mật** từ hai nửa nguyên liệu. Khóa này chưa từng được gửi qua mạng.
5.  **Từ đây mọi request/response HTTP đều được khóa** bằng khóa chung đó.

Có hai loại mã hóa làm việc cùng nhau:

-   **Bất đối xứng** (cặp khóa công khai/riêng tư, chậm, dùng lúc bắt tay và xác thực).
-   **Đối xứng** (một khóa chung, nhanh, dùng cho toàn bộ dữ liệu sau đó).

### HTTPS mã hóa được những gì ?

-   Được mã hóa: path, query, header (kể cả cookie, token), body. Người ngoài không biết bạn xem trang nào trong website.
-   Vẫn lộ: tên miền (ví dụ shop.example.com), địa chỉ IP, thời điểm và dung lượng truy cập.
-   Ổ khóa không có nghĩa là trang đáng tin. Trang lừa đảo cũng có thể có HTTPS; HTTPS chỉ đảm bảo bạn đang nói chuyện _riêng tư_ với đúng cái tên miền trên thanh địa chỉ, không đảm bảo chủ của tên miền đó tử tế.

Ngày nay gần như mọi trang đều dùng HTTPS (port 443). Khi bạn gõ http://, server thường trả 301 để chuyển sang https://.

## 8\. REST cơ bản: ghép tất cả lại

REST là một phong cách thiết kế API: dùng URL để gọi tên _thứ_, dùng method để nói _làm gì_, dùng status code để báo _kết quả_. Nó không phải thư viện hay phần mềm, mà là một bộ quy ước.

### Resource và endpoint

-   Resource (tài nguyên): một "thứ" trong hệ thống: người dùng, đơn hàng, bài viết. Giống một món trong thực đơn.
-   Endpoint: URL trỏ tới resource đó, ví dụ /users (cả danh sách) hoặc /users/42 (một người cụ thể).

Quy ước đặt tên:

-   Dùng danh từ số nhiều, không dùng động từ: /users, không phải /getUsers hay /deleteUser. Động từ đã có method lo.
-   Quan hệ cha con thể hiện bằng đường dẫn: /users/42/orders là các đơn hàng của người dùng 42.
-   Lọc, sắp xếp, phân trang dùng query: /orders?status=paid&sort=-created\_at&page=2.
-   Chữ thường, nối bằng gạch ngang: /order-items.

### Một bộ API mẫu: quản lý sách

Các thao tác cơ bản (thường gọi là CRUD: Create, Read, Update, Delete) trên resource books:

| Việc cần làm | Method + endpoint | Thành công trả về | Lỗi hay gặp |
| --- | --- | --- | --- |
| Xem danh sách sách | GET /books | 200 + mảng sách |  |
| Xem một cuốn | GET /books/5 | 200 + cuốn sách | 404 nếu không có |
| Thêm sách mới | POST /books | 201 + sách vừa tạo + Location | 400/422 dữ liệu sai |
| Thay toàn bộ thông tin | PUT /books/5 | 200 + sách mới, hoặc 204 | 404, 400 |
| Sửa một vài trường | PATCH /books/5 | 200 + sách đã sửa | 404, 422 |
| Xóa sách | DELETE /books/5 | 204 | 404, 403 nếu không có quyền |

Một lượt tạo sách đầy đủ:

POST /books HTTP/1.1  
Host: api.library.example  
Content-Type: application/json  
Authorization: Bearer eyJhbGci...  
  
{"title": "Dế Mèn phiêu lưu ký", "author": "Tô Hoài"}

HTTP/1.1 201 Created  
Content-Type: application/json  
Location: /books/6  
  
{"id": 6, "title": "Dế Mèn phiêu lưu ký", "author": "Tô Hoài"}

Và khi quên gửi token:

HTTP/1.1 401 Unauthorized  
Content-Type: application/json  
  
{"error": "missing\_token", "message": "Vui lòng đăng nhập"}

## 9\. Tóm tắt

| Khái niệm | Nhớ bằng một câu |
| --- | --- |
| HTTP | Luật gọi món giữa khách (client) và bếp (server), mỗi lượt 1 request 1 response |
| URL | Địa chỉ giao hàng: scheme, host, port, path, query |
| Method | Động từ: GET xem, POST tạo, PUT thay, PATCH sửa, DELETE xóa |
| Safe / idempotent | Safe = chỉ đọc; idempotent = gửi lại nhiều lần kết quả vẫn thế |
| Status code | 2xx ổn, 3xx đi chỗ khác, 4xx lỗi của bạn, 5xx lỗi của server |
| Header | Ghi chú ngoài phong bì: loại nội dung, thẻ ra vào, vé gửi xe, hạn dùng |
| HTTPS | HTTP trong phong bì khóa kín: mã hóa, chống sửa, xác thực bằng chứng chỉ |
| REST | URL là danh từ, method là động từ, status là kết quả, mỗi request tự đủ thông tin |

**Thực hành để nhớ lâu:**

-   Mở F12 → Network trên một trang bất kỳ, tìm 1 request GET và đọc status, header.
-   Chạy curl -v https://example.com và chỉ ra dòng đầu, header, body.
-   Thử gọi một API công khai miễn phí như [JSONPlaceholder](https://jsonplaceholder.typicode.com/): GET /posts/1, rồi POST /posts với body JSON.
-   Cố tình gọi sai (URL không tồn tại, thiếu Content-Type) để tự thấy 404, 400.
