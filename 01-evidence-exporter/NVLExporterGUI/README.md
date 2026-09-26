# NVLExporterGUI

Tool tải hàng loạt evidence (video/ảnh) từ hệ thống CyberCity (Dahua DSS) về máy tính.

## Tính năng

- Đăng nhập/đăng xuất CyberCity
- Chọn ngày hoặc khoảng ngày
- Chọn thiết bị (checkbox, load từ server)
- Tải hàng loạt file evidence (mp4/jpg/audio)
- **Tự động convert `.dav` (Dahua format) sang `.mp4` sau khi tải**
- Tải song song nhiều worker
- Kiểm tra video hợp lệ bằng ffprobe (auto skip nếu đã có, tải lại nếu hỏng)
- Progress realtime theo từng file
- Lưu cấu trúc thư mục file với pattern tùy biến qua `.ini` hoặc GUI
- Giao diện GUI, build ra `.exe`

## Cấu trúc project

```
NVLExporterGUI/
├── src/
│   ├── evidence_export_gui.py          ← GUI chính
│   ├── export_all_evidence_by_date.py  ← Engine download
│   ├── cybercity_client.py             ← API client CyberCity
│   └── logo.png                        ← Icon app
├── vendor/
│   └── ffmpeg/bin/                     ← ffprobe + DLL (không commit lên git)
├── dist/                               ← Build output (gitignore)
├── evidence_export_out/                ← Data tải về (gitignore)
├── build_release.bat                   ← Build 1 click
├── requirements.txt
└── .gitignore
```

## Cài đặt môi trường dev

```powershell
py -m pip install -r requirements.txt
```

## Chạy thử (dev)

```powershell
py -X utf8 src\evidence_export_gui.py
```

## Build exe

```powershell
build_release.bat
```

Output: `dist\EvidenceExporterGUI\EvidenceExporterGUI.exe`

Copy nguyên thư mục `dist\EvidenceExporterGUI\` sang máy khác để chạy.

## Cấu trúc thư mục file tải về

- CSV theo từng lần chạy vẫn nằm ở: `<output>/<date-hoac-range>/`
- File tải về nằm dưới: `<output>/files/<folder_pattern>/<file>`
- Pattern mặc định là:

```ini
folder_pattern = {yyyy}-{mm}-{dd}/{device_code}_{device_name}
```

Ví dụ kết quả:

```text
evidence_export_out/files/2026-05-07/1000009_CAMERA A/20260507083000.mp4
```

Nếu muốn kiểu `yyyy/mm/dd`, chỉ cần đổi thành:

```ini
folder_pattern = {yyyy}/{mm}/{dd}/{device_code}_{device_name}
```

Các biến hỗ trợ trong `folder_pattern`:

- `{date}`: `yyyy-mm-dd`
- `{yyyy}`: năm
- `{mm}`: tháng 2 chữ số
- `{dd}`: ngày 2 chữ số
- `{hour}`: giờ 2 chữ số
- `{device_code}`: mã thiết bị
- `{device_name}`: tên thiết bị đã được làm sạch ký tự
- `{device}`: `{device_code}_{device_name}`
- `{file_name}`: tên file gốc
- `{file_type}`: `video`, `audio`, `image`

Ví dụ pattern:

```ini
folder_pattern = {yyyy}/{mm}/{dd}/{device}
folder_pattern = {device}/{date}
folder_pattern = {file_type}/{yyyy}-{mm}-{dd}/{device_code}
```

Có thể chỉnh `folder_pattern` trong GUI hoặc trực tiếp trong `src\nvl_exporter.ini` / file `.ini` cạnh `.exe` sau khi build.

## Lưu ý

- `vendor/ffmpeg/bin/` chứa ffprobe và DLL (~220MB), nên thêm vào `.gitignore` hoặc dùng Git LFS nếu cần.
- File config (`nvl_exporter.ini`) lưu host/user, không commit lên git.
- Output data (`evidence_export_out/`) không commit lên git.
