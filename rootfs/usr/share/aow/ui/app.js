'use strict';
/* The page around the guidance program: the strip, the System tab, the installer. */
const TOKEN = new URLSearchParams(location.search).get('k') || '';
const PROGRAM = 'http://localhost:5174/';
const $ = id => document.getElementById(id);
let state = null, lang = 'en', pane = '', trying = false, frame = null, frameApp = '', programLang = '', choosing = '';

/* A number, name or unit inside right-to-left text keeps its own order. */
const own = s => RTL.includes(lang) ? '\u2068' + s + '\u2069' : String(s);
const joined = parts => parts.filter(Boolean).map(own).join(' · ');

function t(key, values) {
  let s = (STR[lang] && STR[lang][key]) || STR.en[key] || key;
  for (const k in values) s = s.replace('{' + k + '}', () => own(values[k]));      // a function: a name may have a $ in it
  return s;
}
const errText = e => t('err-' + (STR.en['err-' + e] ? e : 'internal'));

/* h('div.row', {onclick}, child, 'text'): text always goes in as text, never as markup. */
function h(tag, attrs, ...kids) {
  const [name, ...classes] = tag.split('.');
  const el = document.createElement(name);
  if (classes.length) el.className = classes.join(' ');
  if (name === 'button') el.type = 'button';
  for (const k in attrs || {}) {
    if (k.startsWith('on')) el.addEventListener(k.slice(2), attrs[k]);
    else if (k in el) el[k] = attrs[k];
    else el.setAttribute(k, attrs[k]);
  }
  el.append(...kids.flat().filter(k => k !== null && k !== undefined && k !== false));
  return el;
}

