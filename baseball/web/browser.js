'use strict';
// ブラウザ版だけの部品。手元のサーバーの代わりに worker.js へ要求を渡し、セーブの出し入れをする
const backend = (() => {
  const worker = new Worker(`worker.js${new URL(document.currentScript.src).search}`, { type: 'module' });
  const wait = new Map();
  let n = 0, unsaved = false, failed = null, state = null;
  const show = () => { if (state) document.getElementById('main').innerHTML = `<p>${state}</p>`; };
  state = '読み込んでいます…(初回は10MBほど取り寄せるため、少し時間がかかります)';
  document.addEventListener('DOMContentLoaded', show);
  worker.onerror = () => fail('このブラウザでは動かせません。新しい版の Chrome・Edge・Firefox・Safari で開いてください');
  function fail(text) {
    failed = new Error(text);
    state = document.createElement('i');
    state.textContent = text;
    state = state.innerHTML;
    show();
    wait.forEach(([, ng]) => ng(failed));
    wait.clear();
  }
  worker.onmessage = ({ data }) => {
    if (data.failed) return fail(data.failed);
    if (data.warn) return toast(data.warn);
    if (data.state) { unsaved = data.state === 'unsaved'; return undefined; }
    const [ok, ng] = wait.get(data.id) ?? [];
    wait.delete(data.id);
    const out = JSON.parse(data.out);
    return out.error ? ng?.(new Error(out.error)) : ok?.(data.data ?? out);
  };
  const call = (ep, params, body, bytes) => new Promise((ok, ng) => {
    if (failed) { ng(failed); return; }
    wait.set(++n, [ok, ng]);
    worker.postMessage({ id: n, ep, params, body, bytes }, bytes ? [bytes] : []);
  });
  addEventListener('beforeunload', (e) => { if (unsaved) e.preventDefault(); });

  return {
    call,
    async download(file) {
      const a = document.createElement('a');
      a.href = URL.createObjectURL(new Blob([await call('export', { file })], { type: 'application/octet-stream' }));
      a.download = file;
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 60000);
    },
    async upload(file) {
      await call('accept', null, { tmp: 'upload.tmp', name: file.name.replace(/\.db$/i, '') }, await file.arrayBuffer());
    },
    remove: (file) => call('delete', null, { file }),
    // ブラウザが空き容量を作るためにセーブを消さないよう頼む(断られても動く)
    keep: () => navigator.storage?.persist?.(),
  };
})();
