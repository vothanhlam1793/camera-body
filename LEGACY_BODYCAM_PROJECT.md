# Dß╗▒ ├ín Camera Body Fake

## Mß╗Ñc ti├¬u

X├óy dß╗▒ng mß╗Öt hß╗ç thß╗æng giß║ú lß║¡p camera body bß║▒ng ─æiß╗çn thoß║íi v├á website, ─æß╗â tß║ío ra luß╗ông RTSP phß╗Ñc vß╗Ñ cho hß╗ç thß╗æng AI hoß║╖c c├íc phß║ºn mß╗üm xß╗¡ l├╜ video kh├íc.

Luß╗ông mong muß╗æn cß╗ºa dß╗▒ ├ín:

1. ─Éiß╗çn thoß║íi truy cß║¡p v├áo trang web `/camera`
2. Tr├¼nh duyß╗çt xin quyß╗ün mß╗ƒ camera
3. ─Éiß╗çn thoß║íi bß║»t ─æß║ºu gß╗¡i dß╗» liß╗çu video vß╗ü server
4. Server nhß║¡n dß╗» liß╗çu video v├á ─æß║⌐y tiß║┐p sang `MediaMTX`
5. `MediaMTX` cß║Ñp ra mß╗Öt ─æß╗ïa chß╗ë RTSP theo `device_id`
6. M├íy t├¡nh hoß║╖c hß╗ç thß╗æng AI mß╗ƒ RTSP ─æ├│ nh╞░ ─æang mß╗ƒ camera thß║¡t

V├¡ dß╗Ñ:

- ─Éiß╗çn thoß║íi `bodycam-01`
- RTSP ─æß║ºu ra mong muß╗æn: `rtsp://localhost:8554/bodycam-01`

## Nhß╗»ng g├¼ ─æ├ú l├ám ─æ╞░ß╗úc

### 1. Dß╗▒ng khung project

─É├ú tß║ío project Node.js trong th╞░ mß╗Ñc:

- `D:\Dev\CameraBody`

Th├ánh phß║ºn ch├¡nh:

- `server.js`: server backend
- `public/camera.html`: trang ─æiß╗çn thoß║íi mß╗ƒ camera
- `public/streams.html`: trang xem danh s├ích stream
- `public/camera.js`: logic camera ph├¡a tr├¼nh duyß╗çt
- `public/streams.js`: logic hiß╗ân thß╗ï stream ph├¡a quß║ún trß╗ï
- `public/styles.css`: giao diß╗çn

### 2. X├óy dß╗▒ng giao diß╗çn web c╞í bß║ún

─É├ú c├│ 2 trang ch├¡nh:

- `/camera`: d├╣ng tr├¬n ─æiß╗çn thoß║íi ─æß╗â nhß║¡p `device_id`, bß║¡t camera, bß║»t ─æß║ºu stream
- `/streams`: d├╣ng tr├¬n m├íy t├¡nh ─æß╗â theo d├╡i c├íc thiß║┐t bß╗ï ─æang hoß║ít ─æß╗Öng v├á RTSP URL t╞░╞íng ß╗⌐ng

### 3. X├óy dß╗▒ng backend quß║ún l├╜ thiß║┐t bß╗ï

Backend hiß╗çn c├│ c├íc API ch├¡nh:

- `POST /api/devices/register`
- `POST /api/streams/start`
- `POST /api/streams/stop`
- `POST /api/devices/heartbeat`
- `GET /api/streams`
- `GET /api/streams/:deviceId/debug`
- `GET /health`

Chß╗⌐c n─âng backend hiß╗çn c├│:

- quß║ún l├╜ `device_id`
- quß║ún l├╜ trß║íng th├íi thiß║┐t bß╗ï
- heartbeat
- thß╗æng k├¬ thiß║┐t bß╗ï active
- sinh RTSP URL theo `device_id`

### 4. T├¡ch hß╗úp MediaMTX

─É├ú ─æ╞░a bß║ún portable cß╗ºa `MediaMTX` v├áo project:

- `D:\Dev\CameraBody\mediamtx\mediamtx.exe`

