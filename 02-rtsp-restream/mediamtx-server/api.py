# -*- coding: utf-8 -*-
"""
Control API cho CyberCity Restream Server
FastAPI endpoints de quan ly streams
"""
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse
import sys
import json
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from stream_manager import StreamManager

app = FastAPI(
    title='CyberCity Restream API',
    description='API quan ly restream streams tu CyberCity',
    version='1.0.0',
)

# Khoi tao StreamManager
config_path = Path(__file__).parent / 'config.json'
with open(config_path, 'r', encoding='utf-8') as f:
    config = json.load(f)

stream_manager = StreamManager(config)


@app.on_event('startup')
async def startup_event():
    """Khoi tao khi API start"""
    if not stream_manager.init_client():
        print('[!] Khong the ket noi toi CyberCity!')


@app.on_event('shutdown')
async def shutdown_event():
    """Cleanup khi API stop"""
    stream_manager.cleanup()


@app.get('/')
async def root():
    """Trang chu - chuyen huong toi Web UI"""
    html = '<html><head><meta http-equiv="refresh" content="0;url=/ui/"></head>'
    html += '<body>Redirecting to <a href="/ui/">Web UI</a>...</body></html>'
    return HTMLResponse(content=html)


@app.get('/cameras')
async def list_cameras():
    """Liet ke tat ca camera online tu CyberCity"""
    cameras = stream_manager.get_online_cameras()
    return {'total': len(cameras), 'cameras': cameras}


@app.get('/streams')
async def list_streams():
    """Liet ke cac stream dang chay"""
    streams = stream_manager.list_streams()
    return {'total': len(streams), 'streams': streams}


@app.post('/streams/{device_code}')
async def start_stream(device_code: str, channel: int = 1):
    """Bat dau restream cho camera"""
    result = stream_manager.start_restream(device_code, channel)
    if 'error' in result:
        raise HTTPException(status_code=400, detail=result['error'])
    return result


@app.delete('/streams/{device_code}')
async def stop_stream(device_code: str):
    """Dung restream cho camera"""
    result = stream_manager.stop_restream(device_code)
    if 'error' in result:
        raise HTTPException(status_code=400, detail=result['error'])
    return result


@app.get('/streams/{device_code}')
async def get_stream_info(device_code: str):
    """Lay thong tin chi tiet cua stream"""
    streams = stream_manager.list_streams()
    for s in streams:
        if s['device_code'] == device_code:
            return s
    raise HTTPException(status_code=404, detail='Stream ' + device_code + ' khong ton tai')


# Mount Web UI
ui_path = Path(__file__).parent / 'web_ui'
if ui_path.exists():
    app.mount('/ui', StaticFiles(directory=str(ui_path), html=True), name='web_ui')
