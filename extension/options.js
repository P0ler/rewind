const box = document.getElementById('token');
chrome.storage.local.get('token').then(v => { box.value = v.token || ''; });
document.getElementById('save').onclick = async () => {
  await chrome.storage.local.set({token: box.value.trim()});
  document.getElementById('done').textContent = 'Saved.';
};
