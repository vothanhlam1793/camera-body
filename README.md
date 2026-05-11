# Dự án Camera Body Fake

## Mục tiêu

Xây dựng một hệ thống giả lập camera body bằng điện thoại và website, để tạo ra luồng RTSP phục vụ cho hệ thống AI hoặc các phần mềm xử lý video khác.

Luồng mong muốn của dự án:

1. Điện thoại truy cập vào trang web `/camera`
2. Trình duyệt xin quyền mở camera
3. Điện thoại bắt đầu gửi dữ liệu video về server
4. Server nhận dữ liệu video và đẩy tiếp sang `MediaMTX`
5. `MediaMTX` cấp ra một địa chỉ RTSP theo `device_id`
6. Máy tính hoặc hệ thống AI mở RTSP đó như đang mở camera thật

Ví dụ:

- Điện thoại `bodycam-01`
- RTSP đầu ra mong muốn: `rtsp://localhost:8554/bodycam-01`

## Những gì đã làm được

### 1. Dựng khung project

Đã tạo project Node.js trong thư mục:

- `D:\Dev\CameraBody`

Thành phần chính:

- `server.js`: server backend
- `public/camera.html`: trang điện thoại mở camera
- `public/streams.html`: trang xem danh sách stream
- `public/camera.js`: logic camera phía trình duyệt
- `public/streams.js`: logic hiển thị stream phía quản trị
- `public/styles.css`: giao diện

### 2. Xây dựng giao diện web cơ bản

Đã có 2 trang chính:

- `/camera`: dùng trên điện thoại để nhập `device_id`, bật camera, bắt đầu stream
- `/streams`: dùng trên máy tính để theo dõi các thiết bị đang hoạt động và RTSP URL tương ứng

### 3. Xây dựng backend quản lý thiết bị

Backend hiện có các API chính:

- `POST /api/devices/register`
- `POST /api/streams/start`
- `POST /api/streams/stop`
- `POST /api/devices/heartbeat`
- `GET /api/streams`
- `GET /api/streams/:deviceId/debug`
- `GET /health`

Chức năng backend hiện có:

- quản lý `device_id`
- quản lý trạng thái thiết bị
- heartbeat
- thống kê thiết bị active
- sinh RTSP URL theo `device_id`

### 4. Tích hợp MediaMTX

Đã đưa bản portable của `MediaMTX` vào project:

- `D:\Dev\CameraBody\mediamtx\mediamtx.exe`

Đã xác nhận `MediaMTX` có thể chạy local và mở các listener mặc định, trong đó có:

- RTSP: `:8554`
- HLS: `:8888`
- WebRTC: `:8889`

### 5. Tích hợp bộ công cụ media local

Đã copy các công cụ cần dùng vào project:

- `ffmpeg_bin`
- `vlc`

Đường dẫn chính:

- `D:\Dev\CameraBody\ffmpeg_bin\ffmpeg-master-latest-win64-gpl-shared\bin\ffmpeg.exe`
- `D:\Dev\CameraBody\ffmpeg_bin\ffmpeg-master-latest-win64-gpl-shared\bin\ffprobe.exe`
- `D:\Dev\CameraBody\vlc\vlc.exe`

### 6. Đã thay đổi hướng kiến trúc cho đúng hơn

Ban đầu hệ thống chỉ mới ở mức:

- mở camera trên điện thoại
- đổi trạng thái stream trên backend
- sinh RTSP URL dạng placeholder

Sau đó đã chuyển dần sang flow hợp lý hơn:

- browser dùng `MediaRecorder`
- browser gửi dữ liệu qua `WebSocket`
- Node nhận dữ liệu và pipe sang `ffmpeg`
- `ffmpeg` publish vào `MediaMTX`
- `MediaMTX` cấp RTSP theo `device_id`

### 7. Tạo script chạy nhanh

Đã tạo các file `.bat` để khởi động nhanh từng phần:

- `run-platform.bat`
- `run-node-server.bat`
- `run-mediamtx.bat`
- `run-all-black-stream.bat`
- `run-black-stream.bat`
- `open-black-vlc.bat`
- `probe-black-stream.bat`
- `show-logs.bat`

Mục đích:

- chạy website
- chạy `MediaMTX`
- test RTSP local
- ghi log để dễ debug

## Tình trạng hiện tại

### Đã ổn

- Khung project đã có
- Website đã có giao diện và API cơ bản
- `MediaMTX` đã được đưa vào project và chạy local được
- `ffmpeg` và `VLC` đã sẵn sàng trong project
- Backend đã được đổi sang hướng ingest thật qua `WebSocket`

### Chưa hoàn tất

Luồng end-to-end sau đây chưa được xác nhận chạy hoàn chỉnh trên thiết bị thật:

1. Điện thoại mở `/camera`
2. Bấm `Start Camera`
3. Bấm `Start Streaming`
4. Browser gửi chunk video về server
5. Server nhận chunk và đẩy sang `ffmpeg`
6. `ffmpeg` publish thành công vào `MediaMTX`
7. `VLC` mở được `rtsp://localhost:8554/{device_id}`