─É├ú x├íc nhß║¡n `MediaMTX` c├│ thß╗â chß║íy local v├á mß╗ƒ c├íc listener mß║╖c ─æß╗ïnh, trong ─æ├│ c├│:

- RTSP: `:8554`
- HLS: `:8888`
- WebRTC: `:8889`

### 5. T├¡ch hß╗úp bß╗Ö c├┤ng cß╗Ñ media local

─É├ú copy c├íc c├┤ng cß╗Ñ cß║ºn d├╣ng v├áo project:

- `ffmpeg_bin`
- `vlc`

─É╞░ß╗¥ng dß║½n ch├¡nh:

- `D:\Dev\CameraBody\ffmpeg_bin\ffmpeg-master-latest-win64-gpl-shared\bin\ffmpeg.exe`
- `D:\Dev\CameraBody\ffmpeg_bin\ffmpeg-master-latest-win64-gpl-shared\bin\ffprobe.exe`
- `D:\Dev\CameraBody\vlc\vlc.exe`

### 6. ─É├ú thay ─æß╗òi h╞░ß╗¢ng kiß║┐n tr├║c cho ─æ├║ng h╞ín

Ban ─æß║ºu hß╗ç thß╗æng chß╗ë mß╗¢i ß╗ƒ mß╗⌐c:

- mß╗ƒ camera tr├¬n ─æiß╗çn thoß║íi
- ─æß╗òi trß║íng th├íi stream tr├¬n backend
- sinh RTSP URL dß║íng placeholder

Sau ─æ├│ ─æ├ú chuyß╗ân dß║ºn sang flow hß╗úp l├╜ h╞ín:

- browser d├╣ng `MediaRecorder`
- browser gß╗¡i dß╗» liß╗çu qua `WebSocket`
- Node nhß║¡n dß╗» liß╗çu v├á pipe sang `ffmpeg`
- `ffmpeg` publish v├áo `MediaMTX`
- `MediaMTX` cß║Ñp RTSP theo `device_id`

### 7. Tß║ío script chß║íy nhanh

─É├ú tß║ío c├íc file `.bat` ─æß╗â khß╗ƒi ─æß╗Öng nhanh tß╗½ng phß║ºn:

- `run-platform.bat`
- `run-node-server.bat`
- `run-mediamtx.bat`
- `run-all-black-stream.bat`
- `run-black-stream.bat`
- `open-black-vlc.bat`
- `probe-black-stream.bat`
- `show-logs.bat`

Mß╗Ñc ─æ├¡ch:

- chß║íy website
- chß║íy `MediaMTX`
- test RTSP local
- ghi log ─æß╗â dß╗à debug

## T├¼nh trß║íng hiß╗çn tß║íi

### ─É├ú ß╗òn

- Khung project ─æ├ú c├│
- Website ─æ├ú c├│ giao diß╗çn v├á API c╞í bß║ún
- `MediaMTX` ─æ├ú ─æ╞░ß╗úc ─æ╞░a v├áo project v├á chß║íy local ─æ╞░ß╗úc
- `ffmpeg` v├á `VLC` ─æ├ú sß║╡n s├áng trong project
- Backend ─æ├ú ─æ╞░ß╗úc ─æß╗òi sang h╞░ß╗¢ng ingest thß║¡t qua `WebSocket`

### Ch╞░a ho├án tß║Ñt

Luß╗ông end-to-end sau ─æ├óy ch╞░a ─æ╞░ß╗úc x├íc nhß║¡n chß║íy ho├án chß╗ënh tr├¬n thiß║┐t bß╗ï thß║¡t:

1. ─Éiß╗çn thoß║íi mß╗ƒ `/camera`
2. Bß║Ñm `Start Camera`
3. Bß║Ñm `Start Streaming`
4. Browser gß╗¡i chunk video vß╗ü server
5. Server nhß║¡n chunk v├á ─æß║⌐y sang `ffmpeg`
6. `ffmpeg` publish th├ánh c├┤ng v├áo `MediaMTX`
7. `VLC` mß╗ƒ ─æ╞░ß╗úc `rtsp://localhost:8554/{device_id}`

N├│i ngß║»n gß╗ìn:

