# Web-Stream - CyberCity Camera Viewer

Ung dung web nho xem camera CCTV tu he thong CyberCity qua trinh duyet.

## Cach hoat dong

```
Browser -> Flask app -> ffmpeg -> RTSP camera
                     <- HLS (.m3u8 / .ts) <-
```

## Yeu cau

- Python 3.10+
- ffmpeg (trong PATH hoac dat vao `ffmpeg_bin/`)
- Truy cap duoc may chu CyberCity (VPN neu can)

## Cai dat

```bash
cd web-stream
pip install -r requirements.txt
```

## Chay

```bash
python app.py
```

Mo trinh duyet tai: http://localhost:5000

Cac tuy chon:
```bash
python app.py --port 8080          # doi port
python app.py --host 0.0.0.0       # cho phep truy cap tu may khac trong mang
python app.py --debug              # che do debug (khong dung trong production)
```

## Bien moi truong (tuy chon)

| Bien              | Mo ta                        | Mac dinh         |
|-------------------|------------------------------|------------------|
| CYBER_HOST        | IP may chu CyberCity         | cybercity.example.local    |
| CYBER_USER        | Username mac dinh tren form  | your-username         |
| WEBSTREAM_SECRET  | Flask secret key             | (dev default)    |

## Cau truc thu muc

```
web-stream/
├── app.py                # Flask routes
├── cybercity_client.py   # CyberCity API client
├── streamer.py           # ffmpeg HLS manager
├── requirements.txt
├── templates/
│   ├── base.html
│   ├── login.html
│   ├── devices.html
│   └── player.html
└── runtime/
    └── hls/              # HLS segments (tu dong tao)
```

## Luu y

- App nay thiet ke cho 1 nguoi dung cung luc (local/noi bo).
- ffmpeg se transcode sang H.264 + HLS de trinh duyet phat duoc.
- Stream token tu dong renew moi 20 giay.
- Session keepalive chay background tu dong.
