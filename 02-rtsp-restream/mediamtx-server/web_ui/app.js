// CyberCity Restream Web UI - app.js

const API_BASE = window.location.origin;

// Load cameras online
async function loadCameras() {
    const listEl = document.getElementById('cameras-list');
    const errorEl = document.getElementById('cameras-error');
    listEl.innerHTML = 'Dang tai...';
    errorEl.innerHTML = '';

    try {
        const resp = await fetch(`${API_BASE}/cameras`);
        const data = await resp.json();

        if (!data.cameras || data.cameras.length === 0) {
            listEl.innerHTML = '<div>Khong co camera online.</div>';
            return;
        }

        // Lay danh sach streams dang chay de kiem tra trang thai
        const streamsResp = await fetch(`${API_BASE}/streams`);
        const streamsData = await streamsResp.json();
        const activeCodes = new Set(streamsData.streams.map(s => s.device_code));

        listEl.innerHTML = data.cameras.map(c => {
            const isActive = activeCodes.has(c.code);
            return `
                <div class="camera-card ${isActive ? 'active' : ''}">
                    <div class="camera-code">${c.code}</div>
                    <div class="camera-name">${c.name}</div>
                    <div class="camera-ip">${c.ip}</div>
                    ${isActive ? '<div class="status active">Dang restream</div>' : ''}
                    <button class="${isActive ? 'btn-stop' : 'btn-start'}"
                            onclick="${isActive ? `stopStream('${c.code}')` : `startStream('${c.code}')`}">
                        ${isActive ? 'Stop' : 'Start Restream'}
                    </button>
                </div>
            `;
        }).join('');
    } catch (e) {
        errorEl.innerHTML = `<div class="error">Loi tai du lieu: ${e.message}</div>`;
    }
}

// Load streams dang chay
async function loadStreams() {
    const listEl = document.getElementById('streams-list');
    const errorEl = document.getElementById('streams-error');
    listEl.innerHTML = 'Dang tai...';
    errorEl.innerHTML = '';

    try {
        const resp = await fetch(`${API_BASE}/streams`);
        const data = await resp.json();

        if (!data.streams || data.streams.length === 0) {
            listEl.innerHTML = '<div>Chua co stream nao dang chay.</div>';
            return;
        }

        listEl.innerHTML = data.streams.map(s => {
            const uptimeMin = Math.floor(s.uptime_seconds / 60);
            const uptimeSec = s.uptime_seconds % 60;
            return `
                <div class="camera-card active">
                    <div class="camera-code">${s.device_code}</div>
                    <div class="stream-url">${s.rtsp_url}</div>
                    <div class="uptime">Uptime: ${uptimeMin}m ${uptimeSec}s</div>
                    <button class="btn-stop" onclick="stopStream('${s.device_code}')">Stop</button>
                </div>
            `;
        }).join('');
    } catch (e) {
        errorEl.innerHTML = `<div class="error">Loi tai du lieu: ${e.message}</div>`;
    }
}

// Start restream
async function startStream(deviceCode) {
    try {
        const resp = await fetch(`${API_BASE}/streams/${deviceCode}`, {
            method: 'POST'
        });
        const data = await resp.json();

        if (data.error) {
            alert(`Loi: ${data.error}`);
        } else {
            alert(`Da bat dau restream!\nRTSP URL: ${data.rtsp_url}`);
            loadCameras();
            loadStreams();
        }
    } catch (e) {
        alert(`Loi: ${e.message}`);
    }
}

// Stop restream
async function stopStream(deviceCode) {
    if (!confirm(`Dung restream cho ${deviceCode}?`)) return;

    try {
        const resp = await fetch(`${API_BASE}/streams/${deviceCode}`, {
            method: 'DELETE'
        });
        const data = await resp.json();

        if (data.error) {
            alert(`Loi: ${data.error}`);
        } else {
            alert(`Da dung restream ${deviceCode}`);
            loadCameras();
            loadStreams();
        }
    } catch (e) {
        alert(`Loi: ${e.message}`);
    }
}

// Load initial data
loadCameras();
loadStreams();

// Auto refresh every 30s
setInterval(() => {
    loadCameras();
    loadStreams();
}, 30000);