Nói ngắn gọn:

- phần khung đã có
- phần media bridge đã được nối về mặt code
- nhưng chưa xác thực trọn vẹn trên điện thoại thật và luồng RTSP thật

## Các vấn đề đã gặp trong quá trình làm

### 1. RTSP ban đầu chỉ là link giả

Ban đầu backend chỉ tạo URL kiểu:

- `rtsp://localhost:8554/bodycam-01`

nhưng chưa có stream thật phía sau.

### 2. Hướng dùng `ffmpeg -rtsp_flags listen` không phù hợp

Đã thử biến `ffmpeg` thành RTSP server trực tiếp cho từng stream, nhưng cách này không ổn định và không đúng vai trò khi đã có `MediaMTX`.

Kết luận:

- `MediaMTX` phải là RTSP server chính
- `ffmpeg` chỉ nên làm nhiệm vụ bridge hoặc transcode

### 3. Batch file ban đầu chưa ổn định

Một số script `.bat` ban đầu bị lỗi do:

- cách mở process nền
- redirect log
- quoting giữa `cmd`, `powershell`, `start`

Đã chỉnh lại nhiều lần, nhưng vẫn cần test thêm để đảm bảo `run-platform.bat` chạy ổn định tuyệt đối.

### 4. Môi trường shell hiện tại dễ treo khi chạy process dài

Trong môi trường làm việc hiện tại, khi gộp nhiều lệnh chạy nền vào một lần gọi shell thì có thể bị treo hoặc bị kill process con.

Vì vậy đã tách logic chạy thành nhiều file `.bat` riêng để giảm rủi ro này.

## Kiến trúc hiện tại của hệ thống

Luồng đang hướng tới:

1. Điện thoại mở `/camera`
2. Browser lấy camera bằng `getUserMedia`
3. Browser dùng `MediaRecorder`
4. Browser gửi chunk video qua `WebSocket` đến Node
5. Node spawn `ffmpeg`
6. Node pipe chunk vào `stdin` của `ffmpeg`
7. `ffmpeg` publish sang `MediaMTX`
8. `MediaMTX` cấp RTSP output
9. `/streams` hiển thị trạng thái thiết bị và RTSP URL

## Cách chạy hiện tại

### Chạy nền tảng chính

Chạy file:

```bat
run-platform.bat
```

Mục đích:

- chạy Node server
- chạy `MediaMTX`

Sau đó mở:

- `http://localhost:3000/`
- `http://localhost:3000/camera`
- `http://localhost:3000/streams`

### Test RTSP giả lập riêng

Nếu chỉ muốn test RTSP local bằng nguồn giả lập:

```bat
run-all-black-stream.bat
```

Hoặc chạy lần lượt:

```bat
run-mediamtx.bat
run-black-stream.bat
open-black-vlc.bat
```

Luồng test này chỉ dùng để kiểm tra pipeline RTSP cơ bản, không phải luồng thật từ điện thoại.

## Log và debug

Thư mục log:

- `D:\Dev\CameraBody\logs`

Các log thường dùng:

- `node-server.out.log`
- `node-server.err.log`
- `mediamtx.out.log`
- `mediamtx.err.log`
- `ffmpeg-black.out.log`
- `ffmpeg-black.err.log`

Có thể mở nhanh thư mục log bằng:

```bat
show-logs.bat
```

Debug API cho từng thiết bị:

- `http://localhost:3000/api/streams/{device_id}/debug`

Ví dụ:

- `http://localhost:3000/api/streams/bodycam-01/debug`

## Công việc còn lại

### Ưu tiên cao

1. Làm sạch hoàn toàn `run-platform.bat` để chạy ổn định
2. Test bằng điện thoại thật, ưu tiên Android Chrome trước
3. Xác nhận `MediaRecorder` codec có tương thích với `ffmpeg` hay không
4. Xác nhận `ffmpeg` publish thành công vào `MediaMTX`
5. Xác nhận `VLC` mở được RTSP theo `device_id`

### Sau khi end-to-end chạy được

1. Cải thiện reconnect nếu điện thoại mất mạng
2. Hỗ trợ nhiều thiết bị đồng thời ổn định hơn
3. Bổ sung đăng nhập hoặc xác thực thiết bị
4. Cân nhắc chuyển ingest sang WebRTC nếu cần giảm độ trễ

## Ghi chú quan trọng

Hiện tại dự án đang ở trạng thái:

- có nền tảng tương đối đầy đủ
- đã đi đúng hướng hơn so với bản đầu
- chưa hoàn tất kiểm chứng thực tế từ điện thoại đến RTSP

Muốn dùng được thực tế thì bước bắt buộc tiếp theo là:

- test một thiết bị thật
- đọc log
- fix codec/container
- xác nhận VLC hoặc AI mở được RTSP thật

## File quan trọng trong project

- `server.js`
- `package.json`
- `public/camera.html`
- `public/camera.js`
- `public/streams.html`
- `public/streams.js`
- `public/styles.css`
- `run-platform.bat`
- `run-node-server.bat`
- `run-mediamtx.bat`
- `README-RUNNER.md`
