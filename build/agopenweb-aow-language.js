// Added to AgOpenWeb's page by AgOpenOS (build/publish-app.sh). Inside the AgOpenOS screen the two say
// to each other which language is chosen, so changing it in one place changes both. Anywhere else, such
// as on a phone, this does nothing.
(() => {
  const SYSTEM = 'http://localhost:5180';
  if (parent === window) return;
  let told = '', want = '', tries = 0;
  // A sign of life: AgOpenOS loads this page again when it stays away.
  setInterval(() => parent.postMessage({ alive: true }, SYSTEM), 2000);
  setInterval(() => {
    const now = appInfo && appInfo.currentLanguage;     // what the host says, not what the page started with
    if (!now) return;
    // The host takes nothing from a page it has just lost for a moment, so a wish is repeated until it
    // holds. A language chosen in the program meanwhile ends it.
    if (want && (now === want || told && now !== told || tries >= 200)) want = '';
    if (want && tries++ % 5 === 0) transport.send('app.setLanguage|' + want);
    if (now === told) return;
    told = now;
    parent.postMessage({ language: now }, SYSTEM);
  }, 300);
  addEventListener('message', e => {
    if (e.origin !== SYSTEM || e.source !== parent) return;
    const code = e.data && e.data.language;
    if (/^[a-z]{2}(-[A-Za-z]{2,4})?$/.test(code)) { want = code; tries = 0; }
  });
})();