- phß║ºn khung ─æ├ú c├│
- phß║ºn media bridge ─æ├ú ─æ╞░ß╗úc nß╗æi vß╗ü mß║╖t code
- nh╞░ng ch╞░a x├íc thß╗▒c trß╗ìn vß║╣n tr├¬n ─æiß╗çn thoß║íi thß║¡t v├á luß╗ông RTSP thß║¡t

## C├íc vß║Ñn ─æß╗ü ─æ├ú gß║╖p trong qu├í tr├¼nh l├ám

### 1. RTSP ban ─æß║ºu chß╗ë l├á link giß║ú

Ban ─æß║ºu backend chß╗ë tß║ío URL kiß╗âu:

- `rtsp://localhost:8554/bodycam-01`

nh╞░ng ch╞░a c├│ stream thß║¡t ph├¡a sau.

### 2. H╞░ß╗¢ng d├╣ng `ffmpeg -rtsp_flags listen` kh├┤ng ph├╣ hß╗úp

─É├ú thß╗¡ biß║┐n `ffmpeg` th├ánh RTSP server trß╗▒c tiß║┐p cho tß╗½ng stream, nh╞░ng c├ích n├áy kh├┤ng ß╗òn ─æß╗ïnh v├á kh├┤ng ─æ├║ng vai tr├▓ khi ─æ├ú c├│ `MediaMTX`.

Kß║┐t luß║¡n:

- `MediaMTX` phß║úi l├á RTSP server ch├¡nh
- `ffmpeg` chß╗ë n├¬n l├ám nhiß╗çm vß╗Ñ bridge hoß║╖c transcode

### 3. Batch file ban ─æß║ºu ch╞░a ß╗òn ─æß╗ïnh

Mß╗Öt sß╗æ script `.bat` ban ─æß║ºu bß╗ï lß╗ùi do:

- c├ích mß╗ƒ process nß╗ün
- redirect log
- quoting giß╗»a `cmd`, `powershell`, `start`

─É├ú chß╗ënh lß║íi nhiß╗üu lß║ºn, nh╞░ng vß║½n cß║ºn test th├¬m ─æß╗â ─æß║úm bß║úo `run-platform.bat` chß║íy ß╗òn ─æß╗ïnh tuyß╗çt ─æß╗æi.

### 4. M├┤i tr╞░ß╗¥ng shell hiß╗çn tß║íi dß╗à treo khi chß║íy process d├ái

Trong m├┤i tr╞░ß╗¥ng l├ám viß╗çc hiß╗çn tß║íi, khi gß╗Öp nhiß╗üu lß╗çnh chß║íy nß╗ün v├áo mß╗Öt lß║ºn gß╗ìi shell th├¼ c├│ thß╗â bß╗ï treo hoß║╖c bß╗ï kill process con.

V├¼ vß║¡y ─æ├ú t├ích logic chß║íy th├ánh nhiß╗üu file `.bat` ri├¬ng ─æß╗â giß║úm rß╗ºi ro n├áy.

## Kiß║┐n tr├║c hiß╗çn tß║íi cß╗ºa hß╗ç thß╗æng

Luß╗ông ─æang h╞░ß╗¢ng tß╗¢i:

1. ─Éiß╗çn thoß║íi mß╗ƒ `/camera`
2. Browser lß║Ñy camera bß║▒ng `getUserMedia`
3. Browser d├╣ng `MediaRecorder`
4. Browser gß╗¡i chunk video qua `WebSocket` ─æß║┐n Node
5. Node spawn `ffmpeg`
6. Node pipe chunk v├áo `stdin` cß╗ºa `ffmpeg`
7. `ffmpeg` publish sang `MediaMTX`
8. `MediaMTX` cß║Ñp RTSP output
9. `/streams` hiß╗ân thß╗ï trß║íng th├íi thiß║┐t bß╗ï v├á RTSP URL

## C├ích chß║íy hiß╗çn tß║íi

### Chß║íy nß╗ün tß║úng ch├¡nh

Chß║íy file:

```bat
run-platform.bat
```

Mß╗Ñc ─æ├¡ch:

- chß║íy Node server
- chß║íy `MediaMTX`

Sau ─æ├│ mß╗ƒ:

- `http://localhost:3000/`
- `http://localhost:3000/camera`
- `http://localhost:3000/streams`

### Test RTSP giß║ú lß║¡p ri├¬ng

Nß║┐u chß╗ë muß╗æn test RTSP local bß║▒ng nguß╗ôn giß║ú lß║¡p:

```bat
run-all-black-stream.bat
```

Hoß║╖c chß║íy lß║ºn l╞░ß╗út:

```bat
run-mediamtx.bat
run-black-stream.bat
open-black-vlc.bat
```

Luß╗ông test n├áy chß╗ë d├╣ng ─æß╗â kiß╗âm tra pipeline RTSP c╞í bß║ún, kh├┤ng phß║úi luß╗ông thß║¡t tß╗½ ─æiß╗çn thoß║íi.

## Log v├á debug

Th╞░ mß╗Ñc log:

- `D:\Dev\CameraBody\logs`

C├íc log th╞░ß╗¥ng d├╣ng:

- `node-server.out.log`
- `node-server.err.log`
- `mediamtx.out.log`
- `mediamtx.err.log`
- `ffmpeg-black.out.log`
- `ffmpeg-black.err.log`

C├│ thß╗â mß╗ƒ nhanh th╞░ mß╗Ñc log bß║▒ng:

```bat
show-logs.bat
```

Debug API cho tß╗½ng thiß║┐t bß╗ï:

- `http://localhost:3000/api/streams/{device_id}/debug`

V├¡ dß╗Ñ:

- `http://localhost:3000/api/streams/bodycam-01/debug`

## C├┤ng viß╗çc c├▓n lß║íi

### ╞»u ti├¬n cao

1. L├ám sß║ích ho├án to├án `run-platform.bat` ─æß╗â chß║íy ß╗òn ─æß╗ïnh
2. Test bß║▒ng ─æiß╗çn thoß║íi thß║¡t, ╞░u ti├¬n Android Chrome tr╞░ß╗¢c
3. X├íc nhß║¡n `MediaRecorder` codec c├│ t╞░╞íng th├¡ch vß╗¢i `ffmpeg` hay kh├┤ng
4. X├íc nhß║¡n `ffmpeg` publish th├ánh c├┤ng v├áo `MediaMTX`
5. X├íc nhß║¡n `VLC` mß╗ƒ ─æ╞░ß╗úc RTSP theo `device_id`

### Sau khi end-to-end chß║íy ─æ╞░ß╗úc

1. Cß║úi thiß╗çn reconnect nß║┐u ─æiß╗çn thoß║íi mß║Ñt mß║íng
2. Hß╗ù trß╗ú nhiß╗üu thiß║┐t bß╗ï ─æß╗ông thß╗¥i ß╗òn ─æß╗ïnh h╞ín
3. Bß╗ò sung ─æ─âng nhß║¡p hoß║╖c x├íc thß╗▒c thiß║┐t bß╗ï
4. C├ón nhß║»c chuyß╗ân ingest sang WebRTC nß║┐u cß║ºn giß║úm ─æß╗Ö trß╗à

## Ghi ch├║ quan trß╗ìng

Hiß╗çn tß║íi dß╗▒ ├ín ─æang ß╗ƒ trß║íng th├íi:

- c├│ nß╗ün tß║úng t╞░╞íng ─æß╗æi ─æß║ºy ─æß╗º
- ─æ├ú ─æi ─æ├║ng h╞░ß╗¢ng h╞ín so vß╗¢i bß║ún ─æß║ºu
- ch╞░a ho├án tß║Ñt kiß╗âm chß╗⌐ng thß╗▒c tß║┐ tß╗½ ─æiß╗çn thoß║íi ─æß║┐n RTSP

Muß╗æn d├╣ng ─æ╞░ß╗úc thß╗▒c tß║┐ th├¼ b╞░ß╗¢c bß║»t buß╗Öc tiß║┐p theo l├á:

- test mß╗Öt thiß║┐t bß╗ï thß║¡t
- ─æß╗ìc log
- fix codec/container
- x├íc nhß║¡n VLC hoß║╖c AI mß╗ƒ ─æ╞░ß╗úc RTSP thß║¡t

## File quan trß╗ìng trong project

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
