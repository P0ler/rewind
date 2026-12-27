const box = document.getElementById('token');
const port = document.getElementById('port');
chrome.storage.local.get(['token', 'port']).then(v => { box.value = v.token || ''; port.value = v.port || 8737; });
const usable = n => Number.isInteger(n) && n > 0 && n < 65536 ? n : 8737;
document.getElementById('save').onclick = async () => {
  await chrome.storage.local.set({token: box.value.trim(), port: usable(Number(port.value))});
  port.value = usable(Number(port.value));
  document.getElementById('done').textContent = 'Saved.';
};

chrome.extension.isAllowedIncognitoAccess().then(ok => {
  document.getElementById('warn').hidden = ok;
});
document.getElementById('details').onclick = () =>
  chrome.tabs.create({url: `chrome://extensions/?id=${chrome.runtime.id}`});
