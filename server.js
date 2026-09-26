const express = require('express');
const http = require('http');
const path = require('path');
const { spawn } = require('child_process');
const { WebSocketServer } = require('ws');

const app = express();
const server = http.createServer(app);
const wss = new WebSocketServer({ server, path: '/ws/ingest' });

const port = process.env.PORT || 3000;
const rtspHost = process.env.RTSP_HOST || 'localhost';
const rtspPort = process.env.RTSP_PORT || '8554';
const mediamtxHost = process.env.MEDIAMTX_HOST || '127.0.0.1';
const mediamtxRtspPort = process.env.MEDIAMTX_RTSP_PORT || rtspPort;
const heartbeatTimeoutMs = Number(process.env.HEARTBEAT_TIMEOUT_MS || 20000);
const ffmpegPath = path.join(
  __dirname,
  'ffmpeg_bin',
  'ffmpeg-master-latest-win64-gpl-shared',
  'bin',
  'ffmpeg.exe',
);

app.use(express.json());
app.use(express.static(path.join(__dirname, 'public')));

const devices = new Map();
const publishers = new Map();

function nowIso() {
  return new Date().toISOString();
}

function sanitizeDeviceId(input) {
  return String(input || '')
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9-]/g, '-')
    .replace(/-+/g, '-')
    .replace(/^-|-$/g, '');
}

function buildRtspUrl(deviceId) {
  return `rtsp://${rtspHost}:${rtspPort}/${deviceId}`;
}

function buildPublishUrl(deviceId) {
  return `rtsp://${mediamtxHost}:${mediamtxRtspPort}/${deviceId}`;
}

function deriveStatus(device) {
  if (!device) {
    return 'offline';
  }

  const isAlive = Date.now() - new Date(device.lastSeen).getTime() <= heartbeatTimeoutMs;
  if (!isAlive) {
    return 'offline';
  }

  if (device.ingestConnected && device.publisherReady) {
    return 'streaming';
  }

  if (device.ingestConnected) {
    return 'connecting';
  }

  return 'registered';
}

function serializeDevice(device) {
  const status = deriveStatus(device);
  return {
    deviceId: device.deviceId,
    deviceName: device.deviceName,
    status,
    rtspUrl: device.rtspUrl,
    lastSeen: device.lastSeen,
    startedAt: device.startedAt,
    updatedAt: device.updatedAt,
    streaming: status === 'streaming',
    ingestConnected: Boolean(device.ingestConnected),
    publisherReady: Boolean(device.publisherReady),
    bytesReceived: device.bytesReceived || 0,
    codec: device.codec || 'video/webm;codecs=vp8',
    lastError: device.lastError || '',
  };
}

function upsertDevice(payload, updates = {}) {
  const deviceId = sanitizeDeviceId(payload.deviceId);
  if (!deviceId) {
    return null;
  }

  const existing = devices.get(deviceId);
  const timestamp = nowIso();
  const next = {
    deviceId,
    deviceName: String(payload.deviceName || existing?.deviceName || 'Unknown device').trim(),
    rtspUrl: buildRtspUrl(deviceId),
    startedAt: existing?.startedAt || timestamp,
    updatedAt: timestamp,
    lastSeen: timestamp,
    ingestConnected: existing?.ingestConnected || false,
    publisherReady: existing?.publisherReady || false,
    bytesReceived: existing?.bytesReceived || 0,
    codec: existing?.codec || 'video/webm;codecs=vp8',
    lastError: existing?.lastError || '',
    ...existing,
    ...updates,
  };

  next.deviceId = deviceId;
  next.deviceName = String(next.deviceName || 'Unknown device').trim();
  next.rtspUrl = buildRtspUrl(deviceId);
  next.updatedAt = timestamp;
  next.lastSeen = updates.lastSeen || timestamp;
  if (!existing) {
    next.startedAt = timestamp;
  }

  devices.set(deviceId, next);
  return next;
}

function stopPublisher(deviceId) {
  const publisher = publishers.get(deviceId);
  if (!publisher) {
    return;
  }

  try {
    publisher.stdin.end();
  } catch (_error) {
  }

  if (!publisher.process.killed) {
    publisher.process.kill();
  }

  publishers.delete(deviceId);
}

