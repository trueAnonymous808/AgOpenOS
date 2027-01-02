// Added to AgOpenWeb's page by AgOpenOS (build/publish-app.sh). Inside the AgOpenOS screen the two say
// to each other which language is chosen, so changing it in one place changes both. Anywhere else, such
// as on a phone, this does nothing. It also tells what AgOpenOS shows under "Before work".
(() => {
  const SYSTEM = 'http://localhost:5180';
  if (parent === window) return;
  let told = '', want = '', tries = 0;
  // When the program gave out this page, as how long ago and as a time: AgOpenOS can tell then whether it is from the start that runs now.
  const answered = performance.getEntriesByType('navigation')[0]?.responseStart || 0;
  parent.postMessage({ given: performance.now() - answered, at: performance.timeOrigin + answered }, SYSTEM);
  // A sign of life: AgOpenOS loads this page again when it stays away.
  setInterval(() => parent.postMessage({ alive: true, ready: ready(), still: still(), drive: drive() }, SYSTEM), 2000);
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
  // How it steers, as this page draws it, for "Why does it weave?": no position is among it. And what is set and learnt.
  let drove = [];
  setInterval(() => {
    if (typeof tick === 'undefined' || !tick || !tick.op || !tick.pose) return;
    const o = tick.op;
    drove.push([performance.now() / 1000, o.autoSteer && !o.moduleNotSteering && !o.executing && !o.contour ? 1 : 0, o.passNumber, tick.crossTrackError, tick.chartSetSteer,
      tick.chartActualSteer, tick.chartPwm, tick.roll, tick.chartImuHeading, tick.chartGpsHeading, tick.pose.speed * 3.6, tick.fix]);
    if (drove.length > 30) drove.shift();
  }, 100);
  function drive() {
    const a = typeof config !== 'undefined' && config && config.autosteer, tool = a && config.tool, looks = drove;
    drove = [];
    return a && config.vehicle ? { looks, tuned: { gain: a.proportionalGain, minPwm: a.minPwm, maxPwm: a.maxPwm, hold: a.steerResponseHold, integral: a.integralGain,
      wheelbase: config.vehicle.wheelbase, offset: a.learntOffset, dead: a.learntDeadTime, rate: a.learntTurnRate, centre: a.learntCentreCm, method: a.steerMethod },
      tool: tool ? { offset: tool.offset, overlap: tool.overlap, turns: !!tool.isReversible } : null } : null;
  }
  // What the driver has just touched "Set it" for: only these, only within the program's own limits, and only from the screen that
  // has control. Then as the "OK" of the program's own window does it: to the steer module, and kept. It is set when the program tells
  // it back: a link that has just broken swallows what is sent. After "until" the driver has been told "no", so it is not done any more.
  // The implement's offset (m) by itself: it belongs to the implement, not to the steer module, and the program lets go of the steering when it changes.
  const IMPLEMENT = 'tool.offset', SETS = { proportionalGain: [1, 200], minPwm: [1, 200], maxPwm: [50, 255], steerResponseHold: [1, 10], integralGain: [0, 1], [IMPLEMENT]: [-25, 25] };
  function set(all, until, done) {
    const names = Object.keys(all), good = n => Object.hasOwn(SETS, n) && Number.isFinite(all[n]) && all[n] >= SETS[n][0] && all[n] <= SETS[n][1];
    if (!iHoldControl || !until || Date.now() > until || !names.length || !names.every(good)) return done(false);
    const implement = names.includes(IMPLEMENT);
    if (implement && (names.length > 1 || !tick || !tick.op || tick.op.autoSteer)) return done(false);
    for (const n of names) transport.send(`config.set|${implement ? n : 'autosteer.' + n}:${all[n]}`);
    transport.send(implement ? 'profile.save' : 'autosteer.sendSave');
    const look = setInterval(() => {
      const a = config && (implement ? config.tool : config.autosteer), there = !!a && names.every(n => Math.abs(a[implement ? 'offset' : n] - all[n]) < 0.001);
      if (there || Date.now() > until + 1500) { clearInterval(look); done(there); }
    }, 50);
  }
  // What the driver told the helper to do ("switch the steering on"). aow-deeds.js (AgOpenAI) does it: only what is on its own list, and
  // "done" is what the program tells back. How everything is now goes to the system's page for the tiles: at once when it changes.
  let deeds = null;
  if (typeof AgronikaDeeds !== 'undefined') {
    // After a silence the program first takes the control from a screen that it has not heard for 1.5 s, and that comes a moment behind its first
    // word: an order in between was refused. It looks every 100 ms. The look below comes every 200 ms and misses only what was too short for that.
    let toast = null, was = '', at = 0, apart = 0;
    const linked = () => { if (connState !== 'connected') apart = performance.now(); return connState === 'connected' && performance.now() - apart > 400; };
    if (typeof showHostToast === 'function') { const show = showHostToast; showHostToast = (msg, stays) => { show(msg, stays); toast = { text: toastMsg, at: performance.now() }; }; }
    deeds = AgronikaDeeds.make({ send: c => transport.send(c), tick: () => tick, config: () => config, flags: () => (scene && scene.flags ? scene.flags.length : null),
      linked, mine: () => iHoldControl, said: () => toast,
      sim: () => statusBar && { on: !!statusBar.simEnabled, speed: statusBar.simSpeedKph || 0, ten: !!statusBar.sim10x },
      view: { get: () => ({ scale: pxPerM, tilt: pitch, steep: MAX_PITCH }), set: v => { pxPerM = v.scale; pitch = v.tilt; } },        // the program keeps both by itself
      bounded: () => !!(scene && scene.boundaries && scene.boundaries.length) });
    setInterval(() => {
      const how = deeds.now(), now = JSON.stringify(how);
      if (now === was && Date.now() - at < 2000) return;
      was = now; at = Date.now(); parent.postMessage({ how }, SYSTEM);
    }, 200);
  }
  // For "What does the box say now?". A roll that was never anything but 0 comes from no tilt sensor.
  let leant = false;
  const box = s => ({ angle: s.actualSteerAngle, roll: (leant ||= !!tick.roll) ? tick.roll : null, pwm: tick.chartPwm, load: s.sensorPercent || null });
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
      ...(tick ? { box: box(s) } : {}), ...(said ? { said, ago: Math.round((performance.now() - saidAt) / 1000) } : {}), ...found() };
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
    if (e.data && e.data.set && typeof e.data.set === 'object') { set(e.data.set, e.data.until, took => parent.postMessage({ set: took, until: e.data.until }, SYSTEM)); return; }
    if (e.data && typeof e.data.act === 'string') {
      const { act, cm, until } = e.data;
      if (deeds) deeds.act(act, { cm, until }).then(came => parent.postMessage({ came, until }, SYSTEM));
      return;
    }
    const code = e.data && e.data.language;
    if (/^[a-z]{2}(-[A-Za-z]{2,4})?$/.test(code)) { want = code; tries = 0; }
  });
})();
