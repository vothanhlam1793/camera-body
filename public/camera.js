const deviceIdInput = document.getElementById('deviceId');
const deviceNameInput = document.getElementById('deviceName');
const statusText = document.getElementById('statusText');
const rtspText = document.getElementById('rtspText');
const ingestText = document.getElementById('ingestText');
const bytesText = document.getElementById('bytesText');
const preview = document.getElementById('preview');
const startCameraBtn = document.getElementById('startCameraBtn');
const startStreamBtn = document.getElementById('startStreamBtn');
const stopStreamBtn = document.getElementById('stopStreamBtn');

let mediaStream = null;
let heartbeatTimer = null;
let mediaRecorder = null;
let ws = null;
let isStreaming = false;
let bytesSent = 0;
let recorderMimeType = '';

function sanitizeDeviceId(value) {
  return value
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9-]/g, '-')
    .replace(/-+/g, '-')
    .replace(/^-|-$/g, '');
}

function getPayload() {
  return {
    deviceId: sanitizeDeviceId(deviceIdInput.value),
    deviceName: deviceNameInput.value.trim() || 'Phone camera',
  };
}

function setStatus(text) {
  statusText.textContent = text;
}

function setRtsp(url) {
  rtspText.textContent = url || 'not assigned';
}

function setIngest(text) {
  ingestText.textContent = text;
}

function setBytes(value) {
  bytesText.textContent = Intl.NumberFormat().format(value);
}

async function postJson(url, payload) {
  const response = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });

  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(data.error || 'Request failed');
  }

  return response.json();
}

async function ensureRegistered() {
  const payload = getPayload();
  if (!payload.deviceId) {
    throw new Error('Device ID is required');
  }

  const data = await postJson('/api/devices/register', payload);
  setRtsp(data.device.rtspUrl);
  return data.device;
}

function pickMimeType() {
  const candidates = [
    'video/webm;codecs=vp8',
    'video/webm',
    'video/mp4;codecs=avc1.42E01E',
    'video/mp4',
  ];

  for (const candidate of candidates) {
    if (MediaRecorder.isTypeSupported(candidate)) {
      return candidate;
    }
  }

  return '';
}

async function startCamera() {
  if (mediaStream) {
    return mediaStream;
  }

  setStatus('requesting camera');
  mediaStream = await navigator.mediaDevices.getUserMedia({
    video: {
      facingMode: { ideal: 'environment' },
      width: { ideal: 1280 },
      height: { ideal: 720 },
    },
    audio: false,
  });
  preview.srcObject = mediaStream;
  setStatus('camera ready');
  return mediaStream;
}

function startHeartbeat() {
  stopHeartbeat();
  heartbeatTimer = window.setInterval(async () => {
    try {
      const payload = { ...getPayload() };
      const data = await postJson('/api/devices/heartbeat', payload);
      setStatus(data.device.status);
      setRtsp(data.device.rtspUrl);
    } catch (error) {
      setStatus(`heartbeat error: ${error.message}`);
    }
  }, 5000);
}

function stopHeartbeat() {
  if (heartbeatTimer) {
    clearInterval(heartbeatTimer);
    heartbeatTimer = null;
  }
}

function closeSocket() {
  if (ws) {
    ws.close();
    ws = null;
  }
  setIngest('disconnected');
}

function stopRecorder() {
  if (mediaRecorder && mediaRecorder.state !== 'inactive') {
    mediaRecorder.stop();
  }
  mediaRecorder = null;
}

function buildWebSocketUrl(pathname) {
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  return `${protocol}//${window.location.host}${pathname}`;
}

function waitForSocketReady(socket) {
  return new Promise((resolve, reject) => {
    const timeoutId = window.setTimeout(() => {
      reject(new Error('WebSocket connection timed out'));
    }, 10000);

    socket.addEventListener('message', function onMessage(event) {
      try {
        const data = JSON.parse(event.data);
        if (data.type === 'ready') {
          socket.removeEventListener('message', onMessage);
          clearTimeout(timeoutId);
          resolve(data);
        }
      } catch (_error) {
      }
    });

    socket.addEventListener('error', () => {
      clearTimeout(timeoutId);
      reject(new Error('WebSocket error'));
    }, { once: true });
  });
}

async function startStreaming() {
  await startCamera();
  await ensureRegistered();

  recorderMimeType = pickMimeType();
  if (!recorderMimeType) {
    throw new Error('No supported MediaRecorder mime type found');
  }

  setStatus('preparing stream');
  const startData = await postJson('/api/streams/start', {
    ...getPayload(),
    codec: recorderMimeType,
  });
  setRtsp(startData.device.rtspUrl);

  const socket = new WebSocket(buildWebSocketUrl(startData.ingestUrl || '/ws/ingest'));
  socket.binaryType = 'arraybuffer';

  socket.addEventListener('open', () => {
    socket.send(
      JSON.stringify({
        ...getPayload(),
        codec: recorderMimeType,
      }),
    );
    setIngest('connected');
  });

  socket.addEventListener('close', () => {
    setIngest('closed');
    if (isStreaming) {
      setStatus('stream disconnected');
    }
  });

  socket.addEventListener('error', () => {
    setIngest('error');
  });

  const ready = await waitForSocketReady(socket);
  ws = socket;
  setRtsp(ready.rtspUrl);

  bytesSent = 0;
  setBytes(bytesSent);

  mediaRecorder = new MediaRecorder(mediaStream, recorderMimeType ? { mimeType: recorderMimeType } : undefined);
  mediaRecorder.addEventListener('dataavailable', async (event) => {
    if (!event.data || event.data.size === 0 || !ws || ws.readyState !== WebSocket.OPEN) {
      return;
    }

    const buffer = await event.data.arrayBuffer();
    ws.send(buffer);
    bytesSent += buffer.byteLength;
    setBytes(bytesSent);
  });

  mediaRecorder.addEventListener('error', (event) => {
    setStatus(`recorder error: ${event.error?.message || 'unknown error'}`);
  });

  mediaRecorder.start(1000);
  isStreaming = true;
  setStatus('streaming');
  startHeartbeat();
}

async function stopStreaming() {
  const payload = getPayload();
  stopRecorder();
  closeSocket();
  isStreaming = false;
  stopHeartbeat();

  if (!payload.deviceId) {
    setStatus('idle');
    return;
  }

  try {
    const data = await postJson('/api/streams/stop', payload);
    setStatus(data.device.status);
    setRtsp(data.device.rtspUrl);
  } catch (error) {
    setStatus(`stop error: ${error.message}`);
  }
}

startCameraBtn.addEventListener('click', async () => {
  try {
    await ensureRegistered();
    await startCamera();
  } catch (error) {
    setStatus(`camera error: ${error.message}`);
  }
});

startStreamBtn.addEventListener('click', async () => {
  try {
    await startStreaming();
  } catch (error) {
    setStatus(`stream error: ${error.message}`);
    closeSocket();
    stopRecorder();
    isStreaming = false;
  }
});

stopStreamBtn.addEventListener('click', async () => {
  await stopStreaming();
});

window.addEventListener('beforeunload', () => {
  stopRecorder();
  closeSocket();
  stopHeartbeat();
});