function ensurePublisher(deviceId, codec) {
  const existing = publishers.get(deviceId);
  if (existing && !existing.process.killed) {
    return existing;
  }

  const inputFormat = codec && codec.includes('mp4') ? 'mp4' : 'webm';
  const publishUrl = buildPublishUrl(deviceId);
  const args = [
    '-loglevel',
    'warning',
    '-fflags',
    '+genpts',
    '-use_wallclock_as_timestamps',
    '1',
    '-i',
    'pipe:0',
    '-an',
    '-c:v',
    'libx264',
    '-preset',
    'veryfast',
    '-tune',
    'zerolatency',
    '-pix_fmt',
    'yuv420p',
    '-f',
    'rtsp',
    '-rtsp_transport',
    'tcp',
    publishUrl,
  ];

  args.unshift(inputFormat, '-f');

  const child = spawn(ffmpegPath, args, {
    windowsHide: true,
    stdio: ['pipe', 'ignore', 'pipe'],
  });

  let stderr = '';
  child.stderr.on('data', (chunk) => {
    const text = chunk.toString();
    stderr += text;
    if (stderr.length > 4000) {
      stderr = stderr.slice(-4000);
    }

    if (text.toLowerCase().includes('error')) {
      const device = devices.get(deviceId);
      if (device) {
        devices.set(deviceId, {
          ...device,
          lastError: text.trim(),
          updatedAt: nowIso(),
        });
      }
    }
  });

  child.on('spawn', () => {
    const device = devices.get(deviceId);
    if (device) {
      devices.set(deviceId, {
        ...device,
        publisherReady: true,
        lastError: '',
        updatedAt: nowIso(),
      });
    }
  });

  child.on('exit', () => {
    const current = publishers.get(deviceId);
    if (current && current.process.pid === child.pid) {
      publishers.delete(deviceId);
    }

    const device = devices.get(deviceId);
    if (device) {
      devices.set(deviceId, {
        ...device,
        ingestConnected: false,
        publisherReady: false,
        updatedAt: nowIso(),
      });
    }
  });

  child.on('error', (error) => {
    const device = devices.get(deviceId);
    if (device) {
      devices.set(deviceId, {
        ...device,
        publisherReady: false,
        lastError: error.message,
        updatedAt: nowIso(),
      });
    }
  });

  const publisher = {
    process: child,
    stdin: child.stdin,
    stderr: () => stderr,
    codec,
  };
  publishers.set(deviceId, publisher);
  return publisher;
}

function parseMeta(raw) {
  try {
    const meta = JSON.parse(raw);
    return {
      deviceId: sanitizeDeviceId(meta.deviceId),
      deviceName: String(meta.deviceName || 'Phone camera').trim(),
      codec: String(meta.codec || 'video/webm;codecs=vp8'),
    };
  } catch (_error) {
    return null;
  }
}

setInterval(() => {
  for (const [deviceId, device] of devices.entries()) {
    if (deriveStatus(device) === 'offline' && (device.ingestConnected || device.publisherReady)) {
      stopPublisher(deviceId);
      devices.set(deviceId, {
        ...device,
        ingestConnected: false,
        publisherReady: false,
        updatedAt: nowIso(),
      });
    }
  }
}, 5000);