async function api(path, body) {
  let r;
  try {
    r = await fetch('/api/' + path, body === undefined ? { headers: { 'X-AOW-Token': TOKEN } }
      : { method: 'POST', headers: { 'X-AOW-Token': TOKEN, 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  } catch { throw 'offline'; }
  const data = await r.json().catch(() => ({}));
  // What the owner has locked is done once the PIN is there.
  if (!r.ok && data.error === 'locked' && await unlock()) return api(path, body);
  if (!r.ok) throw data.error || 'internal';
  return data;
}
const sleep = ms => new Promise(r => setTimeout(r, ms));

/* Start a job of the root helper and follow it to its end. */
async function job(name, args, progress) {
  await api('job/' + name, args || {});
  for (;;) {
    await sleep(700);
    let s;
    try { s = await api('job/' + name); } catch (e) { if (e === 'offline') continue; throw e; }
    if (s.state === 'done') return s.result || {};
    if (s.state === 'failed') throw s.error || 'internal';
    if (progress) progress(s.step, s.progress || 0);
  }
}

/* ---- dialogs */
function dialog(...content) { $('dialog').className = ''; $('dialog').replaceChildren(...content); $('dialog').scrollTop = 0; $('cover').hidden = false; }
function closeDialog() { $('cover').hidden = true; $('dialog').replaceChildren(); osk.close(); }
function message(text, bad) {
  dialog(h('div.note' + (bad ? '.bad' : '.good'), null, text), h('div.btns', null, h('button.btn.main', { onclick: closeDialog }, t('ok'))));
}
function confirmDialog(title, text, label, danger, then) {
  dialog(h('h1', null, title), h('p', null, text), h('div.btns', null,
    h('button.btn', { onclick: closeDialog }, t('cancel')),
    h('button.btn.' + (danger ? 'danger' : 'main'), { onclick: () => { closeDialog(); then(); } }, label)));
}
function working(text) {
  const bar = h('i'), label = h('p', null, text || t('working'));
  dialog(label, h('div.bar', null, bar));
  return (step, f) => { bar.style.width = Math.round(f * 100) + '%'; if (step) label.textContent = step; };
}
/* Run something with a working box; its text result, if any, is shown at the end. */
async function busy(text, fn) {
  const bar = working(text);
  try { const done = await fn(bar); if (done) message(done); else closeDialog(); }
  catch (e) { message(errText(e), true); }
}

/* ---- the PIN. It has a layer of its own: the box below it may be in the middle of a job. */
let asking = null;
function pinPad(title, check) {
  return new Promise(done => {
    let pin = '';
    const dots = h('b'), note = h('p.hint', null, '\u00a0'), end = v => { $('pin').hidden = true; $('pin').replaceChildren(); removeEventListener('keydown', typed, true); done(v); };
    const draw = () => { dots.textContent = '•'.repeat(pin.length); ok.disabled = pin.length < 4; };
    const press = c => { pin = c === '⌫' ? pin.slice(0, -1) : (pin + c).slice(0, 8); draw(); };
    const go = async () => {
      if (pin.length < 4) return;
      ok.disabled = true;
      try { if (check) await check(pin); end(pin); } catch (e) { note.textContent = errText(e); pin = ''; draw(); }
    };
    const typed = e => { e.preventDefault(); e.stopPropagation(); if (/^[0-9]$/.test(e.key)) press(e.key); else if (e.key === 'Backspace') press('⌫'); else if (e.key === 'Enter') go(); else if (e.key === 'Escape') end(null); };
    const key = c => h('button.btn', { onclick: () => press(c) }, c), ok = h('button.btn.main.small', { onclick: go }, t('ok'));
    $('pin').replaceChildren(h('div', null, h('p', null, title), dots, note, h('div.keys', { dir: 'ltr' }, [...'123456789'].map(key), key('⌫'), key('0'), ok), h('div.keys', { style: 'grid-template-columns:1fr' }, h('button.btn.small', { onclick: () => end(null) }, t('cancel')))));
    $('pin').hidden = false; addEventListener('keydown', typed, true); draw();
  });
}
/* Two that ask at the same time get the same answer. */
const unlock = () => asking ||= pinPad(t('pi-ask'), pin => api('unlock', { pin })).then(p => p !== null).finally(() => { asking = null; });

/* ---- on-screen keyboard: there is no other one on this machine */
const osk = (() => {
  const box = $('osk');
  const ROWS = { abc: ['1234567890', 'qwertyuiop', 'asdfghjkl', 'zxcvbnm'], sym: ['1234567890', '!@#$%^&*()', '-_=+[]{}\\|', ';:\'",.<>/?`~'], num: ['123', '456', '789', '.0'] };
  let field = null, before = '', shift = 0, shiftAt = 0, sym = false;     // shift: 1 for one letter, 2 (tapped twice) until it is tapped again
  function type(c) {
    const a = field.selectionStart, b = field.selectionEnd;
    if (c === null) field.setRangeText('', a === b ? Math.max(0, a - 1) : a, b, 'end');
    else field.setRangeText(c, a, b, 'end');
    field.dispatchEvent(new Event('input', { bubbles: true }));
    if (shift === 1) { shift = 0; draw(); }
  }
  /* at: a key that takes the keyboard away waits for the click, or that one would press what lies under it. */
  const key = (label, act, cls, at = 'pointerdown') => h('button' + (cls || ''), { onpointerdown: e => { e.preventDefault(); if (at === 'pointerdown') act(); }, onclick: () => { if (at === 'click') act(); } }, label);
  function draw() {
    const num = field.dataset.kind === 'num';
    const rows = ROWS[num ? 'num' : sym ? 'sym' : 'abc'].map(r => h('div', null, [...r].map(c => {
      const k = shift ? c.toUpperCase() : c; return key(k, () => type(k));
    })));
    const back = key('⌫', () => type(null), '.wide'), ok = key(t('ok'), () => { const f = field; close(); f.dispatchEvent(new Event('enter')); }, '.wide.ok', 'click');
    if (num) rows[3].append(key('⌫', () => type(null))), rows.push(h('div', null, ok));
    else {
      if (!sym) rows[3].prepend(key(shift === 2 ? '⇪' : '⇧', () => { const twice = Date.now() - shiftAt < 400; shift = shift === 1 && twice ? 2 : shift ? 0 : 1; shiftAt = Date.now(); draw(); }, ['.wide', '.wide.on', '.wide.on.lock'][shift]));
      rows[3].append(back);
      rows.push(h('div', null, key(sym ? 'abc' : '#+=', () => { sym = !sym; draw(); }, '.wide'), key(' ', () => type(' '), '.space'), key('-', () => type('-')), key('.', () => type('.')), ok));
    }
    box.replaceChildren(...rows);
  }
  function close() { box.hidden = true; if (field) { const f = field; field = null; f.blur(); } }
  document.addEventListener('focusin', e => {
    if (!e.target.matches('input[type=text],input[type=password]')) return;
    field = e.target; before = field.value; shift = 0; sym = false; draw(); box.hidden = false;
    $('pane').style.paddingBottom = box.offsetHeight + 40 + 'px';
    field.scrollIntoView({ block: 'center' });
  });
  document.addEventListener('focusout', e => {
    // The browser says "change" only for what a real keyboard has typed.
    if (e.target === field && field.value !== before) { before = field.value; field.dispatchEvent(new Event('change')); }
  });
  document.addEventListener('focusout', () => setTimeout(() => {
    if (!document.activeElement || !document.activeElement.matches('input[type=text],input[type=password]')) { box.hidden = true; field = null; $('pane').style.paddingBottom = ''; }
  }, 50));
  return { close };
})();

/* ---- the strip and the program's frame */
function show(what) {
  const sys = what === 'system';
  if (helper && !$('aoa-panel').hidden) helper.close();
  closeBook();
  $('system').hidden = !sys;
  $('tab-system').classList.toggle('on', sys); $('tab-program').classList.toggle('on', !sys);
  tellCovered();
  if (sys) openPane(pane || 'ready'); else { osk.close(); pane = pane.split('!')[0]; if (frame) frame.focus(); }
}
function strip() {
  const s = state, w = s.wifi;
  const wifi = $('st-wifi'); wifi.className = 'st' + (w ? (w.waits ? '' : ' good') + ' s' + (w.signal > 65 ? 3 : w.signal > 35 ? 2 : 1) : '');
  $('st-wired').className = 'st' + (s.wired ? ' good' : '');
  const b = $('st-battery'); b.hidden = !s.battery;
  if (s.battery) {
    const { percent, charging } = s.battery;
    b.lastChild.textContent = percent + '%'; b.classList.toggle('low', percent < 20 && !charging); b.classList.toggle('plug', charging);
    b.querySelector('.full').setAttribute('width', Math.max(1.5, 22 * percent / 100));      // of the 22 there are inside
  }
  $('st-remote').hidden = !s.remote;
  $('st-stick').hidden = !s.stick.busy;
  if (s.ask && !helper && !fetching) helpful();
  const warn = $('st-warn');
  warn.hidden = !(s.dataFailed || s.live || s.warn.length || s.power || fell());
  warn.className = 'st' + (s.dataFailed || s.warn.length || s.power || fell() ? ' bad' : '') + (s.power ? ' count' : '');
  warn.textContent = s.power ? '⏻ ' + minutes(s.power.left) : '!';
  for (const d of document.querySelectorAll('.dot')) d.hidden = !(d.dataset.of ? s[d.dataset.of] : s.newer || s.better);
}
/* The "?" (AgOpenAI), where the image has it. Its files come after the map is there: the start does not wait for them.
   It lies over the map without covering it: what it explains goes on being seen. */
let helper = null, fetching = false;
/* What the driver agreed to with her: 'name', the microphone may stay open for her name. Her panel asks for it; System > Agronika shows and changes it, too. */
const agreed = (what = 'speech') => ({ yes: true, no: false })[localStorage.getItem('aoa-' + what)] ?? null;
const agree = (yes, what = 'speech') => localStorage.setItem('aoa-' + what, yes ? 'yes' : 'no');
function helpful() {
  if (!state.app) return;
  fetching = true;
  const style = h('link', { rel: 'stylesheet', href: '/ui/ask.css' }), drive = h('script', { src: '/ui/drive.js' }), code = h('script', { src: '/ui/ask.js' });
  drive.async = code.async = false;       // in this order; without the first it only can not say how it steers
  code.onerror = () => { style.remove(); drive.remove(); code.remove(); setTimeout(() => { fetching = false; }, 60000); };
  code.onload = () => {
    helper = AgOpenAI.mount({
      box: document.querySelector('main'), button: $('st-ask'), call: r => api('ask', r), lang: () => lang, rtl: () => RTL.includes(lang),
      state: () => ({ app: !!state.app, ...(performance.now() - heard < 8000 ? told : null) }),
      page: name => { if (name === 'program') return show('program'); pane = (PANES[name] && there(name)) ? name : 'ready'; show('system'); },
      tuned: () => tuned, tool: () => tool, apply, act, now, may: agreed, allow: agree,
    });
    $('st-ask').hidden = false;
  };
  document.head.append(style, drive, code);
}
/* How it steers, for "Why does it weave?": what the program's page gathered in the last two seconds. It stays on this page. */
const DROVE = ['t', 'engaged', 'line', 'xte', 'asked', 'actual', 'pwm', 'roll', 'imu', 'gps', 'speed', 'fix'];
let tuned = {}, tool = null, setting = null;        // tool: what is set for the implement, for "There is a gap between two passes"
function driven(d) {
  if (!d || !Array.isArray(d.looks)) return;
  tuned = d.tuned || {}; tool = d.tool || null;
  if (helper) for (const s of d.looks) helper.drive(Object.fromEntries(DROVE.map((n, i) => [n, s[i]])));
}
/* The driver touched "Set it". The program's page says whether the program has it. When it stood still, it may begin for two seconds
   and look for one and a half more: only then is "no" the truth. */
const apply = all => new Promise((yes, no) => {
  if (!frame || !told || !told.operator || setting) return no('no control');
  const until = Date.now() + 2000;        // and which of the driver's touches an answer belongs to
  setting = (took, of) => { if (of !== until) return; setting = null; clearTimeout(late); took ? yes() : no('refused'); };
  const late = setTimeout(() => setting && setting(false, until), 4000);
  frame.contentWindow.postMessage({ set: all, until }, new URL(PROGRAM).origin);
});
/* The driver told the helper to do something in the program. The program's page does it and says what came of it, a turn at the headland
   after four seconds at most. how: how everything is there now; an older program does not tell it, and can not be told anything. */
let how = null, howAt = -Infinity;
const acting = new Map();       // the orders under way, by their .until: the answer brings it back. Whether one may go beside another the program's page decides
const now = () => (performance.now() - howAt < 5000 ? how : null);
const act = (id, { cm, until }) => new Promise(yes => {
  // Without data from the program for a moment "how" is empty, but its page is there and waits as long as the order may.
  if (!frame || performance.now() - howAt > 5000) return yes({ done: false, why: 'link' });
  while (acting.has(until)) until++;
  const ends = came => { acting.delete(until); clearTimeout(late); yes(came); }, late = setTimeout(() => ends({ done: false, why: 'link' }), 7000);
  acting.set(until, ends);
  frame.contentWindow.postMessage({ act: id, cm, until }, new URL(PROGRAM).origin);
});
const minutes = s => Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0');
/* The machine's power is gone: the root part counts down (watch.py), this only shows it. In the last
   minute it asks by itself. */
let powerAsked = false, powerTick = 0;
function powerGone() {
  const p = state.power;
  if (!p) { if (powerTick) { clearInterval(powerTick); powerTick = 0; closeDialog(); } powerAsked = false; return; }
  if (p.left <= 60 && !powerAsked) powerQuestion();
}
function powerQuestion() {
  const text = h('p'), draw = () => { if (!state.power || !text.isConnected && powerTick) { clearInterval(powerTick); powerTick = 0; return; } text.textContent = t('po-text', { time: minutes(state.power.left) }); };
  powerAsked = true; clearInterval(powerTick); powerTick = 0;
  dialog(h('h1', null, t('po-title')), text, h('div.btns', null,
    h('button.btn', { onclick: () => power('off') }, t('pw-off')),
    h('button.btn.main', { onclick: async () => { try { await api('stay-on', {}); state.power = null; closeDialog(); strip(); } catch (e) { message(errText(e), true); } } }, t('po-stay'))));
  draw(); powerTick = setInterval(draw, 1000);
}
function clock() {
  if (!state) return;
  // The browser keeps the zone it was started with; the setting may be newer.
  try { $('st-clock').textContent = new Date().toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit', timeZone: state.settings.timezone }); } catch { /* unknown zone */ }
}
function newFrame() {
  if (frame) frame.remove();
  programLang = ''; seen = {}; beats = false; told = null; how = null; given = -Infinity; heard = performance.now();
  frame = h('iframe', { allow: 'autoplay' });
  frame.setAttribute('sandbox', 'allow-scripts allow-same-origin allow-forms');
  frame.src = PROGRAM;
  $('program').append(frame);
  if ($('system').hidden) frame.focus();
}
function program() {
  const wait = $('waiting');
  if (!state.app) {
    $('waiting-text').textContent = t(frame ? 'restarting' : 'starting');
    wait.hidden = false;
    return;
  }
  // A new start of the program may be a new version: load its page again, unless it is from that start already.
  if (!frame || (state.appId && frameApp && state.appId !== frameApp && !(performance.now() - given < state.appAge * 1000))) {
    again = 0; newFrame();
  }
  if (state.appId) frameApp = state.appId;
  wait.hidden = true;
}
/* The program's page says that it is alive (build/agopenweb-aow-language.js). When that stays away, or
   nothing ever came, its frame is loaded again. An older program that does not know this only speaks
   once, about its language, and is then left alone. */
let heard = 0, beats = false, again = 0, told = null, links = '', given = -Infinity;        // given: when the program gave out the page in the frame
async function tellLinks() {
  const now = JSON.stringify(linksOf(told));
  if (now === links) return;
  links = now;
  try { await api('links', JSON.parse(now)); } catch { links = ''; }
}
function frameAlive() {
  if (!frame || !state.app) { heard = performance.now(); return; }
  if (performance.now() - heard < (beats ? 25000 : 45000) || !beats && (programLang || again >= 2)) return;
  again++; newFrame();
}
/* One language for the program and the system. The program's page tells its language when it is loaded
   and when it changes (build/agopenweb-aow-language.js). When it has just loaded, the system's choice
   counts; after that, a change in the program is taken over here. */
/* Make and tool as the program draws this machine; it goes to the machines we work with. */
let drawn = '';
function tellLook() { if (team && drawn && team.look !== drawn && 'look' in team) teamDo('set', { look: drawn }).catch(() => { /* asked again at the next poll */ }); }
function tellProgram(l) { if (frame && programLang) frame.contentWindow.postMessage({ language: l }, new URL(PROGRAM).origin); }
addEventListener('message', async e => {
  if (!frame || e.source !== frame.contentWindow || e.origin !== new URL(PROGRAM).origin) return;
  heard = performance.now();
  if (e.data && e.data.seen && typeof e.data.seen === 'object') { seen = e.data.seen; return; }
  if (e.data && typeof e.data.look === 'string') { drawn = e.data.look; tellLook(); return; }
  if (e.data && typeof e.data.link === 'string') return openLink(e.data.link);
  if (e.data && e.data.open === 'usb') { pane = 'usb'; show('system'); return; }
  if (e.data && e.data.alive) { beats = true; again = 0; told = e.data.ready && typeof e.data.ready === 'object' ? e.data.ready : null; tellLinks(); tellCovered(); driven(e.data.drive); if (!e.data.still) awake(); }
  if (e.data && typeof e.data.given === 'number') { given = Math.min(performance.now() - e.data.given, e.data.at - performance.timeOrigin); return; }       // a message that was long on its way makes no page younger
  if (e.data && typeof e.data.set === 'boolean') { if (setting) setting(e.data.set, e.data.until); return; }
  if (e.data && 'how' in e.data) { how = e.data.how; howAt = performance.now(); return; }
  if (e.data && e.data.came && typeof e.data.came === 'object') { acting.get(e.data.until)?.(e.data.came); return; }
  if (e.data && e.data.touched) return awake();
  const l = e.data && e.data.language, loaded = !programLang;
  if (typeof l !== 'string' || !l) return;
  programLang = l;
  if (loaded && l !== state.settings.language) return tellProgram(state.settings.language);
  while (programLang === l && state.settings.language !== l) {
    try { await job('settings', { language: l }); state.settings.language = l; await language(l); }
    catch { await sleep(5000); }      // another job is running
  }
});
async function language(l) {
  if (!LANGS[l]) l = 'en';
  if (!STR[l]) {
    try { const r = await fetch('/ui/lang-' + l.toLowerCase() + '.json'); if (!r.ok) throw 0; STR[l] = await r.json(); }
    catch { l = 'en'; }     // the next look at the state tries again
  }
  if (helper && l !== lang) helper.close();       // it is in the old one
  lang = l;
  document.documentElement.lang = lang;
  for (const id of ['program', 'system', 'install', 'dialog']) $(id).dir = RTL.includes(lang) ? 'rtl' : 'ltr';
  for (const el of document.querySelectorAll('[data-t]')) el.textContent = t(el.dataset.t);
}
/* The button shows the language in use; it opens the list, every language under its own name. */
const languageButton = act => h('button.btn.lang', { onclick: () => {
  dialog(h('h1', null, t('language')), h('div.langs', null, Object.entries(LANGS).map(([code, name]) =>
    h('button.btn' + (code === lang ? '.main' : ''), { lang: code, dir: 'auto', onclick: () => { closeDialog(); if (code !== lang) act(code); } }, name))),
  h('div.btns', null, h('button.btn', { onclick: closeDialog }, t('cancel'))));
  $('dialog').className = 'wide'; $('dialog').querySelector('.main').focus();      // for the keyboard
} }, globe(), LANGS[lang]);
function globe() {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg'), path = document.createElementNS(svg.namespaceURI, 'path');
  svg.setAttribute('viewBox', '0 0 24 24'); path.setAttribute('d', 'M12 3a9 9 0 1 0 0 18a9 9 0 1 0 0-18M3 12h18M12 3c5 5 5 13 0 18M12 3c-5 5-5 13 0 18');
  svg.append(path); return svg;
}
async function poll() {
  let level = 0;
  for (;;) {
    try {
      const s = await api('state'), first = !state;
      state = s;
      if (choosing) s.settings.language = choosing;       // chosen a moment ago, not saved yet
      if (level !== (level = levelNow())) shade(level);        // not each time: somebody may be moving the slider
      if (first || s.settings.language !== lang) {
        await language(s.settings.language);
        // Changed from elsewhere while a page is open here: write that one again too.
        if (!first && !$('system').hidden && $('cover').hidden && $('osk').hidden) openPane(pane);
      }
      if (s.live && !trying) { if (first) installer(); }
      else { $('strip').hidden = false; strip(); program(); frameAlive(); powerGone(); if (first) { if (s.settings.guide) { guideAt = 0; pane = 'guide'; show('system'); } keepQuestion(); } }
      clock();
    } catch { /* the service starts again by itself */ }
    // While the program starts, look often: this wait is a part of the start-up time.
    await sleep(state && (state.app || !$('install').hidden) ? 3000 : 300);
  }
}
$('tab-program').addEventListener('pointerdown', () => show('program'));
$('tab-system').addEventListener('pointerdown', () => { show('system'); reportsQuestion(); });      // never over the map
$('st-wifi').addEventListener('click', () => { pane = 'wifi'; show('system'); });
$('st-wired').addEventListener('click', () => { pane = 'wired'; show('system'); });
$('st-stick').addEventListener('click', () => { pane = 'usb'; show('system'); });
$('st-remote').addEventListener('click', () => { pane = 'service'; show('system'); });
/* A version that did not start since the machine was switched on, until somebody has read it. */
let fellSeen = '';
const fell = () => state.fell && state.fell.fresh && state.fell.version !== fellSeen;
$('st-warn').addEventListener('click', () => {
  if (state.power) return powerQuestion();
  if (state.dataFailed) return message(t('warn-data'), true);
  const notes = [...state.warn.map(w => t('warn-' + w)), ...(fell() ? [t('up-fell', state.fell)] : [])];
  if (fell()) { fellSeen = state.fell.version; strip(); }
  if (notes.length) return dialog(...notes.map(n => h('div.note.bad', null, n)), h('div.btns', null, h('button.btn.main', { onclick: closeDialog }, t('ok'))));
  dialog(h('p', null, t('warn-live')), h('div.btns', null, h('button.btn', { onclick: closeDialog }, t('close')),
    h('button.btn.main', { onclick: () => { closeDialog(); trying = false; installer(); } }, t('install-now'))));
});

/* A monitor on a cable has no brightness that the system could set: the picture itself gets darker. It
   never gets so dark that the way back can not be seen. */
function shade(percent) {
  const el = $('shade'), dark = state.backlight ? 0 : (100 - percent) * 0.0085;
  el.hidden = !dark; el.style.opacity = dark;
}

/* The machine's own buttons for volume and brightness: the system has done it already, here it is shown. */
const levelNow = () => { const s = state.settings, f = s.auto ? state.light : null; return f === null || f === undefined ? s.brightness : Math.round(s.dim + (s.brightness - s.dim) * f); };
/* Which of the two the slider and the buttons change: that of the day or that of the night. */
const brightKey = () => state.settings.auto && state.light !== null && state.light < 0.5 ? 'dim' : 'brightness';
async function levels() {
  let seen = '', hide = 0;
  await sleep(6000);        // the first seconds belong to the map
  for (;;) {
    try {
      const r = await api('level?seen=' + seen), news = seen && r.seen !== seen;
      seen = r.seen;
      if (!news || !['volume', 'brightness', 'dim'].includes(r.what) || !state) continue;
      awake();
      state.settings[r.what] = r.level;
      if (r.what !== 'volume') shade(levelNow());
      dispatchEvent(new CustomEvent('level', { detail: r.what === 'volume' ? 'volume' : 'brightness' }));
      for (const el of document.querySelectorAll('input[data-level=' + r.what + ']')) el.value = r.level;
      const bar = h('i'); bar.style.width = r.level + '%';
      $('level').replaceChildren(h('div', null, h('span', null, t(r.what === 'volume' ? 'volume' : 'brightness')), h('b', null, own(r.level + '%'))), bar);
      $('level').hidden = false; clearTimeout(hide); hide = setTimeout(() => { $('level').hidden = true; }, 1500);
    } catch { await sleep(3000); }
  }
}

/* On its battery, standing still, and nobody touched it for five minutes: the screen gets darker until it is
   touched or the machine moves. When the program does not tell that it stands, nothing gets dark. */
const REST_AFTER = 300000;
let awakeAt = performance.now(), resting = false, restTold = 0;
function rest(on) { resting = on; restTold = performance.now(); api('rest', { on }).catch(() => { /* it ends by itself */ }); }
function awake() { awakeAt = performance.now(); if (resting) rest(false); }
for (const type of ['pointerdown', 'keydown']) addEventListener(type, awake, { capture: true, passive: true });
setInterval(() => {
  const may = state && state.battery && !state.battery.charging && !state.power && beats && performance.now() - heard < 10000;
  if (!may) awake();
  else if (performance.now() - awakeAt > REST_AFTER && (!resting || performance.now() - restTold > 10000)) rest(true);
}, 1000);
function tellCovered() { if (frame) frame.contentWindow.postMessage({ covered: !$('system').hidden }, new URL(PROGRAM).origin); }

/* The clock opens what is needed while driving, without leaving the map for long. */
function quick() {
  dialog(h('h1', null, own($('st-clock').textContent)), ...sliders(), h('div.btns', null,
    h('button.btn.danger', { onclick: () => confirmDialog(t('pw-off'), t('pw-q'), t('pw-off'), true, () => power('off')) }, t('pw-off')),
    h('button.btn', { onclick: () => { closeDialog(); pane = 'ready'; show('system'); } }, t('m-ready')),
    h('button.btn', { onclick: phoneDialog }, t('ph-title')),
    h('button.btn', { onclick: () => busy('', async () => { await api('mark', {}); return t('rc-marked'); }) }, t('rc-mark')),
    h('button.btn.main', { onclick: closeDialog }, t('close'))));
}
for (const id of ['st-clock', 'st-battery']) $(id).addEventListener('click', quick);
/* A phone gets to the guidance page from here with two looks through its camera. */
async function phoneDialog() {
  const body = h('div', null, h('div.spin'));
  dialog(h('h1', null, t('ph-title')), body, h('div.btns', null, h('button.btn.main', { onclick: closeDialog }, t('close'))));
  try {
    const hs = await job('hotspot', {}), p = await api('phone');
    if (!body.isConnected) return;
    if (hs.on) return body.replaceChildren(ownQr({ ...hs, name: p.name }));
    const share = toggle(state.settings.share, async share => { const ok = await save({ share }); if (body.isConnected) phoneDialog(); return ok; });
    body.replaceChildren(...(state.settings.share && p.page ? [pageQr(p)] : [
      field(t('share'), t('share-hint'), share), p.page ? '' : h('div.note', null, t('ph-none')),
      h('div.btns', null, h('button.btn', { onclick: () => { closeDialog(); pane = 'wifi'; show('system'); } }, t('m-wifi')))]));
  } catch (e) { if (body.isConnected) body.replaceChildren(h('div.note.bad', null, errText(e))); }
}
/* A link in the program. There is one window here and no way back out of a second one, so a phone opens it. The
   documentation lets itself be shown in here, too. */
const BOOK = 'https://docs.agopenweb.org';
function closeBook() { $('book').hidden = true; $('book').replaceChildren(); }
async function openLink(link) {
  let url;
  try { url = new URL(link); } catch { return; }
  if (!/^https?:$/.test(url.protocol) || !$('system').hidden || !$('book').hidden || !$('cover').hidden) return;
  if (url.origin === new URL(PROGRAM).origin) {       // a file of this machine: the phone gets it from here
    const p = await api('phone').catch(() => ({}));
    return linkDialog(state.settings.share && p.page ? new URL(url.pathname + url.search, p.page).href : '', t('link-here', { share: t('share') }));
  }
  if (url.origin !== BOOK) return linkDialog(url.href);
  $('book').replaceChildren(h('div.btns', null, h('button.btn.main', { onclick: closeBook }, t('back')),
    h('button.btn', { onclick: () => linkDialog(url.href) }, t('link-on-phone'))));
  $('book').hidden = false;
  if (!(await api('internet').catch(() => ({}))).ok) {
    if (!$('book').hidden) $('book').append(h('div.note.bad', null, t('err-no-internet')));
    return;
  }
  if ($('book').hidden) return;
  const page = h('iframe', {});
  page.setAttribute('sandbox', 'allow-scripts allow-same-origin');
  page.src = url.href;
  $('book').append(page);
}
function linkDialog(address, note) {
  let picture = '';
  if (address) try { picture = h('div.qrs', null, h('div', null, qrPicture(address))); } catch { /* too long: to be typed */ }
  dialog(h('h1', null, t('link-on-phone')), address ? h('p', null, t('link-phone')) : '', picture, address ? h('p', null, own(address)) : '', note ? h('p.hint', null, note) : '',
    h('div.btns', null, h('button.btn.main', { onclick: closeDialog }, t('close'))));
}
/* The name is easier to type than the number, but not every phone understands it. */
const addresses = (page, name) => [h('p', null, own(page)), name ? h('p.hint', null, t('ph-name'), ' ', own(name)) : ''];
const pageQr = p => h('div.qrs', null, h('div', null, h('p', null, t('sh-join')), h('p', null, h('b', null, own(p.ssid)))),
  h('div', null, h('p', null, t('hs-open')), qrPicture(p.page), ...addresses(p.page, p.name)));
const ownQr = r => h('div', null, h('div.qrs', null,
  h('div', null, h('p', null, t('hs-join')), qrPicture(`WIFI:T:WPA;S:${r.ssid};P:${r.password};;`), h('p', null, own(r.ssid)), h('p', null, own(r.password))),
  h('div', null, h('p', null, t('hs-open')), qrPicture(r.address), ...addresses(r.address, r.name))), h('p.hint', null, t('hs-note')));
function sliders() {
  const range = (key, min, live) => { let wait = 0; return h('input', { type: 'range', 'data-level': key, min, max: 100, step: 5, value: state.settings[key], oninput: e => live && live(+e.target.value), onchange: e => { clearTimeout(wait); const v = +e.target.value; wait = setTimeout(() => save({ [key]: v }), 100); } }); };
  const bright = h('span', null, range(brightKey(), 5, shade));
  return [field(t('brightness'), '', bright),
    field(t('br-auto'), t('br-auto-hint'), toggle(state.settings.auto, async auto => { const ok = await save({ auto }); bright.replaceChildren(range(brightKey(), 5, shade)); return ok; })), field(t('volume'), '', range('volume', 0))];
}

/* ---- System tab */
const PANES = { ready: readyPane, wifi: wifiPane, wired: wiredPane, mobile: mobilePane, screen: screenPane, region: regionPane, agronika: agronikaPane, fields: fieldsPane, worklog: worklogPane, together: togetherPane, usb: usbPane, update: updatePane, test: testPane, service: servicePane, power: powerPane };
const HIDDEN = { guide: guidePane };      // not in the menu
/* The menu: [its pages, icon, text, a space above it]. More than one page: tabs on top of them. */
const MENU = [
  [['ready'], 'M4 12.5l5 5L20 6.5'],
  [['fields', 'worklog', 'usb'], 'M3 7l6-3 6 3 6-3v13l-6 3-6-3-6 3zM9 4v13M15 7v13'],
  [['together'], 'M8 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM2 20c0-4 3-6 6-6s6 2 6 6M16 11a3 3 0 1 0-1-5.8M17 14.2c3 .4 5 2.4 5 5.8'],
  [['agronika'], 'M3.5 20l7.1-15.1a1.6 1.6 0 0 1 2.8 0L20.5 20M8.7 20v-3M12 20v-9M15.3 20v-3'],        // the sign on her button
  [['wifi', 'mobile', 'wired'], 'M2 9a15 15 0 0 1 20 0M5.5 12.5a10 10 0 0 1 13 0M9 16a5 5 0 0 1 6 0M12 19.5v.1', 'net', true],
  [['screen', 'region'], 'M3 5h18v12H3zM9 21h6M12 17v4', 'look'],
  [['update'], 'M12 3v11M7.5 10l4.5 4.5 4.5-4.5M4 20h16', '', true],
  [['service', 'test'], 'M20.5 7.5a5.5 5.5 0 0 1-7.6 5.1L6.4 19a2 2 0 0 1-2.9-2.9l6.5-6.5a5.5 5.5 0 0 1 7-7.3l-3.2 3.2.5 2.9 2.9.5 3.2-3.2c.1.6.1 1.2.1 1.8z'],
  [['power'], 'M12 3v9M6.5 7a8 8 0 1 0 11 0']];
function icon(d) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg'), path = document.createElementNS(svg.namespaceURI, 'path');
  svg.setAttribute('viewBox', '0 0 24 24'); path.setAttribute('d', d); svg.append(path); return svg;
}
const there = k => k === 'mobile' ? state.modem : k !== 'agronika' || state.ask && !state.live;
async function openPane(name) {
  pane = name; osk.close();
  $('menu').replaceChildren(...MENU.filter(m => m[0].some(there)).map(([pages, d, text, space]) => h('button' + (pages.includes(name) ? '.on' : '') + (space ? '.space' : ''), { onclick: () => openPane(pages[0]) },
    icon(d), h('span', null, t('m-' + (text || pages[0]))), ...Object.entries({ update: 'newer', agronika: 'better' }).filter(([k]) => pages.includes(k)).map(([, of]) => h('i.dot', { 'data-of': of, hidden: !state[of] })))));
  const tabs = (MENU.find(m => m[0].includes(name)) || [[]])[0].filter(there);
  const box = h('div'); $('pane').replaceChildren(tabs.length > 1 ? h('div.tabs', null, ...tabs.map(k => h('button' + (k === name ? '.on' : ''), { onclick: () => openPane(k) }, t('m-' + k)))) : h('h1', null, t('m-' + name)), box); $('pane').scrollTop = 0;
  try { await (PANES[name] || HIDDEN[name])(box); } catch (e) { box.replaceChildren(h('div.note.bad', null, errText(e))); }
}
const here = box => box.isConnected && !$('system').hidden;
const field = (label, hint, control) => h('div.field', null, h('div.lab', null, label, hint ? h('small', null, ...[hint].flat()) : ''), control);
const seg = (items, value, act) => {
  // Shows what holds: when it could not be saved, that is the old one.
  const mark = b => { for (const x of el.children) x.classList.toggle('on', x === b); };
  const el = h('div.seg', null, items.map(([v, label]) => h('button' + (v === value ? '.on' : ''), { onclick: async e => {
    const old = el.querySelector('.on'), b = e.currentTarget; mark(b); if (await act(v) === false && b.classList.contains('on')) mark(old); } }, label)));
  return el;
};
const toggle = (on, act) => {
  const el = h('button.switch' + (on ? '.on' : ''), { role: 'switch', onclick: async () => { const now = el.classList.toggle('on'); if (await act(now) === false) el.classList.toggle('on', !now); } });
  return el;
};
async function save(change) {
  try {
    // Another job, such as a look at the network, is mostly over in a moment.
    for (let n = 0; ; n++) {
      try { await job('settings', change); break; } catch (e) { if (e !== 'busy' || n >= 8) throw e; await sleep(800); }
    }
    Object.assign(state.settings, change);
    if (change.language) tellProgram(change.language);
    return true;
  }
  catch (e) { message(errText(e), true); return false; }
  finally { shade(levelNow()); }
}

/* What has to work before the first row is driven, and one touch leads to what does not. */
async function readyPane(box) {
  const list = h('div'), all = h('div.note.good', { hidden: true }, t('rd-ready')); let net, shown = '';
  const draw = () => {
    const r = readyRows(performance.now() - heard < 8000 ? told : null, state, net), now = JSON.stringify(r);
    if (now === shown) return;      // a line is not replaced under the finger
    shown = now; all.hidden = !r.ready;
    list.replaceChildren(...r.rows.map(([name, level, text, v, go]) => h('button.row.lit.' + level, { onclick: () => go === 'program' ? show('program') : openPane(go) },
      h('div.name', null, t(name), h('small', null, text ? t(text, v.names ? { names: v.names.map(k => t(k)).join(', ') } : v) : own(v.text))))));
  };
  box.append(h('p.hint', null, t('rd-hint')), all, list, h('div.btns', null, h('button.btn', { onclick: () => { guideAt = 0; openPane('guide'); } }, t('gu-again')))); draw();
  const timer = setInterval(() => { if (!here(box)) return clearInterval(timer); draw(); }, 1000);
  // Not waited for: the page is open, this goes on as long as it is.
  (async () => { while (here(box)) { try { net = (await api('internet')).ok; } catch { net = false; } await sleep(15000); } })();
}

async function wifiPane(box) {
  const list = h('div'), again = h('button.btn', { onclick: () => fill(true) }, t('wifi-scan'));
  const radio = toggle(true, async on => { try { await api('wifi/radio', { on }); await sleep(1500); fill(on); } catch (e) { message(errText(e), true); return false; } });
  let ok = null; const net = h('span', null, '…'), online = async () => { try { ok = (await api('internet')).ok; } catch { ok = false; } net.textContent = t(ok ? 'net-ok' : 'net-none'); };
  // For a phone on the same WiFi: where the page is.
  const page = h('div'); let at = null, makes = false, name = '';
  const drawPage = () => page.replaceChildren(...(!state.settings.share || at === null ? [] : !at ? makes ? [] : [h('div.note', null, t('sh-none'))] : [pageQr({ page: at, ssid: active, name })]));
  let active = '', shown = '', since = 0;
  const silent = h('div.note.bad', { hidden: true }, t('err-wifi-no-address'));
  const nets = h('div', null, silent, h('div.btns', null, again, h('button.btn', { onclick: () => ask({ ssid: '', security: 'WPA2', hidden: true }) }, t('wifi-other'))), list);
  box.append(field(t('wifi-on'), '', radio), field(t('net-title'), '', net), nets,
    field(t('share'), t('share-hint'), toggle(state.settings.share, async share => { const ok = await save({ share }); drawPage(); return ok; })), page, ...ownWifi(on => { nets.hidden = makes = on; if (here(box)) fill(false); }));
  function ask(net) {
    const name = h('input', { type: 'text', maxLength: 32, autocomplete: 'off' }), pw = h('input', { type: 'password', maxLength: 64, autocomplete: 'off' });
    const go = async () => {
      const ssid = net.ssid || name.value, password = pw.value;
      if (!ssid) return;
      await busy(t('wifi-connecting'), async () => { await api('wifi/connect', { ssid, password, security: net.security, hidden: !!net.hidden }); });
      if (here(box)) fill(false);
    };
    pw.addEventListener('enter', go);
    dialog(h('h1', null, net.ssid || t('wifi-other')), ...(net.ssid ? [] : [h('p', null, t('wifi-name')), name]), h('p', null, t('wifi-password')), pw,
      field(t('wifi-show'), '', toggle(false, on => { pw.type = on ? 'text' : 'password'; })),
      h('div.btns', null, h('button.btn', { onclick: closeDialog }, t('cancel')), h('button.btn.main', { onclick: go }, t('wifi-connect'))));
    (net.ssid ? pw : name).focus();
  }
  const connect = net => {
    if (net.active) return;
    if (net.security && !net.saved) return ask(net);
    busy(t('wifi-connecting'), async () => { await api('wifi/connect', { ssid: net.ssid, security: net.security, ...(net.saved ? {} : { password: '' }) }); })
      .then(() => here(box) && fill(false));
  };
  const forget = ssid => confirmDialog(ssid, t('wifi-forget-q'), t('wifi-forget'), true, async () => { try { await api('wifi/forget', { ssid }); } catch (e) { return message(errText(e), true); } fill(false); });
  async function fill(scan, quiet) {
    if (scan) { again.disabled = true; again.textContent = t('wifi-scanning'); }
    try {
      const w = await (scan ? api('wifi/scan', {}) : api('wifi')), waits = w.networks.some(n => n.waits);
      since = waits ? since || performance.now() : 0; silent.hidden = !since || performance.now() - since < 60000;
      const now = JSON.stringify([w.radio, w.adapters, w.page, w.saved, w.networks.map(n => [n.ssid, n.active, n.waits]).sort()]), same = now === shown; shown = now;
      if (quiet) { if (!same || !ok) online(); if (same) return; }      // a line is not replaced under the finger
      radio.classList.toggle('on', w.radio); if (w.adapters > 1) nets.hidden = false;
      at = w.page; active = (w.networks.find(n => n.active) || { ssid: '' }).ssid; drawPage();
      const seen = new Set(w.networks.map(n => n.ssid));
      const rows = w.networks.map(n => h('div.row' + (n.active ? '.on' : ''), null,
        h('div.name', { onclick: () => connect(n) }, n.ssid, h('small', null, joined([n.waits ? t('wifi-connecting') : n.active ? t('wifi-connected') : n.saved ? t('wifi-saved') : '', n.security || t('wifi-open'), n.band + '\u00a0GHz', n.signal + '\u00a0%']))),
        n.saved ? h('button.btn', { onclick: () => forget(n.ssid) }, t('wifi-forget')) : h('button.btn', { onclick: () => connect(n) }, t('wifi-connect'))));
      for (const s of w.saved) if (!seen.has(s)) rows.push(h('div.row', null, h('div.name', null, s, h('small', null, t('wifi-saved'))), h('button.btn', { onclick: () => forget(s) }, t('wifi-forget'))));
      list.replaceChildren(...(w.adapter ? rows.length ? rows : [h('p.hint', null, t('wifi-none'))] : [h('div.note', null, t('wifi-no-adapter'))]));
    } catch (e) { if (quiet) return; shown = ''; list.replaceChildren(h('div.note.bad', null, errText(e))); }
    if (quiet) return;
    again.disabled = false; again.textContent = t('wifi-scan'); online();
  }
  api('phone').then(p => { name = p.name; drawPage(); }, () => { /* the address does, too */ });
  await fill(false);
  // The machine joins by itself, and a router can take its time for the address: the page follows, without a touch.
  (async () => { if (here(box)) await fill(true); while (here(box)) { await sleep(4000); if (here(box) && !again.disabled) await fill(false, true); } })();
}

/* The machine as the access point: a phone needs nothing else. */
function ownWifi(changed) {
  const out = h('div'), sw = toggle(false, on => on ? turn(true) : turn(false));
  const draw = r => {
    sw.classList.toggle('on', r.on); changed(r.on);
    out.replaceChildren(...(r.on ? [ownQr(r)] : []));
  };
  const turn = on => busy(t(on ? 'hs-busy' : 'working'), async () => { try { draw(await job('hotspot', { on })); } catch (e) { sw.classList.toggle('on', !on); throw e; } });
  job('hotspot', {}).then(r => { if (r.on) draw(r); }).catch(() => { /* a job is running: it shows as off until the page is opened again */ });
  return [field(t('hs-title'), t('hs-hint'), sw), out];
}

async function mobilePane(box) {
  let m = await api('mobile'), shown = '';
  const apn = h('input', { type: 'text', value: m.apn, maxLength: 63, dir: 'ltr', autocomplete: 'off' }), row = h('div'), pinBox = h('div');
  const set = change => busy(t('mob-connecting'), async () => { const { on, roaming } = m; draw(m = await api('mobile', { on, roaming, apn: apn.value.trim(), ...change })); return t('saved'); }).then(async () => {
    // Also after an error: what was chosen is saved, and it goes on trying.
    if (here(box)) { m = await api('mobile'); on.classList.toggle('on', m.on); roam.classList.toggle('on', m.roaming); draw(m); }
  });
  const on = toggle(m.on, v => { set({ on: v }); }), roam = toggle(m.roaming, v => { set({ roaming: v }); });
  const draw = ({ card: c }) => {
    const s = c ? c.state : 'wait', bad = ['last', 'puk', 'no-sim', 'broken'].includes(s);
    row.replaceChildren(bad ? h('div.note.bad', null, t(s === 'last' ? 'err-mobile-last' : 'mob-' + s)) : h('div.row' + (s === 'connected' ? '.on' : ''), null, h('div.name', null, own((c && (c.operator || c.name)) || t('m-mobile')),
      h('small', null, joined([s === 'connected' ? t('wifi-connected') : s === 'ready' ? t('mob-ready') : s === 'pin' ? t('mob-pin') : t('mob-' + s), s !== 'pin' && c && c.signal ? c.signal + '\u00a0%' : ''])))));
    if (s === shown) return;            // not under the fingers of someone who types
    shown = s;
    const pin = h('input', { type: 'password', maxLength: 8, 'data-kind': 'num', dir: 'ltr', autocomplete: 'off' });
    const go = () => busy(t('mob-connecting'), async () => { m = await api('mobile/pin', { pin: pin.value }); return t('saved'); }).then(async () => { if (here(box)) { shown = ''; draw(await api('mobile')); } });
    pin.addEventListener('enter', go);
    pinBox.replaceChildren(...(s !== 'pin' ? [] : [field(t('mob-pin'), t('mob-pin-hint') + (c.tries ? ' ' + t('mob-tries', { n: c.tries }) : ''), pin), h('div.btns', null, h('button.btn.main', { onclick: go }, t('ok')))]));
  };
  draw(m);
  box.append(h('p.hint', null, t('mob-hint')), field(t('m-mobile'), '', on), row, pinBox, field(t('mob-roam'), t('mob-roam-hint'), roam),
    field(t('mob-apn'), t('mob-apn-hint'), apn), h('div.btns', null, h('button.btn', { onclick: () => set({}) }, t('wired-save'))));
  (async () => { while (await sleep(4000), here(box)) try { const n = await api('mobile'); if (here(box)) draw(n); } catch { /* the next time */ } })();
}
async function wiredPane(box) {
  const w = await api('wired');
  let mode = w.mode;
  const text = (v, hold) => h('input', { type: 'text', value: v, placeholder: hold || '', 'data-kind': 'num', dir: 'ltr', autocomplete: 'off' });
  const addr = text(w.address || '192.168.5.10'), prefix = text(String(w.prefix || 24)), gw = text(w.gateway);
  const fixed = h('div', null, field(t('wired-address'), '', addr), field(t('wired-prefix'), t('wired-prefix-hint'), prefix), field(t('wired-gateway'), t('wired-gateway-hint'), gw), h('p.hint', null, t('wired-hint')));
  fixed.hidden = mode !== 'static';
  const cards = c => c.length ? c.map(x => h('div.row' + (x.state === 'connected' ? '.on' : ''), null, h('div.name', null, own(x.name + (x.address ? '  ' + x.address : '')),
    h('small', null, t(x.state === 'connected' ? 'wired-up' : 'wired-down') + (x.internet ? ' · ' + t('wired-internet') : ''))))) : [h('div.note', null, t('wired-no-card'))];
  const list = h('div', null, cards(w.cards));
  box.append(h('p.hint', null, t('wired-intro')), field(t('wired-mode'), '', seg([['static', t('wired-static')], ['auto', t('wired-auto')]], mode, v => { mode = v; fixed.hidden = v !== 'static'; })), fixed,
    h('div.btns', null, h('button.btn.main', { onclick: () => busy('', async () => {
      const n = await api('wired', { mode, address: addr.value.trim(), prefix: prefix.value.trim(), gateway: gw.value.trim() });
      list.replaceChildren(...cards(n.cards)); return t('saved');
    }) }, t('wired-save'))), h('h2', null, t('wired-cards')), list, h('h2', null, t('cc-title')), h('p.hint', null, t('cc-hint')), ...cableCheck(), h('h2', null, t('cw-title')), h('p.hint', null, t('cw-hint')), ...looseContact());
}
/* While somebody moves the plugs this tells at once what is lost. Below it, what the last days tell. */
const LINK_NAMES = { gps: 'cc-gps', steer: 'cc-steer', machine: 'cc-machine', imu: 'cc-imu' };
function looseContact() {
  const live = h('div'), past = h('div'), go = h('button.btn', { onclick: () => running ? stop() : start() }, t('cw-go'));
  let running = false, lost = 0;
  const stop = () => api('cable-stop', {}).catch(() => { /* it ends by itself */ });
  const row = (name, count, good) => h('div.row.lit' + (good ? '' : '.bad'), null, h('div.name', null, name, h('small', null, count ? t('cw-lost', { count }) : t('cw-steady'))));
  const draw = s => {
    if (!live.isConnected) return stop();
    if (!s || !s.cable) return;
    const all = s.cable[0] + s.modules.reduce((n, m) => n + m[1], 0);
    if (all > lost) tone(880, .35);
    lost = all;
    live.replaceChildren(row(t('cw-cable'), ...s.cable), ...s.modules.map(([k, n, good]) => row(t(LINK_NAMES[k]), n, good)), s.modules.length ? '' : h('div.note', null, t('cc-silent')));
  };
  const start = async () => {
    running = true; lost = 0; go.textContent = t('cw-stop'); live.replaceChildren(h('p.hint', null, '…'));
    try { draw(await job('cable', { watch: true }, draw)); } catch (e) { live.replaceChildren(h('div.note.bad', null, e === 'no-cable' ? t('cc-no-cable') : errText(e))); }
    running = false; go.textContent = t('cw-go'); history();
  };
  const history = () => api('report').then(r => past.replaceChildren(...(r.contact.length ? r.contact.map(c => h('div.row', null, h('div.name', null,
    c.where === 'cable' ? t('cw-at-cable') : c.where === 'all' ? t('cw-at-all') : t('cw-at-one', { name: t(LINK_NAMES[c.where]) }), h('small', null, faultWhen(c))))) : [h('div.note.good', null, t('cw-none'))])), () => { /* the page of the service tells more */ });
  history();
  return [h('div.btns', null, go), live, h('p.hint', null, t('cw-past')), past];
}
/* Who is on the cable, and when the address is what is wrong, one press puts it right. */
function cableCheck() {
  const out = h('div'), go = h('button.btn', { onclick: () => check() }, t('cc-go'));
  const check = async () => {
    go.disabled = true; out.replaceChildren(h('p.hint', null, '…'));
    try {
      const r = await job('cable', {});
      out.replaceChildren(h('div.note' + (r.state === 'ok' ? '' : '.bad'), null, t(r.state === 'no-card' ? 'wired-no-card' : 'cc-' + r.state)),
        r.use ? h('div.btns', null, h('button.btn.main', { onclick: () => use(r.use) }, t('cc-use', { address: r.use }))) : '',
        ...r.heard.map(x => h('div.row' + (x.kinds.length && x.same ? '.on' : ''), null, h('div.name', null, x.kinds.length ? x.kinds.map(k => t('cc-' + k)).join(' · ') : t('cc-other'), h('small', null, own(x.ip))))));
    } catch (e) { out.replaceChildren(h('div.note.bad', null, errText(e))); }
    go.disabled = false;
  };
  const use = address => busy('', async () => { await api('wired', { mode: 'static', address, prefix: 24, gateway: '' }); await openPane('wired'); return t('saved'); });
  return [h('div.btns', null, go), out];
}

/* Turning or scaling the picture can make the page unusable: it asks after the restart of the
   screen and goes back by itself. */
function keepQuestion() {
  let old; try { old = JSON.parse(localStorage.getItem('aow-screen')); } catch { return; }
  if (!old) return;
  let left = 20, timer = 0;
  const count = h('p', null), done = back => { clearInterval(timer); localStorage.removeItem('aow-screen'); closeDialog(); if (back) save(old).then(ok => { if (!ok) localStorage.setItem('aow-screen', JSON.stringify(old)); }); };
  const tick = () => { count.textContent = t('keep-hint') + own(left); if (left-- <= 0) done(true); };
  dialog(h('h1', null, t('keep-q')), count, h('div.btns', null, h('button.btn', { onclick: () => done(true) }, t('back')), h('button.btn.main', { onclick: () => done(false) }, t('keep'))));
  tick(); timer = setInterval(tick, 1000);
}
async function screenPane(box) {
  const s = state.settings;
  const redraw = (key, v) => { if (v === s[key]) return; localStorage.setItem('aow-screen', JSON.stringify({ rotate: s.rotate, scale: s.scale })); return save({ [key]: v }).then(ok => { if (!ok) localStorage.removeItem('aow-screen'); return ok; }); };
  box.append(...sliders(),
    h('p.hint', null, t('screen-restart')),
    field(t('scale'), '', seg([['auto', t('scale-auto')], ['1', '100%'], ['1.25', '125%'], ['1.5', '150%'], ['2', '200%']], s.scale, v => redraw('scale', v))),
    field(t('rotate'), '', seg([[0, '0°'], [90, '90°'], [180, '180°'], [270, '270°']], s.rotate, v => redraw('rotate', v))));
}


const COUNTRIES = 'AR AT AU BA BE BG BR CA CH CL CN CZ DE DK EE ES FI FR GB GR HR HU IE IN IT JP KZ LT LU LV MD ME MK MX NL NO NZ PK PL PT RO RS RU SE SI SK TR UA US UY VN ZA'.split(' ');
async function regionPane(box) {
  const s = state.settings, zones = (await api('timezones')).zones;
  const pick = (options, value, act) => h('select', { onchange: e => act(e.target.value) }, options.map(([v, l]) => h('option', { value: v, selected: v === value }, l)));
  let names; try { names = new Intl.DisplayNames([lang], { type: 'region' }); } catch { names = { of: c => c }; }
  if (!zones.includes(s.timezone)) zones.push(s.timezone);
  const [area, city] = [z => z.split('/')[0], z => z.split('/').slice(1).join('/')];
  const areas = [...new Set(zones.map(area))].sort(), cityBox = h('span');
  const cities = now => cityBox.replaceChildren(pick(zones.filter(z => area(z) === area(now)).map(z => [z, city(z).replace(/_/g, ' ')]), now, z => save({ timezone: z }).then(clock)));
  cities(s.timezone);
  box.append(field(t('language'), t('language-hint'), languageButton(async l => { if (await save({ language: l })) { await language(l); await openPane('region'); document.querySelector('#pane .lang').focus(); } })),
    field(t('timezone'), t('time-hint'), h('span', null, pick(areas.map(a => [a, a]), area(s.timezone), a => { const f = zones.find(z => area(z) === a); cities(f); save({ timezone: f }).then(clock); }), ' ', cityBox)),
    field(t('country'), t('country-hint'), pick([['', '-'], ...COUNTRIES.map(c => [c, names.of(c)]).sort((a, b) => a[1].localeCompare(b[1], lang))], s.country, c => save({ country: c }))));
  if (!state.clockSet) box.append(clockField(pick));
}
/* Agronika, the helper: what she needs to speak and to hear is fetched here, once, and the download goes on when the page is left; and whether she answers to her name. */
async function agronikaPane(box) {
  const part = h('div'); let mic = false;
  const plugged = async () => { try { return (await navigator.mediaDevices.enumerateDevices()).some(d => d.kind === 'audioinput'); } catch { return false; } };
  const ask = async (what, order) => { try { await api('speech', { do: order, what }); } catch (e) { message(errText(e), true); } await draw(); };
  const row = (s, what) => {
    const it = s[what], mine = s.state.what === what, runs = mine && s.state.state === 'running';
    const why = !it ? 'sp-no-lang' : it.there || it.better || what === 'voice' ? '' : !s.strong ? 'sp-weak' : !mic ? 'sp-no-mic' : '';
    const button = (label, act, cls) => h('button.btn' + (cls || ''), { onclick: act, disabled: !runs && s.state.state === 'running' }, label);
    return field(t('sp-' + what), [t(why || `sp-${what}-hint`), it ? h('small', null, own(it.credit), ' · ', own(it.licence)) : '',
      mine && s.state.state === 'failed' ? h('div.note.bad', null, errText(s.state.error)) : '', runs && s.state.waiting ? h('div.told', null, t('up-wait')) : '', it?.better ? h('div.told', null, t('sp-better')) : ''],
    why ? '' : runs ? h('span.fetch', null, h('span.bar', null, h('i', { style: `width:${Math.round(s.state.progress * 100)}%` })), button(t('cancel'), () => ask(what, 'stop')))
      : h('span', null, it.there || it.better ? button(t('fi-del'), () => confirmDialog(t('sp-' + what), t('sp-del-q'), t('fi-del'), true, () => ask(what, 'remove'))) : '', ' ',
        it.there ? '' : button(t('sp-get', { mb: Math.round(it.size / 1e6) }), () => ask(what, 'fetch'), '.main')));
  };
  const byName = ({ hear, strong }) => {
    const on = agreed('name') === true, why = !hear ? 'sp-no-lang' : !hear.there && !strong ? 'sp-weak' : !mic ? 'sp-no-mic' : hear.there ? '' : 'ag-name-first';
    return field(t('ag-name'), t(why || 'ag-name-hint', { what: t('sp-hear') }), why && !on ? '' : toggle(on, yes => { agree(yes, 'name'); named = yes; }));
  };
  let drawn = '', named;
  const draw = async () => {
    mic = await plugged(); named = agreed('name');
    const s = await api('speech'), { progress, ...rest } = s.state, now = JSON.stringify([rest, s.voice, s.hear, mic, named]), bar = part.querySelector('.fetch i');
    if (bar) bar.style.width = Math.round(progress * 100) + '%';
    if (now === drawn) return;       // a finger may be on the button beside it
    drawn = now; part.replaceChildren(row(s, 'hear'), byName(s), row(s, 'voice'));
  };
  await draw(); box.append(h('p.hint', null, t('ag-hint')), part);
  // Her panel switches her name, too, and a microphone comes and goes.
  const timer = setInterval(async () => { if (!here(box)) return clearInterval(timer); if (part.querySelector('.fetch') || agreed('name') !== named || await plugged() !== mic) draw().catch(() => { /* next time */ }); }, 1000);
}
/* Only without internet: otherwise the clock sets itself. */
function clockField(pick) {
  const two = n => String(n).padStart(2, '0'), v = new Date().toLocaleString('sv', { timeZone: state.settings.timezone }).split(/\D/).map(Number);
  const part = (i, from, to) => pick(Array.from({ length: to - from + 1 }, (_, k) => [from + k, two(from + k)]), v[i], x => v[i] = +x);
  const set = h('button.btn', { onclick: async () => {
    try { await job('clock', { time: `${v[0]}-${two(v[1])}-${two(v[2])} ${two(v[3])}:${two(v[4])}` }); clock(); message(t('saved')); } catch (e) { message(errText(e), true); }
  } }, t('ck-set'));
  return field(t('ck-title'), t('ck-hint'), h('span.clock', { dir: 'ltr' }, part(0, Math.min(v[0], 2026), Math.max(v[0], 2040)), '-', part(1, 1, 12), '-', part(2, 1, 31), h('b'), part(3, 0, 23), ':', part(4, 0, 59), set));
}

/* Fields straight to another terminal on the same network. The one that gets them shows a code, the other asks for it. */
async function receiveFields() {
  const n = crypto.getRandomValues(new Uint32Array(8)), code = [...n].map(x => x % 10).join(''); let open = true;
  const bar = h('i'), rest = h('p.big', { dir: 'ltr' }, code.slice(0, 4) + '\u00a0' + code.slice(4));
  dialog(h('h1', null, t('sh-get')), h('p', null, t('sh-get-hint')), rest, h('div.bar', null, bar),
    h('div.btns', null, h('button.btn', { onclick: () => { open = false; closeDialog(); api('receive-stop', {}).catch(() => {}); } }, t('cancel'))));
  try { const r = await job('fields-receive', { code }, (_, f) => { bar.style.width = f * 100 + '%'; }); if (open) message(t('usb-in-done', r)); }
  catch (e) { if (open) message(errText(e), true); }
}
function sendFields(names) {
  const code = h('input', { type: 'text', maxLength: 9, autocomplete: 'off' }); code.dataset.kind = 'num';
  const go = () => { const digits = code.value.replace(/\D/g, ''); if (digits.length === 8) busy(t('sh-looking'), async bar => t('sh-done', await job('fields-send', { names, code: digits }, (_, f) => bar(f ? t('working') : '', f)))); else message(t('err-share-none'), true); };
  code.addEventListener('enter', go);
  dialog(h('h1', null, t('sh-send')), h('p', null, t('sh-send-hint')), field(t('sh-code'), '', code), h('div.btns', null, h('button.btn', { onclick: closeDialog }, t('cancel')), h('button.btn.main', { onclick: go }, t('sh-go'))));
  code.focus();
}

/* When a copy was made: that is in its name. */
const madeAt = name => { const [d, c] = name.split('_').slice(-2); return d + ' ' + c.slice(0, 5).replace('-', ':'); };

/* The fields one by one: copy to and from a stick, delete. */
async function fieldsPane(box) {
  const body = h('div'), size = n => n < 1e6 ? Math.ceil(n / 1e3) + '\u00a0KB' : (n / 1e6).toFixed(1) + '\u00a0MB';
  let where = 'here', turn = 0;
  box.append(h('div.btns', null, seg([['here', t('fi-here')], ['stick', t('fi-stick')], ['kept', t('fi-kept')]], where, v => { where = v; fill(); })), body);
  async function fill() {
    const mine = ++turn, stick = where === 'stick', kept = where === 'kept', other = stick || kept;
    body.replaceChildren(h('div.spin'));
    let r; try { r = await job('fields-list', { usb: stick, kept }); }
    catch (e) { if (mine === turn) body.replaceChildren(h('div.note.bad', null, errText(e)), h('div.btns', null, h('button.btn', { onclick: fill }, t('wifi-scan')))); return; }
    if (mine !== turn || !here(box)) return;
    const have = new Set(r.here.map(f => f.name)), rows = [];
    // kind: names (a field), vehicles or tools
    const row = (f, from, kind = 'names') => {
      const got = other && from !== null && (kind === 'names' ? have.has(f.name) : f.same);
      const el = h('button.row.tick', { onclick: () => { el.classList.toggle('pick'); count(); } }, h('i'), h('div.name', null, own(f.name),
        h('small', null, joined([got ? t('fi-have') : '', size(f.size), f.time ? new Date(f.time * 1000).toLocaleDateString('sv') : '']))));
      el.disabled = got;
      rows.push({ el, name: f.name, from, kind }); return el;
    };
    const picked = () => rows.filter(x => x.el.classList.contains('pick'));
    const button = (key, cls, act) => h('button.btn' + cls, { onclick: act }, t(key));
    const all = button('fi-all', '', () => { const on = picked().length < rows.filter(x => !x.el.disabled).length; for (const x of rows) x.el.classList.toggle('pick', on && !x.el.disabled); count(); });
    const run = fn => busy('', fn).then(() => { if (here(box)) fill(); });
    const sorts = p => Object.fromEntries(['names', 'vehicles', 'tools'].map(k => [k, p.filter(x => x.kind === k).map(x => x.name)]));
    const machines = (s, from) => ['vehicles', 'tools'].filter(k => (s[k] || []).length).map(k => [h(from ? 'p.hint' : 'h2', null, t('vt-' + k)), s[k].map(f => row(f, from, k))]);
    const parts = p => [...new Set(p.map(x => x.from))].map(from => ({ from, ...sorts(p.filter(x => x.from === from)) }));
    const acts = kept ? [button('fi-back', '.main', () => run(async bar => t('usb-in-done', await job('fields-restore', { parts: parts(picked()) }, (_, f) => bar('', f)))))] : stick ? [button('fi-in', '.main', () => run(async bar => {
      const p = picked();
      return t('usb-in-done', await job('usb-import', { what: 'chosen', files: p.filter(x => x.from === null).map(x => x.name),
        parts: parts(p.filter(x => x.from !== null)) }, (_, f) => bar('', f)));
    }))] : [button('sh-send', '', () => sendFields(picked().map(x => x.name))), button('fi-out', '.main', () => run(async bar => t('usb-out-done', await job('usb-export', { what: 'fields', ...sorts(picked()) }, (_, f) => bar('', f))))),
      button('fi-del', '.danger', () => confirmDialog(t('fi-del'), t(state.warn.includes('full') ? 'fi-del-full' : 'fi-del-q'), t('fi-del'), true, () => run(async () => t('fi-del-done', await job('fields-delete', { names: picked().map(x => x.name) })))))];
    function count() { const n = picked().length; for (const b of acts) b.disabled = !n;
      if (!other) for (const b of [acts[0], acts[2]]) b.disabled = !n || picked().some(x => x.kind !== 'names'); }     // to send and to delete: fields only
    const when = s => t('fi-kept-' + s.split('_')[0], { when: madeAt(s) });
    const made = s => joined([s.from === '.' ? t('usb-fields') : /^AgOpenOS.auto/.test(s.from) ? t('us-auto') : s.from.split(/[\\/]/).pop(), s.of]);
    const lists = kept ? r.kept.filter(s => s.fields.length).map(s => [h('h2', null, when(s.from)), s.fields.map(f => row(f, s.from))]) : stick ? r.stick.filter(s => s.fields.length + s.vehicles.length + s.tools.length).map(s => [h('h2', null, made(s)), s.fields.map(f => row(f, s.from)), machines(s, s.from)]) : [r.here.map(f => row(f, '')), machines(r, '')];
    const files = stick && r.files.length ? [h('h2', null, t('fi-files')), h('p.hint', null, t('fi-files-hint')), r.files.map(f => row(f, null))] : [];
    const get = other ? '' : button('sh-get', '', async () => { await receiveFields(); if (here(box)) fill(); });
    if (!rows.length) return body.replaceChildren(h('p.hint', null, t(kept ? 'fi-kept-none' : 'fi-empty')), h('div.btns', null, get, h('button.btn', { onclick: fill }, t('wifi-scan'))));
    body.replaceChildren(kept || stick ? h('p.hint', null, t(kept ? 'fi-kept-hint' : 'vt-hint')) : '', h('div.btns', null, all, acts, get), ...[lists, files].flat(5)); count();
  }
  await fill();
}

/* The first steps: the pages that are there anyway, in the order in which they are needed, and above each one
   whether it works. What is done or left out can be done later, too. */
let guideAt = 0;
const GUIDE = [['region', regionPane, []], ['wifi', wifiPane, ['net-title']], ['wired', wiredPane, ['rd-modules']], ['gps', null, ['cc-gps', 'rd-ntrip']], ['data', box => box.append(reportsField()), []], ['end', null, null]];
/* May fault data be sent? Asked only where there is somewhere to send it to; until it is answered, nothing is sent. */
const reportsField = () => field(t('gu-data'), state.sent ? t('rs-sent', { when: dayAndTime(state.sent) }) : '',
  seg([['yes', t('rs-yes')], ['no', t('rs-no')]], state.settings.reports, v => save({ reports: v })));
function reportsQuestion() {
  if (!state || !state.reports || state.settings.reports || state.settings.guide || !$('cover').hidden) return;
  const done = v => { closeDialog(); save({ reports: v }); };
  dialog(h('h1', null, t('gu-data')), h('p', null, t('gu-data-hint')), h('div.btns', null, h('button.btn', { onclick: () => done('no') }, t('rs-no')), h('button.btn', { onclick: () => done('yes') }, t('rs-yes'))));
}
async function guidePane(box) {
  const steps = GUIDE.filter(g => g[0] !== 'data' || state.reports), [name, inner, wanted] = steps[guideAt], last = guideAt === steps.length - 1, light = h('div'), body = h('div');
  let net, shown = '';
  const draw = () => {
    const now = performance.now() - heard < 8000 ? told : null, rows = readyRows(now, state, net).rows.filter(r => !wanted || wanted.includes(r[0]) || wanted[0] === 'cc-gps' && r[0] === 'tab-program');
    if (name === 'gps' && now && !now.ntrip) rows.push(['rd-ntrip', 'warn', 'gu-no-ntrip', {}]);
    if (name === 'gps' && !rows.length) rows.push(['tab-program', 'warn', 'starting', {}]);
    if (name === 'wired' && !rows.length) rows.push(['rd-modules', 'warn', 'gu-no-modules', {}]);
    const text = JSON.stringify(rows); if (text === shown) return; shown = text;
    light.replaceChildren(...rows.map(([n, level, text, v]) => h('div.row.lit.' + level, null, h('div.name', null, t(n), h('small', null, text ? t(text, v.names ? { names: v.names.map(k => t(k)).join(', ') } : v) : own(v.text))))));
  };
  const go = to => { if (to < steps.length) { guideAt = to; openPane('guide'); } else end(); };
  const end = async () => { if (state.settings.guide) await save({ guide: false }); show('program'); };
  box.append(h('p.hint', null, t('gu-step', { n: guideAt + 1, of: steps.length })), h('h2', null, t('gu-' + name)), h('p', null, t('gu-' + name + '-hint')), light,
    h('div.btns', null, guideAt ? h('button.btn', { onclick: () => go(guideAt - 1) }, t('back')) : '', h('button.btn.main', { onclick: () => go(guideAt + 1) }, t(last ? 'gu-done' : 'next')),
      name === 'gps' ? h('button.btn', { onclick: () => show('program') }, t('tab-program')) : '', last ? h('button.btn', { onclick: phoneDialog }, t('ph-title')) : h('button.btn', { onclick: end }, t('gu-skip'))), body);
  if (wanted === null || wanted.length) {
    draw();
    const timer = setInterval(() => { if (!here(box)) return clearInterval(timer); draw(); }, 1000);
    (async () => { while (here(box)) { try { net = (await api('internet')).ok; } catch { net = false; } await sleep(8000); } })();
  }
  if (inner) await inner(body);
}

/* What was done, day by day: the program writes it down (together/Recorder.cs). */
async function worklogPane(box) {
  const r = await job('worklog'), days = r.days.map(d => ({ day: d.day, rows: d.rows.filter(x => !x.sim) })).filter(d => d.rows.length);
  const list = h('div'), area = r.metric ? 'ha' : 'ac', way = r.metric ? 'km' : 'mi';
  const big = m2 => (m2 / (r.metric ? 1e4 : 4046.8564224)).toFixed(2) + '\u00a0' + area, time = s => Math.floor(s / 3600) + ':' + String(Math.floor(s / 60) % 60).padStart(2, '0');
  const sum = (rows, k) => rows.reduce((n, x) => n + x[k], 0), all = d => d.flatMap(x => x.rows);
  box.append(h('p.hint', null, t('wl-hint')));
  if (!days.length) return box.append(h('div.note', null, t('wl-none')));
  const months = [...new Set(days.map(d => d.day.slice(0, 7)))]; let month = months[0];
  const out = which => busy('', async () => t('usb-logs-done', await job('usb-worklog', { month: which, name: t('m-worklog'),
    titles: ['wl-day', 'wl-field', 'wl-work', 'wl-vehicle', 'wl-tool', 'wl-from', 'wl-to', 'wl-moving', 'wl-working', 'wl-area', 'wl-way'].map(k => t(k) + (k === 'wl-area' ? ` (${area})` : k === 'wl-way' ? ` (${way})` : '')) })));
  const line = (name, rows, more) => h('div.row', null, h('div.name', null, name, h('small', null, more)), h('b', { dir: 'ltr' }, big(sum(rows, 'area'))));
  const draw = () => {
    const shown = days.filter(d => d.day.startsWith(month)), rows = all(shown);
    list.replaceChildren(line(t('wl-sum'), rows, t('wl-times', { moving: time(sum(rows, 'moving')), working: time(sum(rows, 'working')) })),
      ...shown.flatMap(d => [h('h2', null, own(d.day)), ...d.rows.map(x => line(x.field, [x], joined([x.kind || x.job, x.vehicle, x.tool, x.from + '–' + x.to, t('wl-times', { moving: time(x.moving), working: time(x.working) })])))]));
  };
  box.append(h('div.btns', null, h('select', { onchange: e => { month = e.target.value; draw(); } }, months.map(m => h('option', { value: m }, m))),
    h('button.btn.main', { onclick: () => out(month) }, t('wl-save')), h('button.btn', { onclick: () => out('') }, t('wl-save-all'))), list,
    h('div.btns', null, h('button.btn', { onclick: () => confirmDialog(t('wl-clear'), t('wl-clear-q'), t('fi-del'), true, () => busy('', async () => { await job('worklog-clear'); openPane('worklog'); })) }, t('wl-clear'))));
  draw();
}

async function usbPane(box) {
  const out = what => busy('', async bar => t('usb-out-done', await job('usb-export', { what }, (_, f) => bar('', f))));
  const back = (what, more) => busy('', async bar => t('usb-in-done', await job('usb-import', { what, ...more }, (_, f) => bar('', f))));
  // Which backup, of when and of which machine: it replaces what is set here.
  const whole = async () => {
    working();
    try {
      const { backups } = await job('fields-list', { backups: true });
      if (!backups.length) throw 'nothing-to-import';
      const which = h('select', null, backups.map(b => h('option', { value: b.from }, joined([madeAt(b.from), b.of]))));
      dialog(h('h1', null, t('usb-in-full')), h('p', null, t('usb-full-q')), which, h('div.btns', null, h('button.btn', { onclick: closeDialog }, t('cancel')),
        h('button.btn.danger', { onclick: () => { const from = which.value; closeDialog(); back('full', { from }); } }, t('usb-in-full'))));
    } catch (e) { message(errText(e), true); }
  };
  const last = () => { const s = state.stick; return s.busy ? t('us-busy') : s.error ? t('err-' + s.error) : s.time ? t('us-last', { when: new Date(s.time * 1000).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit', timeZone: state.settings.timezone }) }) : ''; };
  const told = h('small.told', null, last()), auto = field(t('us-auto'), t('us-hint'), toggle(state.settings.stick, stick => save({ stick })));
  auto.firstChild.append(told);
  const timer = setInterval(() => { if (!box.isConnected) return clearInterval(timer); told.textContent = last(); }, 1000);
  box.append(auto, h('p.hint', null, t('usb-intro')),
    h('h2', null, t('usb-out')), h('div.btns', null, h('button.btn.main', { onclick: () => out('fields') }, t('usb-fields')), h('button.btn', { onclick: () => out('machines') }, t('vt-title')), h('button.btn', { onclick: () => out('full') }, t('usb-full'))), h('p.hint', null, t('usb-full-hint')),
    h('h2', null, t('usb-in')), h('div.btns', null, h('button.btn.main', { onclick: () => back('fields') }, t('usb-in-fields')), h('button.btn', { onclick: () => back('machines') }, t('vt-title')),
      h('button.btn', { onclick: whole }, t('usb-in-full'))), h('p.hint', null, t('usb-in-hint') + ' ' + t('vt-hint')));
}

/* A program that was put on: does it run? One that does not start gives way to the one before it. */
async function starts(was, version) {
  for (let n = 0; n < 180; n++) {
    await sleep(1000);
    if (state.app && state.appId !== was) return !(state.fell && state.fell.of === 'app' && state.fell.version === version);
  }
  throw 'internal';
}

async function updatePane(box) {
  const v = state.version, found = h('div');
  const install = source => async bar => {
    const was = state.appId, r = await job('update', { source }, (_, f) => bar(t('up-copy'), f));
    if (!r.restart) {
      bar(t('starting'), 1);
      if (await starts(was, r.version)) return t('up-app-done', r);
      fellSeen = r.version; message(t('up-fell', r), true); throw 'shown';
    }
    dialog(h('p', null, t('up-restart', r)), h('div.btns', null, h('button.btn', { onclick: closeDialog }, t('close')), h('button.btn.main', { onclick: () => power('restart') }, t('pw-restart'))));
    throw 'shown';
  };
  const start = fn => { const bar = working(t('working')); fn(bar).then(m => message(m), e => { if (e !== 'shown') message(errText(e), true); }); };
  const download = kind => start(async bar => {
    await api('update/download', { kind });
    for (;;) {
      await sleep(800); const s = await api('update');
      if (s.state === 'failed') throw s.error;
      if (s.state === 'idle') throw 'internal';       // the service was started anew: it knows nothing of it
      if (s.state === 'done') break;
      bar(t(s.waiting ? 'up-wait' : 'up-download'), s.progress || 0);
    }
    return install('download')(bar);
  });
  const back = what => confirmDialog(t('up-back'), t('up-back-q'), t('up-back'), true, () => start(async () => {
    const r = await job('rollback', { what });
    if (r.restart) { await api('power', { what: 'restart' }); }
    return t('done');
  }));
  const mb = n => Math.round(n / 1e6);
  if (state.newer) found.append(h('div.note.good', null, t('up-found', { release: state.newer })));
  box.append(field(t('up-now'), '', h('span', null, own('AgOpenOS ' + (v.version || '?')))), field(t('up-program'), '', h('span', null, (v.program || '?').split('+')[0])), h('p.hint', null, t('up-hint')),
    state.fell ? h('div.note.bad', null, t('up-fell', state.fell)) : '',
    h('div.btns', null, h('button.btn.main', { onclick: () => busy('', async () => {
      const r = await api('update/check', {});
      found.replaceChildren(...(r.newer && Object.keys(r.found).length ? [h('h2', null, t('up-found', r)), h('div.btns', null,
        r.found.app ? h('button.btn.main', { onclick: () => download('app') }, t('up-app', { mb: mb(r.found.app.size) })) : '',
        r.found.system ? h('button.btn', { onclick: () => download('system') }, t('up-system', { mb: mb(r.found.system.size) })) : '')] : [h('div.note.good', null, t('up-newest'))]));
    }) }, t('up-check')), h('button.btn', { onclick: () => start(install('usb')) }, t('up-usb'))), found,
    field(t('up-look'), t('up-look-hint'), toggle(state.settings.look, look => save({ look }))),
    h('h2', null, t('up-back')), h('div.btns', null, h('button.btn', { onclick: () => back('app') }, t('up-back-app')), h('button.btn', { onclick: () => back('system') }, t('up-back-system'))));
}

/* A sound that says something without anybody looking. */
let sound = null;
function tone(hertz, seconds, after = 0) {
  try {
    sound ||= new AudioContext(); sound.resume();
    const o = sound.createOscillator(), g = sound.createGain(), at = sound.currentTime + after;
    o.frequency.value = hertz; g.gain.setValueAtTime(0, at); g.gain.linearRampToValueAtTime(.5, at + .02); g.gain.setValueAtTime(.5, at + seconds - .05); g.gain.linearRampToValueAtTime(0, at + seconds);
    o.connect(g).connect(sound.destination); o.start(at); o.stop(at + seconds);
  } catch { /* no sound here */ }
}

/* Everything on this machine, to be tried by hand. */
async function testPane(box) {
  const row = name => { const small = h('small'), el = h('div.row.lit.warn', null, h('div.name', null, name, small)); return { el, set: (text, good) => { small.textContent = text; el.classList.toggle('warn', !good); } }; };
  const act = (r, label, go) => { r.el.append(h('button.btn', { onclick: go }, label)); return r; };
  const touch = act(row(t('te-touch')), t('te-start'), async () => {
    const r = await touchTest(); touch.set((r.missing ? t('te-touch-part', { n: r.missing }) : t('te-touch-all')) + ' ' + t('te-fingers', { n: r.fingers }), !r.missing);
  });
  touch.set(t('te-touch-hint'));
  const noise = act(row(t('te-sound')), t('te-play'), () => { [523, 659, 784].forEach((f, i) => tone(f, .4, i * .5)); noise.set(t('te-sound-hint'), true); });
  noise.set(t('te-sound-hint'));
  const keys = { volume: row(t('te-key-volume')), brightness: row(t('te-key-brightness')) };
  for (const k of Object.values(keys)) k.set(t('te-press'));
  const heardKey = e => { if (!here(box)) return removeEventListener('level', heardKey); keys[e.detail].set(t('te-works'), true); };
  addEventListener('level', heardKey);
  const has = Object.fromEntries(['wifi', 'wired', 'usb', 'serial', 'can', 'light'].map(k => [k, row(k === 'can' ? 'CAN / ISOBUS' : t({ wifi: 'm-wifi', wired: 'wired-cards' }[k] || 'te-' + k))]));
  const ports = h('div'); let shown = '[]';
  const cell = row(t('te-battery')), care = row(t('te-care'));
  const look = async () => {
    const m = await api('test');
    for (const k of ['wifi', 'wired']) has[k].set(m[k] ? t('te-there') : t('te-none'), m[k]);
    for (const k of ['usb', 'serial', 'can']) has[k].set(m[k].length ? joined(m[k]) : t('te-nothing'), m[k].length);
    if (m.canSilent) has.can.set(joined(m.can) + ' · ' + t('cb-silent'));
    if (JSON.stringify(m.canPorts) !== shown) {
      shown = JSON.stringify(m.canPorts);
      ports.replaceChildren(...m.canPorts.map(p => h('div.row', null, h('div.name', null, t('cb-port', { port: p.name }), h('small', null, t('cb-hint'))), toggle(p.on, on => save({ can: on ? p.id : '' })))));
    }
    has.light.set(m.light === null ? t('te-none') : own(Math.round(m.light) + ' lx'), m.light !== null);
    cell.el.hidden = care.el.hidden = !m.battery;
    if (!m.battery) return;
    const b = m.battery, hm = n => Math.floor(n) + ':' + String(Math.floor(n * 60) % 60).padStart(2, '0');
    cell.set([own((state.battery ? state.battery.percent : '?') + '%'), b.health ? t('te-health', { percent: b.health }) : '', b.watts ? t('te-draw', { watts: b.watts }) : '', b.hours ? t('te-lasts', { time: hm(b.hours) }) : ''].filter(Boolean).join(' · '), !b.health || b.health >= 60);
    care.set(t(m.care ? 'te-can' : 'te-cannot'), m.care);
  };
  await look();
  box.append(h('p.hint', null, t('te-hint')), touch.el, noise.el, keys.volume.el, keys.brightness.el, cell.el, care.el, has.usb.el, has.serial.el, has.can.el, ports, has.light.el, has.wifi.el, has.wired.el);
  const timer = setInterval(() => { if (!here(box)) return clearInterval(timer); look().catch(() => { /* next time */ }); }, 2500);
}
/* The whole screen in fields that turn green under the finger. */
function touchTest() {
  return new Promise(done => {
    const el = $('touch'), wide = Math.round(innerWidth / 70), high = Math.round(innerHeight / 70), down = new Set();
    let last = performance.now(), fingers = 0;
    el.style.gridTemplate = `repeat(${high},1fr) / repeat(${wide},1fr)`;
    el.replaceChildren(...Array.from({ length: wide * high }, () => h('i')));
    const mark = e => {
      last = performance.now();
      if (e.type === 'pointerup' || e.type === 'pointercancel') return down.delete(e.pointerId);
      if (e.type === 'pointerdown') { down.add(e.pointerId); fingers = Math.max(fingers, down.size); }
      if (!down.has(e.pointerId)) return;
      for (const p of e.getCoalescedEvents ? [...e.getCoalescedEvents(), e] : [e]) { const c = document.elementFromPoint(p.clientX, p.clientY); if (c && c.parentNode === el) c.className = 'on'; }
    };
    const kinds = ['pointerdown', 'pointermove', 'pointerup', 'pointercancel'];
    for (const k of kinds) el.addEventListener(k, mark);
    el.hidden = false;
    const timer = setInterval(() => {
      const missing = el.querySelectorAll('i:not(.on)').length;
      if (missing && performance.now() - last < 5000) return;
      clearInterval(timer); el.hidden = true; el.replaceChildren(); for (const k of kinds) el.removeEventListener(k, mark);
      done({ missing, fingers });
    }, 300);
  });
}

/* One kind of fault: what, how often, and when the last time. */
const dayAndTime = s => new Date(s * 1000).toLocaleString('sv-SE', { dateStyle: 'short', timeStyle: 'short', timeZone: state.settings.timezone });
const faultWhen = r => t('fr-when', { count: r.count, when: dayAndTime(r.time) });
const FAULT_LINKS = { gps: 'cc-gps', rtk: 'fr-rtk', ntrip: 'rd-ntrip', steer: 'cc-steer', machine: 'cc-machine', imu: 'cc-imu' };
function faultRow(r) {
  const time = Math.floor((r.seconds || 0) / 60) + ':' + String((r.seconds || 0) % 60).padStart(2, '0');
  const text = { hot: 'warn-hot', full: 'warn-full' }[r.what] || 'fr-' + r.what;
  return h('div.row', null, h('div.name', null, t(text, { name: r.what === 'lost' ? t(FAULT_LINKS[r.name]) : r.name, time }),
    h('small', null, faultWhen(r))));
}

async function servicePane(box) {
  const text = h('pre', { dir: 'ltr' }), access = h('div'), remote = h('div');
  const load = async unit => { try { text.textContent = (await api('logs?unit=' + unit)).text; text.scrollTop = text.scrollHeight; } catch (e) { text.textContent = errText(e); } };
  function drawAccess(login) {
    access.replaceChildren(...(state.service || login ? [h('div.note', null, t('sv-active'))] : []), ...(login ? [h('p', null, t('sv-login')), h('p.big', { dir: 'ltr' }, login.user + '  ' + login.password)] : []),
      h('div.btns', null, state.service || login ? h('button.btn', { onclick: () => busy('', async () => { await job('service-off'); state.service = false; drawAccess(); }) }, t('sv-off'))
        : h('button.btn', { onclick: () => busy('', async () => { const r = await job('service-on'); state.service = true; drawAccess(r); }) }, t('sv-on'))));
  }
  function drawRemote() {
    const r = state.remote;
    strip();
    remote.replaceChildren(...(r ? [h('div.note', null, t('rh-active')), r.online ? '' : h('div.note.bad', null, t('rh-offline')),
      field(t('rh-id'), '', h('span.big', { dir: 'ltr' }, r.id.replace(/\B(?=(\d{3})+$)/g, '\u00a0'))), field(t('wifi-password'), '', h('span.big', { dir: 'ltr' }, r.password))] : []),
      h('div.btns', null, r ? h('button.btn', { onclick: () => busy('', async () => { await job('remote-off'); state.remote = null; drawRemote(); }) }, t('sv-off'))
        : h('button.btn', { onclick: () => busy('', async () => { state.remote = await job('remote-on'); drawRemote(); }) }, t('sv-on'))));
  }
  drawRemote();
  drawAccess();
  let told = JSON.stringify(state.remote);
  const timer = setInterval(() => {
    if (!here(box)) return clearInterval(timer);
    const now = JSON.stringify(state.remote); if (now !== told && $('cover').hidden) { told = now; drawRemote(); }
  }, 1000);
  const faults = h('div', null, h('p.hint', null, '…'));
  let days = 3;
  const record = [h('h2', null, t('rc-title')), h('p.hint', null, t('rc-hint')), field(t('rc-days'), '', seg([[1, '1'], [3, '3'], [30, '30']], days, v => { days = v; })),
    h('div.btns', null, h('button.btn.main', { onclick: () => busy('', async bar => t('usb-logs-done', await job('usb-record', { days }, (_, f) => bar('', f)))) }, t('rc-save')),
      h('button.btn', { onclick: () => busy('', async () => { await api('mark', {}); return t('rc-marked'); }) }, t('rc-mark')))];
  if (state.reports) record.push(h('h2', null, t('gu-data')), h('p.hint', null, t('gu-data-hint')), reportsField());
  box.append(...record, h('h2', null, t('fr-title')), h('p.hint', null, t('fr-hint')), faults, h('h2', null, t('rh-title')), h('p.hint', null, t('rh-hint')), remote, h('h2', null, t('sv-access')), h('p.hint', null, t('sv-access-hint')), access, h('h2', null, t('pi-title')), h('p.hint', null, t('pi-hint')), pinField(), h('h2', null, t('sv-logs')),
    seg(['program', 'system', 'network', 'screen', 'kernel'].map(k => [k, t('sv-' + k)]), 'program', load), text,
    h('div.btns', null, h('button.btn', { onclick: () => busy('', async () => t('usb-logs-done', await job('usb-logs'))) }, t('sv-save-logs'))));
  const info = h('div'); box.append(h('h2', null, t('ma-title')), info);
  api('report').then(r => faults.replaceChildren(...(r.rows.length ? r.rows.map(faultRow) : [h('div.note.good', null, t('fr-none'))])), e => faults.replaceChildren(h('div.note.bad', null, errText(e))));
  await load('program');
  const m = await api('machine'), gb = n => (n / 1e9).toFixed(n < 1e10 ? 1 : 0) + '\u00a0GB', line = (key, v) => v ? field(t(key), '', h('span', { dir: 'ltr' }, v)) : '';
  info.append(line('ma-model', m.model), line('ma-cpu', m.cpu), line('ma-memory', m.memory && gb(m.memory)), line('ma-disk', gb(m.free) + ' / ' + gb(m.size)),
    line('ma-temp', m.temperature !== null && m.temperature + '\u00a0°C'), line('ma-up', Math.floor(m.uptime / 3600) + ':' + String(Math.floor(m.uptime / 60) % 60).padStart(2, '0')));
}

function pinField() {
  const set = async on => {
    let pin = '';
    if (on) {
      if (!(pin = await pinPad(t('pi-new')))) return false;
      const again = await pinPad(t('pi-again'));
      if (again !== pin) { if (again) message(t('pi-differ'), true); return false; }
    }
    try { await job('pin', { pin }); state.pin = on; return true; } catch (e) { message(errText(e), true); return false; }
  };
  return field(t('pi-set'), '', toggle(state.pin, set));
}

async function power(what) { working(''); try { await api('power', { what }); } catch (e) { message(errText(e), true); } }
async function powerPane(box) {
  const b = (key, danger, act) => h('button.btn.' + (danger ? 'danger' : 'main'), { onclick: () => confirmDialog(t(key), t('pw-q'), t(key), danger, act) }, t(key));
  box.append(h('div.btns', null, b('pw-app', false, async () => { try { await api('restart-app', {}); show('program'); } catch (e) { message(errText(e), true); } }),
    b('pw-restart', false, () => power('restart')), b('pw-off', true, () => power('off'))), h('p.hint', null, t('pw-hint')),
    state.battery ? field(t('po-set'), t('po-hint'), seg([[0, t('never')], ...[2, 5, 15, 30].map(n => [n, t('po-min', { n })])], state.settings.poweroff, poweroff => save({ poweroff }))) : '',
    state.care ? field(t('bc-set'), t('bc-hint'), toggle(state.settings.care, care => save({ care }))) : '');
}

/* ---- machines that work one field together (docs/TOGETHER.md). The program knows and does it all; this page
   asks once a second, shows it, and hands the others' places and strips to the map in the program's page. */
let team = null, seen = {}, joining = 0, news = '';
async function teamPoll() {
  for (;;) {
    let wait = team ? 10000 : 2000;         // soon again until the program answers
    if (state && state.app && !state.live) {
      try {
        const r = await api('together', { do: 'status', seen });
        team = r; tellLook();
        if (r.on && r.friends.length || r.pair || teamDraw.size) wait = 1000;
        if (frame && beats) frame.contentWindow.postMessage({ together: r.on ? r.friends : [] }, new URL(PROGRAM).origin);
        news = r.news || news;
        if (news && $('cover').hidden) { message(t('to-news', { name: news })); news = ''; }
      } catch { team = null; }
    }
    for (const draw of teamDraw) draw();
    // A strip that waits for its rest is not kept waiting.
    await Promise.race([sleep(wait), new Promise(r => { joining = r; })]);
  }
}
const teamDraw = new Set();
async function teamDo(what, args) {
  team = await api('together', { do: what, ...args }); news = team.news || news;
  if (joining) joining(); for (const draw of teamDraw) draw();
}
const teamTry = async (what, args) => { try { await teamDo(what, args); return true; } catch (e) { message(errText(e), true); return false; } };

async function togetherPane(box) {
  const first = await api('together', { do: 'status' }); team = first;
  const list = h('div'), name = h('input', { type: 'text', maxLength: 40, value: first.name, autocomplete: 'off' });
  const relay = h('input', { type: 'text', maxLength: 200, value: first.relay, autocomplete: 'off', placeholder: 'https://….workers.dev', dir: 'ltr' });
  const keep = (el, key) => { const go = async () => { if (!team || el.value.trim() !== team[key]) await teamTry('set', { [key]: el.value }); }; el.addEventListener('enter', go); el.addEventListener('change', go); return el; };
  const on = toggle(first.on, v => teamTry('set', { on: v })), note = h('div.note', { hidden: true });
  box.append(h('p.hint', null, t('to-hint')), field(t('to-on'), t('to-on-hint'), on), field(t('to-name'), t('to-name-hint'), keep(name, 'name')),
    h('h2', null, t('to-machines')), note, list,
    h('div.btns', null, h('button.btn', { onclick: showCode }, t('to-show')), h('button.btn', { onclick: enterCode }, t('to-enter'))),
    h('h2', null, t('to-more')), field(t('to-off'), t('to-off-hint'), toggle(first.switch_off, v => teamTry('set', { switch_off: v }))),
    field(t('to-relay'), t('to-relay-hint'), keep(relay, 'relay')));
  let shown = '';
  const draw = () => {
    if (!box.isConnected) return teamDraw.delete(draw);
    if (!team || !team.friends) return;
    on.classList.toggle('on', team.on);
    note.hidden = !team.on || team.has_relay && (team.linked || !team.friends.length);
    note.textContent = t(team.has_relay ? 'to-no-link' : 'to-no-relay');
    const now = JSON.stringify([team.on, team.place, team.friends.map(f => ({ ...f, machine: 0, age: 0, strips: 0 }))]);
    if (now === shown) return;
    shown = now;
    list.replaceChildren(...team.friends.length ? team.friends.map(friendRow) : [h('p.hint', null, t('to-nobody'))]);
  };
  teamDraw.add(draw); draw(); joining && joining();
}
function friendRow(f) {
  const btn = (key, act, cls) => h('button.btn' + (cls || ''), { onclick: act }, t(key)), acts = []; let extra = '';
  if (f.online && f.field) {
    if (f.joined) acts.push(btn('to-leave', () => teamTry('leave', { id: f.id })));
    else if (team.place && f.near) acts.push(btn('to-join', () => teamTry('join', { id: f.id }), '.main'));
    if (f.asking === 'busy') extra = t('to-getting', { percent: f.progress });
    else if (!team.place && f.here) extra = t('to-open', { field: f.here });
    else if (!team.place) acts.push(btn('to-get', () => teamTry('field', { id: f.id }), '.main'));
    else if (!f.near) extra = t('to-far');
  }
  if (f.asking === 'failed') extra = t('to-get-failed');
  const what = !team.on ? '' : !f.online ? t('to-offline') : !f.field ? t('to-no-field') : t(f.joined ? 'to-with' : 'to-works', { field: f.field });
  return h('div.row.lit' + (f.joined && f.online ? '' : '.warn'), null, h('div.name', null, own(f.name), h('small', null, what), f.online && f.field ? h('small', null, own(f.work)) : '', extra ? h('small.told', null, extra) : ''),
    ...acts, btn('to-forget', () => confirmDialog(t('to-forget'), t('to-forget-q', { name: f.name }), t('to-forget'), true, () => teamTry('forget', { id: f.id }))));
}
/* One shows a code, the other types it, once and for all. */
async function showCode() {
  try { await teamDo('pair-show'); } catch (e) { return message(errText(e), true); }
  const code = team.pair.code.replace(/(.{4})(?=.)/g, '$1\u00a0'), left = h('p.hint');
  dialog(h('h1', null, t('to-show')), h('p', null, t('to-show-hint')), h('p.big', { dir: 'ltr' }, code), left,
    h('div.btns', null, h('button.btn', { onclick: () => { teamDraw.delete(draw); closeDialog(); teamTry('pair-end'); } }, t('cancel'))));
  const draw = () => {
    if (!left.isConnected) return teamDraw.delete(draw);
    if (paired(draw)) return;
    left.textContent = team && team.pair ? t(team.linked ? 'to-waiting' : 'to-no-link') + ' ' + minutes(team.pair.left) : '';
  };
  teamDraw.add(draw); draw();
}
function enterCode() {
  const code = h('input', { type: 'text', maxLength: 16, autocomplete: 'off', dir: 'ltr' });
  const go = async () => {
    try { await teamDo('pair-enter', { code: code.value }); } catch (e) { return message(errText(e), true); }
    working(t('to-looking'));
    const began = performance.now();
    const draw = () => {
      if ($('cover').hidden) return teamDraw.delete(draw);
      if (paired(draw)) return;
      // The program was started anew and knows nothing of it, or it does not come back: no box without an end.
      if (!(team && team.pair) && performance.now() - began > (team ? 5000 : 90000)) { teamDraw.delete(draw); message(t('to-late'), true); }
    };
    teamDraw.add(draw);
  };
  code.addEventListener('enter', go);
  dialog(h('h1', null, t('to-enter')), h('p', null, t('to-enter-hint')), field(t('sh-code'), '', code),
    h('div.btns', null, h('button.btn', { onclick: closeDialog }, t('cancel')), h('button.btn.main', { onclick: go }, t('ok'))));
  code.focus();
}
function paired(draw) {
  const p = team && team.pair;
  if (!p || p.state === 'wait') return false;
  teamDraw.delete(draw); api('together', { do: 'pair-end' }).catch(() => {});
  message(p.state === 'done' ? t('to-paired', { name: p.with }) : t('to-late'), p.state !== 'done');
  return true;
}

/* ---- installer */
function installer() {
  const root = $('install'); root.hidden = false; $('strip').hidden = true; $('system').hidden = true;
  const page = (...c) => { root.replaceChildren(h('div', null, ...c)); root.scrollTop = 0; };
  const gb = n => Math.round(n / 1e9) + ' GB';
  const name = d => joined([d.model || d.disk, gb(d.size)]);
  const about = d => joined([d.windows ? t('in-windows') : d.agopenos ? t('in-agopenos') : d.parts ? t('in-parts', { n: d.parts }) : t('in-empty'), d.usb ? t('in-usb') : '', d.small ? t('in-small') : '', d.disk]);
  const choice = (label, hint, act, cls) => h('button.row' + (cls || ''), { onclick: act }, h('div.name', null, label, h('small', null, hint)));

  async function home() {
    let disks = []; try { disks = (await api('disks')).disks; } catch { /* shown on the next page */ }
    page(h('h1', null, t('in-title')), h('div.btns', null, languageButton(async l => {
        choosing = state.settings.language = l; await language(l); home();
        try { await job('settings', { language: l, ...zoneGuess() }); } catch { /* another job is running */ }
        if (choosing === l) choosing = '';
      })),
      h('h2', null, t('in-what')), choice(t('in-install'), t('in-install-hint'), () => choose('install')),
      disks.some(d => d.agopenos) ? choice(t('in-repair'), t('in-repair-hint'), () => choose('repair')) : null,
      choice(t('in-try'), t('in-try-hint'), () => { trying = true; root.hidden = true; $('strip').hidden = false; strip(); program(); }));
    if (choosing) root.querySelector('.lang').focus();
  }
  const zoneGuess = () => HOME[lang] ? { timezone: HOME[lang][0], country: HOME[lang][1] } : {};
  async function choose(mode) {
    page(h('div.spin'));
    let disks; try { disks = (await api('disks')).disks; } catch (e) { return failed(e); }
    if (mode === 'repair') disks = disks.filter(d => d.agopenos);
    page(h('h1', null, t(mode === 'repair' ? 'in-disk-repair' : 'in-disk')),
      disks.some(d => !d.small) ? null : h('div.note', null, t('in-no-disk')),
      disks.map(d => { const r = choice(name(d), about(d), () => sure(mode, d)); r.disabled = d.small; return r; }),
      h('div.btns', null, h('button.btn', { onclick: home }, t('back')), h('button.btn', { onclick: () => choose(mode) }, t('wifi-scan'))));
  }
  function sure(mode, d) {
    const erase = mode === 'install';
    const btn = h('button.btn.hold.' + (erase ? 'danger' : 'main'), null, h('i'), h('span', null, t(erase ? 'in-hold' : 'in-hold-repair')));
    let timer = 0;
    btn.addEventListener('pointerdown', e => {
      e.preventDefault(); btn.classList.add('go');
      clearTimeout(timer); timer = setTimeout(() => btn.isConnected && go(mode, d), 3000);     // one, however many fingers there are
    });
    for (const ev of ['pointerup', 'pointerleave', 'pointercancel']) btn.addEventListener(ev, () => { btn.classList.remove('go'); clearTimeout(timer); });
    page(h('h1', null, erase ? t('in-sure') : t('in-repair')), h('div.row.pick', null, h('div.name', null, name(d), h('small', null, about(d)))),
      h('div.note' + (erase ? '.bad' : ''), null, t(erase ? 'in-sure-text' : 'in-sure-repair')), h('div.btns', null, h('button.btn', { onclick: () => choose(mode) }, t('back')), btn));
  }
  async function go(mode, d) {
    const label = h('p', null, t('in-prepare')), bar = h('i');
    page(h('h1', null, name(d)), label, h('div.bar', null, bar), h('div.note', null, t('in-wait')));
    try {
      const r = await job('install', { mode, disk: d.disk, size: d.size, serial: d.serial }, (step, f) => { label.textContent = t('in-' + step); bar.style.width = f * 100 + '%'; });
      page(h('h1', null, t('in-ready')), h('div.note.good', null, t('in-ready-text')), r.data === false ? h('div.note.bad', null, t('fr-disk')) : '', h('div.btns', null, h('button.btn.main', { onclick: () => power('restart') }, t('in-restart'))));
    } catch (e) { failed(e); }
  }
  function failed(e) {
    page(h('h1', null, t('in-failed')), h('div.note.bad', null, errText(e)), h('div.btns', null, h('button.btn', { onclick: home }, t('back')),
      h('button.btn', { onclick: () => busy('', async () => t('usb-logs-done', await job('usb-logs'))) }, t('sv-save-logs'))));
  }
  home();
}

document.addEventListener('contextmenu', e => e.preventDefault());
setInterval(clock, 5000);
poll();
teamPoll();
levels();
