// Added to AgOpenWeb's page by AgOpenOS (build/publish-app.sh). Inside the AgOpenOS screen the two say
// to each other which language is chosen, so changing it in one place changes both. Anywhere else, such
// as on a phone, this does nothing. It also tells what AgOpenOS shows under "Before work".
(() => {
  const SYSTEM = 'http://localhost:5180';
  if (parent === window) return;
  let told = '', want = '', tries = 0;
  // A sign of life: AgOpenOS loads this page again when it stays away.
  setInterval(() => parent.postMessage({ alive: true, ready: ready(), still: still() }, SYSTEM), 2000);
  // Standing still for long, with nobody at the screen: on its battery the machine makes the screen darker.
  const still = () => typeof connState !== 'undefined' && connState === 'connected' && typeof lastTick !== 'undefined' && !!lastTick && Math.abs(lastTick.speed) < 0.1;
  for (const type of ['pointerdown', 'keydown']) addEventListener(type, () => parent.postMessage({ touched: true }, SYSTEM), { capture: true, passive: true });
  // The map is not drawn while the system's page covers it. All else goes on, the link to the program above all.
  let covered = false;
  if (typeof renderSkia === 'function') { const draw = renderSkia; renderSkia = (canvas, rp) => { if (!covered) draw(canvas, rp); }; }
  // Why the program last ended or refused steering, in English as it has it: "Why does it not steer?" is answered from it.
  // Switched on again, that is over.
  let said = '', saidAt = 0, steered = false;
  setInterval(() => {
    const on = !!(typeof tick !== 'undefined' && tick && tick.op && tick.op.autoSteer);
    if (on && !steered) said = '';
    steered = on;
  }, 200);
  if (typeof hostText === 'function') { const words = hostText; hostText = msg => {
    if (typeof msg === 'string' && msg.length < 300 && /^(AutoSteer (off:|disengaged (-|for)|not available -|is off)|Guidance stopped|Steer module stopped)/.test(msg)) { said = msg; saidAt = performance.now(); }
    return words(msg); }; }
  // What the program found out about the tractor and changed in its steering by itself: the "?" tells it. No names of implements,
  // and only the newest changes.
  function found() {
    const a = typeof config !== 'undefined' && config && config.autosteer;
    return a ? { tune: !!a.autoTune, held: a.tuneHeld || '', checks: a.tractorChecks || '', inches: !isMetric(),
      tuned: (a.tuneLog || '').split('\n').filter(l => !l.includes('\tImplement:')).slice(0, 20).join('\n') } : {};
  }
  // From AgOpenWeb's own state; null when this page has no link to the program at the moment.
  function ready() {
    if (typeof statusBar === 'undefined' || !statusBar || typeof connState === 'undefined' || connState !== 'connected') return null;
    const s = statusBar, modules = {};
    if (s.autoSteerConf) modules.steer = !!s.autoSteerOk;
    if (s.machineConf) modules.machine = !!s.machineOk;
    if (s.imuConf) modules.imu = !!s.imuOk;
    return { sim: !!s.simEnabled, lost: !!s.gpsLost, fix: s.fixQuality, text: s.fixText, sats: s.sats, modules,
      ntrip: !!s.ntripEnabled, data: s.ntripSession ? s.ntripSession.state === 3 : !!s.ntripConnected,
      operator: iHoldControl, ...(tick && tick.op ? { steer: !!tick.op.autoSteer, idle: !!(tick.op.autoSteer && tick.op.moduleNotSteering), line: !!tick.op.autoSteerAvail } : {}),
      ...(said ? { said, ago: Math.round((performance.now() - saidAt) / 1000) } : {}), ...found() };
  }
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
  // The stick belongs to the system here, where the program does not see it: its buttons open the system's page.
  for (const type of ['pointerdown', 'click']) document.addEventListener(type, e => {
    if (!e.target.closest || !e.target.closest('.stk-open')) return;
    e.preventDefault(); e.stopPropagation();
    if (type === 'click') parent.postMessage({ open: 'usb' }, SYSTEM);
  }, true);
  // There is no second window here either: the system shows a link, or a code for a phone to open it.
  window.open = url => { parent.postMessage({ link: new URL(url, location.href).href }, SYSTEM); return null; };
  document.addEventListener('click', e => {
    const a = e.target.closest && e.target.closest('a[target=_blank][href]');
    if (a) { e.preventDefault(); window.open(a.href); }
  }, true);
  addEventListener('message', e => {
    if (e.origin !== SYSTEM || e.source !== parent) return;
    if (e.data && typeof e.data.covered === 'boolean') { covered = e.data.covered; return; }
    const code = e.data && e.data.language;
    if (/^[a-z]{2}(-[A-Za-z]{2,4})?$/.test(code)) { want = code; tries = 0; }
  });
})();
