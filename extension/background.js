// Sends open tabs to the local Rewind app. Nothing leaves this computer.
let installId; // cached promise, so events that arrive together share one id

async function makeId() {
  let {id} = await chrome.storage.local.get('id');
  if (!id) await chrome.storage.local.set({id: id = crypto.randomUUID()});
  return id;
}

async function report() {
  const {token, port = 8737} = await chrome.storage.local.get(['token', 'port']);
  if (!token) return;
  const all = await chrome.tabs.query({});
  const win = await chrome.windows.getLastFocused().catch(() => null);
  const isPrivate = Boolean(win && win.incognito);
  const tabs = isPrivate ? [] : all.filter(t => !t.incognito)
    .map(t => ({url: t.url, title: t.title, active: t.active && t.windowId === win?.id}))
    .sort((a, b) => b.active - a.active);
  const body = {
    tabs,
    private: isPrivate,
    id: await (installId ??= makeId()),
    // false means private windows are invisible to us, so "private" cannot be trusted
    incognito_allowed: await chrome.extension.isAllowedIncognitoAccess(),
    // false when another app or browser is in front; win.focused is the current state
    focused: Boolean(win?.focused),
  };
  fetch(`http://127.0.0.1:${port}/api/tabs`, {method: 'POST',
    headers: {'Content-Type': 'application/json', 'X-Token': token},
    body: JSON.stringify(body)}).catch(() => {});
}
chrome.tabs.onUpdated.addListener(report);
chrome.tabs.onActivated.addListener(report);
chrome.tabs.onRemoved.addListener(report);
chrome.windows.onFocusChanged.addListener(report);
chrome.alarms.create('report', {periodInMinutes: 1});
chrome.alarms.onAlarm.addListener(report);