wss.on('connection', (socket) => {
  let deviceId = '';

  socket.once('message', (message, isBinary) => {
    if (isBinary) {
      socket.close(1008, 'metadata required first');
      return;
    }

    const meta = parseMeta(message.toString());
    if (!meta || !meta.deviceId) {
      socket.close(1008, 'invalid metadata');
      return;
    }

    deviceId = meta.deviceId;
    const device = upsertDevice(meta, {
      ingestConnected: true,
      publisherReady: false,
      codec: meta.codec,
      lastSeen: nowIso(),
      lastError: '',
    });

    const publisher = ensurePublisher(deviceId, meta.codec);
    socket.send(JSON.stringify({
      type: 'ready',
      rtspUrl: device.rtspUrl,
    }));

    socket.on('message', (chunk, binary) => {
      if (!binary) {
        return;
      }

      const currentPublisher = publishers.get(deviceId);
      if (!currentPublisher || currentPublisher.process.killed) {
        socket.close(1011, 'publisher unavailable');
        return;
      }

      currentPublisher.stdin.write(chunk);

      const current = devices.get(deviceId);
      if (current) {
        devices.set(deviceId, {
          ...current,
          ingestConnected: true,
          lastSeen: nowIso(),
          bytesReceived: (current.bytesReceived || 0) + chunk.length,
          updatedAt: nowIso(),
        });
      }
    });

    socket.on('close', () => {
      stopPublisher(deviceId);
      const current = devices.get(deviceId);
      if (current) {
        devices.set(deviceId, {
          ...current,
          ingestConnected: false,
          publisherReady: false,
          lastSeen: nowIso(),
          updatedAt: nowIso(),
        });
      }
    });

    socket.on('error', () => {
      stopPublisher(deviceId);
    });
  });
});

app.get('/health', (_req, res) => {
  res.json({
    ok: true,
    service: 'camera-body-mvp',
    ffmpegPath,
    websocketPath: '/ws/ingest',
  });
});

app.post('/api/devices/register', (req, res) => {
  const device = upsertDevice(req.body, {
    ingestConnected: false,
    publisherReady: false,
  });
  if (!device) {
    return res.status(400).json({ error: 'deviceId is required' });
  }

  return res.json({ device: serializeDevice(device) });
});

app.post('/api/streams/start', (req, res) => {
  const device = upsertDevice(req.body, {
    ingestConnected: false,
    publisherReady: false,
    lastSeen: nowIso(),
  });
  if (!device) {
    return res.status(400).json({ error: 'deviceId is required' });
  }

  return res.json({
    device: serializeDevice(device),
    ingestUrl: '/ws/ingest',
  });
});

app.post('/api/devices/heartbeat', (req, res) => {
  const device = upsertDevice(req.body, {
    lastSeen: nowIso(),
  });

  if (!device) {
    return res.status(400).json({ error: 'deviceId is required' });
  }

  return res.json({ device: serializeDevice(device) });
});

app.post('/api/streams/stop', (req, res) => {
  const deviceId = sanitizeDeviceId(req.body.deviceId);
  if (!deviceId || !devices.has(deviceId)) {
    return res.status(404).json({ error: 'device not found' });
  }

  stopPublisher(deviceId);
  const device = devices.get(deviceId);
  const next = {
    ...device,
    ingestConnected: false,
    publisherReady: false,
    updatedAt: nowIso(),
    lastSeen: nowIso(),
  };
  devices.set(deviceId, next);

  return res.json({ device: serializeDevice(next) });
});

app.get('/api/streams/:deviceId/debug', (req, res) => {
  const deviceId = sanitizeDeviceId(req.params.deviceId);
  const publisher = publishers.get(deviceId);
  const device = devices.get(deviceId);
  if (!device) {
    return res.status(404).json({ error: 'device not found' });
  }

  return res.json({
    device: serializeDevice(device),
    publisher: publisher
      ? {
          pid: publisher.process.pid,
          killed: publisher.process.killed,
          codec: publisher.codec,
          stderr: publisher.stderr(),
        }
      : null,
  });
});

app.get('/api/streams', (_req, res) => {
  const items = Array.from(devices.values())
    .map(serializeDevice)
    .sort((a, b) => b.lastSeen.localeCompare(a.lastSeen));

  const active = items.filter((item) => item.status === 'streaming');
  return res.json({
    activeCount: active.length,
    devices: items,
  });
});

app.get('/', (_req, res) => {
  res.sendFile(path.join(__dirname, 'public', 'index.html'));
});

app.get('/camera', (_req, res) => {
  res.sendFile(path.join(__dirname, 'public', 'camera.html'));
});

app.get('/streams', (_req, res) => {
  res.sendFile(path.join(__dirname, 'public', 'streams.html'));
});

server.listen(port, () => {
  console.log(`Camera body MVP listening on http://localhost:${port}`);
});
