// Added to AgOpenWeb's page by AgOpenOS (build/publish-app.sh). Inside the AgOpenOS screen the two say
// to each other which language is chosen, so changing it in one place changes both. Anywhere else, such
// as on a phone, this does nothing.
(() => {
  const SYSTEM = 'http://localhost:5180';
  if (parent === window) return;
  let told = '';
  // A sign of life: AgOpenOS loads this page again when it stays away.
  setInterval(() => parent.postMessage({ alive: true }, SYSTEM), 2000);
  setInterval(() => {
    const now = appInfo && appInfo.currentLanguage;     // what the host says, not what the page started with
    if (!now || now === told) return;
    told = now;
    parent.postMessage({ language: now }, SYSTEM);
  }, 300);
  addEventListener('message', e => {
    if (e.origin !== SYSTEM || e.source !== parent) return;
    const code = e.data && e.data.language;
    if (/^[a-z]{2}(-[A-Za-z]{2,4})?$/.test(code)) transport.send('app.setLanguage|' + code);
  });
})();
