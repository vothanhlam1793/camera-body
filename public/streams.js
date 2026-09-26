const streamsTable = document.getElementById('streamsTable');
const activeBadge = document.getElementById('activeBadge');

function formatDate(value) {
  if (!value) {
    return '-';
  }

  return new Date(value).toLocaleString();
}

function badgeClass(status) {
  if (status === 'streaming') {
    return 'pill pill-green';
  }
  if (status === 'connecting') {
    return 'pill pill-blue';
  }
  if (status === 'registered') {
    return 'pill pill-yellow';
  }
  return 'pill pill-gray';
}

function formatBytes(value) {
  return Intl.NumberFormat().format(value || 0);
}

function renderRows(devices) {
  if (!devices.length) {
    streamsTable.innerHTML = '<tr><td colspan="7" class="empty">No streams registered yet.</td></tr>';
    return;
  }

  streamsTable.innerHTML = devices
    .map(
      (device) => `
        <tr>
          <td>${device.deviceId}</td>
          <td>${device.deviceName}</td>
          <td><span class="${badgeClass(device.status)}">${device.status}</span></td>
          <td><code>${device.rtspUrl}</code></td>
          <td>${formatBytes(device.bytesReceived)}</td>
          <td>${formatDate(device.lastSeen)}</td>
          <td>${device.lastError || '-'}</td>
        </tr>
      `,
    )
    .join('');
}

async function loadStreams() {
  const response = await fetch('/api/streams');
  const data = await response.json();
  activeBadge.textContent = `${data.activeCount} active`;
  renderRows(data.devices);
}

loadStreams().catch(() => {
  streamsTable.innerHTML = '<tr><td colspan="7" class="empty">Failed to load streams.</td></tr>';
});

window.setInterval(() => {
  loadStreams().catch(() => {
    activeBadge.textContent = 'error';
  });
}, 3000);
