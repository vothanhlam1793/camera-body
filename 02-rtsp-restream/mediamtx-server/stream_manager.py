# -*- coding: utf-8 -*-
"""
Stream Manager - Quan ly vong doi stream: start/stop, token refresh
Su dung lai CyberCityClient tu cybercity_client.py
"""
import sys
import os
import json
import time
import threading
import requests
from pathlib import Path

# Add parent directory to path de import cybercity_client
sys.path.insert(0, str(Path(__file__).parent.parent))
from cybercity_client import CyberCityClient, LoginError, APIError


class StreamManager:
    def __init__(self, config):
        self.config = config
        self.cc_config = config['cybercity']
        self.mtx_config = config['mediamtx']
        self.srv_config = config['server']
        self.stream_config = config['streams']

        self.client = None
        api_url = self.mtx_config['api_url']
        self.mtx_api = api_url.rstrip('/') + '/v3/config/paths/pathes'
        self.active_streams = {}  # device_code -> stream info
        self._lock = threading.Lock()

    def init_client(self):
        """Khoi tao va login CyberCity client"""
        host = self.cc_config['host']
        print('[*] Dang ket noi toi CyberCity: ' + host)
        self.client = CyberCityClient(
            host=host,
            port=self.cc_config.get('port', 443),
            verify_ssl=False,
            timeout=10.0,
        )
        try:
            info = self.client.login_or_kick(
                user=self.cc_config['user'],
                password=self.cc_config['password'],
                mac=self.cc_config.get('mac', ''),
            )
            level = getattr(info, 'user_level', 'N/A')
            print('[+] Login OK: ' + info.user_name + ' (level=' + str(level) + ')')
            self.client.start_keepalive()
            return True
        except LoginError as e:
            print('[-] Login that bai: ' + str(e))
            return False

    def get_online_cameras(self):
        """Lay danh sach camera online"""
        if not self.client:
            return []
        devices = self.client.get_devices(online_only=True)
        result = []
        for d in devices:
            result.append({
                'code': d.code,
                'name': d.name,
                'ip': d.ip,
                'is_online': d.is_online
            })
        return result

    def start_restream(self, device_code, channel=None):
        """Bat dau restream cho 1 camera"""
        if not self.client:
            return {'error': 'Chua login CyberCity'}

        if channel is None:
            channel = self.stream_config['default_channel']

        with self._lock:
            if device_code in self.active_streams:
                return {'error': 'Stream ' + device_code + ' dang chay'}

            print('[*] Bat dau restream: ' + device_code + ' (channel ' + str(channel) + ')')
            try:
                sv = self.client.start_video(device_code, channel=channel)
                if not sv.url:
                    return {'error': 'Khong lay duoc RTSP URL cho ' + device_code}

                rtsp_url = sv.url.split('|')[0] + '?token=' + sv.token
                path_name = 'cybercity/' + device_code

                # Them path vao MediaMTX
                resp = requests.put(
                    self.mtx_api + '/' + path_name,
                    json={
                        'source': rtsp_url,
                        'sourceRtspProtocol': self.stream_config['source_rtsp_protocol'],
                        'sourceOnDemand': self.stream_config['source_on_demand'],
                    },
                    timeout=5,
                )
                if resp.status_code not in (200, 201):
                    return {'error': 'MediaMTX API loi: ' + str(resp.status_code) + ' ' + resp.text[:100]}

                # Luu thong tin stream
                rtsp_port = str(self.mtx_config['rtsp_port'])
                rtsp_out = 'rtsp://localhost:' + rtsp_port + '/' + path_name
                stream_info = {
                    'device_code': device_code,
                    'channel': channel,
                    'path_name': path_name,
                    'current_token': sv.token,
                    'rtsp_url_src': rtsp_url,
                    'rtsp_url_out': rtsp_out,
                    'started_at': time.time(),
                    'refresh_thread': None,
                }
                self.active_streams[device_code] = stream_info

                # Bat dau thread refresh token
                self._start_refresh_thread(device_code)

                print('[+] Restream OK: ' + rtsp_out)
                return {
                    'status': 'started',
                    'device_code': device_code,
                    'rtsp_url': rtsp_out,
                }

            except APIError as e:
                return {'error': 'API loi: code=' + str(e.code) + ' desc=' + str(e.desc)}
            except Exception as e:
                return {'error': str(e)}

    def stop_restream(self, device_code):
        """Dung restream cho 1 camera"""
        with self._lock:
            if device_code not in self.active_streams:
                return {'error': 'Stream ' + device_code + ' khong dang chay'}

            stream_info = self.active_streams[device_code]
            path_name = stream_info['path_name']

            # Xoa path khoi MediaMTX
            try:
                resp = requests.delete(self.mtx_api + '/' + path_name, timeout=5)
                print('[*] Da xoa path ' + path_name + ' khoi MediaMTX: ' + str(resp.status_code))
            except Exception as e:
                print('[!] Loi xoa path MediaMTX: ' + str(e))

            # Xoa khoi active streams (se tu dong dung thread refresh)
            del self.active_streams[device_code]
            print('[+] Da dung restream: ' + device_code)
            return {'status': 'stopped', 'device_code': device_code}

    def _start_refresh_thread(self, device_code):
        """Bat dau thread tu dong refresh token"""

        def refresh_loop():
            while device_code in self.active_streams:
                time.sleep(self.srv_config['token_refresh_interval'])
                if device_code not in self.active_streams:
                    break

                try:
                    stream_info = self.active_streams.get(device_code)
                    if not stream_info:
                        break

                    sv = self.client.start_video(device_code, channel=stream_info['channel'])
                    if sv.url and sv.token:
                        new_url = sv.url.split('|')[0] + '?token=' + sv.token
                        path_name = stream_info['path_name']

                        resp = requests.put(
                            self.mtx_api + '/' + path_name,
                            json={'source': new_url},
                            timeout=5,
                        )
                        if resp.status_code in (200, 201):
                            stream_info['current_token'] = sv.token
                            stream_info['rtsp_url_src'] = new_url
                            token_short = sv.token[-6:] if len(sv.token) > 6 else sv.token
                            print('[+] Da refresh token cho ' + device_code + ': ...' + token_short)
                        else:
                            print('[!] Refresh token ' + device_code + ' that bai: ' + str(resp.status_code))
                    else:
                        print('[!] Khong lay duoc URL moi cho ' + device_code)
                except Exception as e:
                    print('[!] Refresh token loi cho ' + device_code + ': ' + str(e))

        t = threading.Thread(target=refresh_loop, daemon=True)
        t.start()
        self.active_streams[device_code]['refresh_thread'] = t

    def list_streams(self):
        """Liet ke cac stream dang chay"""
        result = []
        for code, info in self.active_streams.items():
            result.append({
                'device_code': code,
                'channel': info['channel'],
                'rtsp_url': info['rtsp_url_out'],
                'started_at': info['started_at'],
                'uptime_seconds': int(time.time() - info['started_at']),
            })
        return result

    def cleanup(self):
        """Dung tat ca streams va logout"""
        print('\n[*] Dang dung tat ca streams...')
        device_codes = list(self.active_streams.keys())
        for code in device_codes:
            self.stop_restream(code)

        if self.client:
            print('[*] Dang logout CyberCity...')
            try:
                self.client.logout()
            except Exception:
                pass
