// Sends open tabs to the local Rewind app. Nothing leaves this computer.
let installId; // cached promise, so events that arrive together share one id
let sending; // the report loop, while one is running
let stale = false;

async function makeId() {
  let {id} = await chrome.storage.local.get('id');
  if (!id) await chrome.storage.local.set({id: id = crypto.randomUUID()});
  return id;
}

// One report at a time: an older snapshot that arrived late could otherwise
// overwrite a newer "private" one. Events during a send cause one more send.
function report() {
  stale = true;
  sending ??= (async () => {
    while (stale) {
      stale = false;
      await send().catch(() => {}); // app not running, or a window just closed
    }
    sending = undefined;
  })();
  return sending;
}

async function send() {
  const {token, port = 8737} = await chrome.storage.local.get(['token', 'port']);
  if (!token) return;
  const all = await chrome.tabs.query({});
  const win = await chrome.windows.getLastFocused().catch(() => null);
  // Any private window that is not minimized may be on screen next to this one.
  const windows = await chrome.windows.getAll().catch(() => []);
  const isPrivate = windows.some(w => w.incognito && w.state !== 'minimized');
  // Filtered and capped here too, so long data: URLs cannot exceed the app's size limit.
  const tabs = isPrivate ? [] : all.filter(t => !t.incognito && /^https?:/i.test(t.url))
    .map(t => ({url: t.url, title: t.title, active: t.active && t.windowId === win?.id}))
    .sort((a, b) => b.active - a.active)
    .slice(0, 40);
  const body = {
    tabs,
    private: isPrivate,
    id: await (installId ??= makeId()),
    // false means private windows are invisible to us, so "private" cannot be trusted
    incognito_allowed: await chrome.extension.isAllowedIncognitoAccess(),
    // false when another app or browser is in front; win.focused is the current state
    focused: Boolean(win?.focused),
  };
  await fetch(`http://127.0.0.1:${port}/api/tabs`, {method: 'POST',
    headers: {'Content-Type': 'application/json', 'X-Token': token},
    body: JSON.stringify(body),
    signal: AbortSignal.timeout(5000)}); // a hung request must not block later reports
}

// Listeners are registered at the top level so they can wake the service worker.
chrome.tabs.onUpdated.addListener(report);
chrome.tabs.onActivated.addListener(report);
chrome.tabs.onRemoved.addListener(report);
chrome.windows.onFocusChanged.addListener(report);
chrome.runtime.onStartup.addListener(report);
chrome.runtime.onInstalled.addListener(report);
chrome.storage.onChanged.addListener(changes => {
  if (changes.token || changes.port) report(); // just saved on the options page
});
chrome.alarms.onAlarm.addListener(report);
// Alarms may be cleared on browser restart. Creating one that exists would reset its timer.
chrome.alarms.get('report').then(alarm => {
  if (!alarm) chrome.alarms.create('report', {periodInMinutes: 1});
});
