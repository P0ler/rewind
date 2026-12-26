// Sends open tabs to the local Rewind app. Nothing leaves this computer.
async function report() {
  const {token, port = 8737} = await chrome.storage.local.get(['token', 'port']);
  if (!token) return;
  const all = await chrome.tabs.query({});
  const win = await chrome.windows.getLastFocused().catch(() => null);
  const isPrivate = Boolean(win && win.incognito);
  const tabs = isPrivate ? [] : all.filter(t => !t.incognito)
    .map(t => ({url: t.url, title: t.title, active: t.active && t.windowId === win?.id}))
    .sort((a, b) => b.active - a.active);
  fetch(`http://127.0.0.1:${port}/api/tabs`, {method: 'POST', headers: {'X-Token': token},
    body: JSON.stringify({tabs, private: isPrivate})}).catch(() => {});
}
chrome.tabs.onUpdated.addListener(report);
chrome.tabs.onActivated.addListener(report);
chrome.tabs.onRemoved.addListener(report);
chrome.windows.onFocusChanged.addListener(report);
chrome.alarms.create('report', {periodInMinutes: 1});
chrome.alarms.onAlarm.addListener(report);
