/* The page under fingers: a browser without a window, touched as a screen is, in front of tests/mock.py.

   node tests/touch.mjs [orders]       only that part. CHROME: the browser; MOCK: what starts the pretend server */
import { spawn } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { createServer } from 'node:http';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const sleep = ms => new Promise(r => setTimeout(r, ms));
const mock = (process.env.MOCK || 'python3 tests/mock.py').split(' ');
const bad = [];
const check = (name, ok, more) => { console.log((ok ? 'ok    ' : 'FAIL  ') + name + (ok ? '' : ': ' + JSON.stringify(more))); if (!ok) bad.push(name); };

/* What stands in the program's place: its page as far as our script in it needs it, with the script itself, and in the place of
   AgOpenAI's deeds.js one that writes down what it is asked. */
const PROGRAM = port => `<!doctype html><script>
  let connState = 'connected', iHoldControl = true, config = { autosteer: { nudgeDistance: 20 }, display: {} }, scene = { flags: [1, 2] }, statusBar = null, appInfo = null, toastMsg = '';
  let tick = { op: { autoSteer: false }, tools: {} }, lastTick = { speed: 0 };
  const sent = [], transport = { send: c => sent.push(c) }, isMetric = () => true, asked = [];
  function hostText(msg) { return 'de: ' + msg; }
  function showHostToast(msg) { toastMsg = hostText(msg); }
  const AgronikaDeeds = { make: o => ({ now: () => (o.linked() ? { steer: !!o.tick().op.autoSteer, step: o.config().autosteer.nudgeDistance, flags: o.flags(), mine: o.mine() } : null),
    act: async (id, more) => { asked.push([id, more]); if (id === 'flag') await new Promise(() => {}); o.send(id); showHostToast('No headland defined'); return { done: id.startsWith('steer'), why: 'failed', said: o.said().text }; } }) };
</script><script>${readFileSync('build/agopenweb-aow-language.js', 'utf8').replace('localhost:5180', 'localhost:' + port)}</script>`;

async function screen(port, args, work) {
  const home = mkdtempSync(join(tmpdir(), 'aow-touch-')), instead = 'http://localhost:' + (+port + 100);
  const program = createServer((_, r) => { r.setHeader('Content-Type', 'text/html'); r.end(PROGRAM(port)); }).listen(+port + 100, 'localhost');
  const server = spawn(mock[0], [...mock.slice(1), ...args], { env: { ...process.env, AOW_PORT: port, MOCK_PROGRAM: instead + '/' }, stdio: ['ignore', 'pipe', 'inherit'] });
  const browser = spawn(process.env.CHROME || 'google-chrome', ['--headless=new', '--remote-debugging-pipe', '--user-data-dir=' + home, '--no-first-run',
    '--touch-events=enabled', '--window-size=1280,800', 'about:blank'], { stdio: ['ignore', 'ignore', 'ignore', 'pipe', 'pipe'] });
  const waits = new Map(), errors = []; let id = 0, session, heard = '', inside = 0;       // inside: where the program's page runs
  browser.stdio[4].on('data', d => {
    const parts = (heard += d).split('\0'); heard = parts.pop();
    for (const m of parts.map(p => JSON.parse(p))) {
      if (m.id) { waits.get(m.id)(m.result || m); waits.delete(m.id); }
      else if (m.method === 'Runtime.executionContextCreated') { if (m.params.context.origin === instead && m.params.context.auxData.isDefault) inside = m.params.context.id; }
      else if (m.method === 'Runtime.exceptionThrown') errors.push(m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text);
    }
  });
  const send = (method, params = {}) => new Promise(r => { waits.set(++id, r); browser.stdio[3].write(JSON.stringify({ id, method, params, sessionId: session }) + '\0'); });
  const js = async (text, where = {}) => {
    const r = await send('Runtime.evaluate', { expression: text, awaitPromise: true, returnByValue: true, ...where });
    if (r.exceptionDetails) throw new Error(text + '\n' + (r.exceptionDetails.exception?.description || r.exceptionDetails.text));
    return r.result.value;
  };
  const until = async (what, most = 8000) => { for (let end = Date.now() + most; Date.now() < end; await sleep(100)) if (await js(what)) return true; return false; };
  const touch = (type, ...points) => send('Input.dispatchTouchEvent', { type, touchPoints: points });
  const middle = el => js(`(() => { const e = ${el}; if (!e.closest('#osk')) e.scrollIntoView({ block: 'center' }); const r = e.getBoundingClientRect(); return { x: r.x + r.width / 2, y: r.y + r.height / 2 }; })()`);
  const tap = async el => { await touch('touchStart', { ...await middle(el), id: 1 }); await sleep(70); await touch('touchEnd'); await sleep(150); };
  const choose = (n, value) => js(`(() => { const s = document.querySelectorAll('#pane select')[${n}]; s.value = ${JSON.stringify(value)}; s.dispatchEvent(new Event('change')); })()`);
  try {
    await new Promise((done, no) => { server.stdout.once('data', done); server.once('exit', no); });
    const target = await send('Target.createTarget', { url: 'about:blank' });
    session = (await send('Target.attachToTarget', { targetId: target.targetId, flatten: true })).sessionId;
    await send('Runtime.enable'); await send('Page.enable'); await send('Page.setBypassCSP', { enabled: true });      // the program is at another address here
    await send('Emulation.setDeviceMetricsOverride', { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false });
    await send('Emulation.setTouchEmulationEnabled', { enabled: true, maxTouchPoints: 5 }); await send('Emulation.setFocusEmulationEnabled', { enabled: true });
    // SENT: what the page asked for. NOW: what the state says instead, such as how bright it is outside, whatever the hour is.
    await send('Page.addScriptToEvaluateOnNewDocument', { source: `window.SENT = []; window.NOW = { light: 1 }; window.UPDATE = null; { const real = fetch; window.fetch = async (to, how) => {
      const r = await real(to, how), json = more => r.json().then(j => new Response(JSON.stringify({ ...j, ...more }), { status: r.status }));
      if (how && how.body) SENT.push([to.split('/api/')[1], JSON.parse(how.body)]);
      return to.endsWith('/api/state') ? json(NOW) : UPDATE && to.endsWith('/api/job/update') ? json({ state: 'done', result: UPDATE }) : r; }; }` });
    await send('Page.navigate', { url: `http://localhost:${port}/?k=mock` });
    if (!await until(`typeof state !== 'undefined' && !!state`, 20000)) throw new Error('the page does not come up');
    await work({ js, until, tap, touch, middle, choose, errors, page: text => js(text, { contextId: inside }) });
  } catch (e) {
    check(`${work.name} ran to its end`, false, String(e).slice(0, 600));
  } finally {
    server.kill(); browser.kill(); program.close(); await sleep(500);
    try { rmSync(home, { recursive: true, force: true, maxRetries: 5 }); } catch { /* the browser still has it open */ }
  }
}

async function installer({ js, until, tap, touch, middle }) {
  const title = () => js(`$('install').querySelector('h1')?.textContent`), button = text => `[...document.querySelectorAll('#install button')].find(b => b.textContent.includes(${text}))`;
  await until('!!' + button(`t('in-install')`)); await tap(button(`t('in-install')`));
  await until('!!' + button(`'Samsung'`)); await tap(button(`'Samsung'`));
  await until(`!!document.querySelector('.hold')`);
  const at = await middle(`document.querySelector('.hold')`), sure = await title();
  await touch('touchStart', { ...at, id: 1 });
  await touch('touchStart', { ...at, id: 1 }, { ...at, x: at.x + 30, id: 2 });
  await sleep(150); await touch('touchEnd');
  await sleep(3500);
  check('a short touch with two fingers does not erase the disk', await title() === sure, await title());
  await touch('touchStart', { ...at, id: 1 }); await sleep(100);
  await js(`document.querySelector('#install .btns .btn').click()`);        // "Back" by another hand
  await sleep(3500); await touch('touchEnd');
  check('nor does a page that was left', await title() !== undefined && !await js(`!!$('install').querySelector('.bar')`), await title());
}

async function system({ js, until, tap, choose, errors }) {
  const open = async pane => { await js(`closeDialog(); pane = '${pane}'; show('system')`); await until(`!!$('pane').querySelector('input,select,button')`); await sleep(400); };
  const text = n => `document.querySelectorAll('#pane input[type=text]')[${n}]`, key = c => `[...document.querySelectorAll('#osk button')].find(b => b.textContent === ${c})`;
  const settings = () => js(`api('state').then(s => s.settings)`), team = () => js(`api('together', { do: 'status' })`);

  await js(`save({ timezone: 'Europe/Budapest' })`); await open('region');
  const shown = () => js(`[...document.querySelectorAll('#pane select')].slice(0, 2).map(s => s.value).join('/').replace(/^[^/]+\\//, '')`);
  await sleep(3500);      // the page looks at the state meanwhile
  for (const area of ['Africa', 'Europe']) {
    await choose(0, area); await sleep(1500);
    const saved = (await settings()).timezone;
    check(`the city that is shown is the one that is kept (${area})`, saved.startsWith(area) && await shown() === saved, [await shown(), saved]);
  }

  await js(`save({ auto: true, brightness: 100, dim: 40 }).then(() => { NOW.light = 0; })`); await until('state.light === 0');
  await js(`show('program'); quick()`); await sleep(300);
  const slider = `document.querySelector('#dialog input[type=range]')`, level = () => js(`${slider}.dataset.level + '=' + ${slider}.value`);
  check('at night the slider is the night one', await level() === 'dim=40', await level());
  await tap(`document.querySelector('#dialog .switch')`); await sleep(1500);
  check('without the automatic it is that of the day', await level() === 'brightness=100', await level());
  await tap(`document.querySelector('#dialog .switch')`); await sleep(1500);
  check('and back', await level() === 'dim=40', await level());
  await js(`NOW.light = 1; closeDialog()`);

  await open('together');
  await js(`window.below = []; addEventListener('click', e => { if (!e.target.closest('#osk')) below.push(e.target.outerHTML.slice(0, 80)); }, true)`);
  await tap(text(0)); for (const c of ['x', 'y']) await tap(key(`'${c}'`));
  await js('below = []');
  await tap(key(`t('ok')`)); await sleep(700);
  check('the OK of the keyboard does not press what is under it', !(await js('below')).length && await js(`$('osk').hidden`), await js('below'));
  check('and keeps what was typed', (await team()).name.endsWith('xy'), (await team()).name);
  await tap(text(0)); await tap(key(`'z'`)); await tap(`document.querySelector('#pane p')`); await sleep(700);
  check('a name is kept without the OK, too', /x?z?y?z?$/.exec((await team()).name)[0].includes('z'), (await team()).name);       // where the finger puts it
  errors.length = 0;
  await js(`team = null; ${text(0)}.dispatchEvent(new Event('enter'))`); await sleep(700);
  check('a name typed while the program starts again is no error', !errors.length, errors);

  await js(`closeDialog(); sendFields(['x']); document.querySelector('#dialog input').value = '1234567'`);
  await tap(`document.querySelector('#dialog .btn.main')`); await sleep(500);
  check('a code that is too short is told', await js(`!!document.querySelector('#dialog .note.bad')`), await js(`$('dialog').textContent`));
}

async function told({ js, until, tap }) {
  const open = async pane => { await js(`closeDialog(); pane = '${pane}'; show('system')`); await until(`!!$('pane').querySelector('button')`); await sleep(400); };
  const button = (where, key) => `[...document.querySelectorAll('${where} button')].find(b => b.textContent === t('${key}'))`, says = () => js(`$('dialog').textContent`);

  await open('usb'); await tap(button('#pane', 'usb-in-full')); await until(`!!document.querySelector('#dialog select')`);
  const offered = await js(`[...document.querySelectorAll('#dialog option')].map(o => o.textContent.replace(/[\u2068\u2069]/g, ''))`);
  check('it is asked which full backup, of when and of which machine', offered.join('|') === '2026-12-28 19:00|2026-12-22 07:30 · Fendt 724', offered);
  await js(`document.querySelector('#dialog select').selectedIndex = 1`); await tap(button('#dialog', 'usb-in-full')); await sleep(300);
  const asked = await js(`SENT.filter(s => s[0] === 'job/usb-import').pop()?.[1]`);
  check('and that one is brought back', asked?.what === 'full' && asked.from === 'AgOpenOS/backup_2026-12-22_07-30-00', asked);
  await until(`!!document.querySelector('#dialog .note')`);

  await js(`NOW.fell = { version: '27.1.1', fresh: true, of: 'system' }`); await until('!!state.fell'); await sleep(200);
  check('a version that did not start is shown on the strip', await js(`!$('st-warn').hidden`), 'hidden');
  await js(`closeDialog()`); await tap(`$('st-warn')`);
  check('and told', (await says()).includes('27.1.1'), await says());
  await js(`closeDialog()`); await sleep(200);
  check('once', await js(`$('st-warn').hidden`), 'still there');
  await open('update');
  check('and still on its page', await js(`[...document.querySelectorAll('#pane .note.bad')].some(n => n.textContent.includes('27.1.1'))`), await js(`$('pane').textContent`));

  for (const [version, fell, good] of [['27.2.1', null, true], ['27.2.2', { version: '27.2.2', fresh: true, of: 'app' }, false],
      ['27.2.3', { version: '27.2.3', fresh: true, of: 'system' }, true]]) {
    await js(`NOW = { light: 1, app: true, appId: 'before' }; UPDATE = { version: '${version}' }`); await until(`state.appId === 'before'`); await open('update');
    await tap(button('#pane', 'up-usb')); await sleep(3500);
    check(`it waits for the program that was put on (${version})`, (await says()).includes(await js(`t('starting')`)), await says());
    await js(`Object.assign(NOW, { appId: 'after', fell: ${JSON.stringify(fell)} })`); await until(`!!document.querySelector('#dialog .note')`);
    check(good ? 'and says that it runs' : 'and says that it does not start', await says() === await js(`t('${good ? 'up-app-done' : 'up-fell'}', { version: '${version}' }) + t('ok')`), await says());
  }
  await js(`NOW = { light: 1, warn: ['full'] }; UPDATE = null`); await until(`state.warn.includes('full')`); await open('fields');
  await until(`document.querySelectorAll('#pane button.row').length > 2`); await tap(`document.querySelector('#pane button.row')`); await tap(button('#pane', 'fi-del')); await sleep(300);
  check('with a full storage a field that is deleted is gone, and that is said', (await says()).includes(await js(`t('fi-del-full')`)), await says());

  // The charge on the strip is a small battery, as full as the real one.
  const cell = async (percent, charging) => {
    await js(`NOW = { light: 1, battery: { percent: ${percent}, charging: ${charging} } }`);
    await until(`state.battery?.percent === ${percent} && state.battery.charging === ${charging}`);
    return js(`(() => { const b = $('st-battery'), at = e => (typeof e === 'string' ? b.querySelector(e) : e)?.getBoundingClientRect(), all = at(b);
      return { full: at('.full')?.width / at('.body')?.width, bolt: !!at('.bolt')?.width, low: getComputedStyle(b).color === getComputedStyle($('st-clock')).color ? 'no' : 'low', says: b.textContent.trim(),
        inside: [...b.children].every(e => at(e).left >= all.left && at(e).right <= all.right && at(e).top >= all.top && at(e).bottom <= all.bottom) }; })()`);
  };
  const [whole, half, last, plug] = [await cell(100, false), await cell(50, false), await cell(9, false), await cell(9, true)];
  check('the battery on the strip is as full as the real one', whole.full > .7 && Math.abs(half.full / whole.full - .5) < .05 && last.full > 0 && last.full < half.full / 3, [whole, half, last]);
  check('it says the number, too, and all of it is inside its button', whole.says === '100%' && last.says === '9%' && whole.inside && last.inside && plug.inside, [whole, last, plug]);
  check('nearly empty has another colour, and a plug is a lightning', whole.low === 'no' && last.low === 'low' && plug.low === 'no' && !whole.bolt && !last.bolt && plug.bolt, [whole, last, plug]);
  await agronika({ js, until });
}

/* Agronika's own page: what she speaks and hears with, and whether she answers to her name. What she heard with was changed for a better file, and the old one lies there still. */
async function agronika({ js, until }) {
  const name = await js(`t('m-agronika')`), menu = () => js(`[...document.querySelectorAll('#menu button')].map(b => b.textContent)`), text = () => js(`$('pane').innerText`);
  const dots = () => js(`[...document.querySelectorAll('.dot')].filter(d => !d.hidden).map(d => d.closest('button').id || d.parentElement.textContent)`);
  const open = async pane => { await js(`closeDialog(); show('system'); openPane('${pane}')`); await until(pane === 'region' ? `!!$('pane').querySelector('select')` : `$('pane').querySelectorAll('.field').length === 3`); };
  await js(`{ const real = fetch; window.ASKED = []; window.SPEECH = { strong: true, state: { state: 'idle' }, voice: { size: 63e6, there: true, credit: 'c', licence: 'l' }, hear: { size: 356e6, there: false, better: true, credit: 'c', licence: 'l' } };
    window.fetch = (to, how) => String(to).endsWith('/speech') ? (how.body && ASKED.push(JSON.parse(how.body)), Promise.resolve(new Response(JSON.stringify(SPEECH)))) : real(to, how);
    navigator.mediaDevices.enumerateDevices = async () => [{ kind: 'audioinput' }]; localStorage.removeItem('aoa-name'); }`);
  await js(`NOW = { ...NOW, newer: null, better: false, ask: false }`); await until('state.newer === null && state.better === false && !state.ask');
  await open('region');
  check('no dot as long as there is nothing new', !(await dots()).length, await dots());
  check('where the helper is not there, she has no page', !(await menu()).includes(name), await menu());
  await js(`NOW = { ...NOW, better: true, ask: true }`); await until('state.better && state.ask'); await open('region');
  check('Agronika has a page of her own in the menu, and nothing of her stands on another one', (await menu()).filter(m => m === name).length === 1 && !(await text()).includes(await js(`t('sp-hear')`)), await menu());
  check('a better hearing is told with a dot, and her page has one, too', JSON.stringify(await dots()) === JSON.stringify(['tab-system', name]), await dots());
  await open('agronika');
  const buttons = await js(`[...$('pane').querySelectorAll('.btn')].map(b => b.textContent)`), sw = `$('pane').querySelector('.switch')`;
  check('there it says why nothing is heard any more', (await text()).includes(await js(`t('sp-better')`)), await text());
  check('it can be fetched, or the old one deleted', JSON.stringify(buttons.slice(0, 2)) === JSON.stringify([await js(`t('fi-del')`), await js(`t('sp-get', { mb: 356 })`)]), buttons);
  check('without it she can not be called by her name, and it says what is missing', !await js(`!!${sw}`) && (await text()).includes(await js(`t('ag-name-first', { what: t('sp-hear') })`)), await text());
  await js(`$('pane').querySelector('.btn.main').click()`); await sleep(300);
  check('one touch fetches it', JSON.stringify(await js('ASKED')) === '[{"do":"fetch","what":"hear"}]', await js('ASKED'));
  await js(`Object.assign(SPEECH.hear, { there: true, better: false })`); await open('agronika');
  const kept = () => js(`localStorage.getItem('aoa-name')`), was = await js(`${sw}?.classList.contains('on')`);
  await js(`${sw}?.click()`); const on = await kept();
  await js(`${sw}?.click()`); const off = await kept();
  check('her name is switched on and off with one touch, and it is off until then', was === false && on === 'yes' && off === 'no', [was, on, off]);
  await js(`localStorage.setItem('aoa-name', 'yes')`);
  check('what was agreed to in her panel shows here, too', await until(`${sw}?.classList.contains('on')`, 4000));
  await js(`navigator.mediaDevices.enumerateDevices = async () => []`);
  check('with the microphone pulled out it says so, and can still be switched off', await until(`$('pane').innerText.includes(t('sp-no-mic')) && ${sw}?.classList.contains('on')`, 4000), await text());
  await js(`localStorage.removeItem('aoa-name')`);
}

/* "Switch the steering on": from the helper's panel into the program's page, and back what came of it. */
async function orders({ js, until, page }) {
  await js(`NOW = { light: 1, app: true, appId: 'one' }`);
  check('how things are in the program is known to the panel', await until(`how?.step === 20 && how.steer === false && how.flags === 2`), await js('how'));
  const [ours, its] = [await js('performance.timeOrigin + given'), await page(`performance.timeOrigin + performance.getEntriesByType('navigation')[0].responseStart`)];
  check('it is known to the moment when the program gave out its page', Math.abs(ours - its) < 1, [ours, its]);
  // The program has another start than the page knew. Was its page given out by that start, it stays; is it older, it is loaded again.
  await js(`(window.was = frame, Object.assign(NOW, { appId: 'two', appAge: 1000 }))`); await until(`state.appId === 'two'`, 5000);
  check('a page that the new start of the program gave out is not loaded a second time', await js('frame === was'), await js('performance.now() - given'));
  await js(`Object.assign(NOW, { appId: 'three', appAge: 0.1 })`); await until(`state.appId === 'three'`, 5000);
  check('one from before that start is', await js('frame !== was') && await until(`how?.step === 20`), await js('performance.now() - given'));
  const act = (id, more = '{ cm: null, until: Date.now() + 1500 }') => js(`act('${id}', ${more})`);
  check('an order goes to the program and its answer comes back', (await act('steer-on')).done === true, 'no');
  const no = await act('headland-on', '{ cm: 5, until: 123 }');
  check('what the program says to it comes along, in the words of the driver', no.done === false && no.said === 'de: No headland defined', no);
  check('with the length and the time it is wanted until', JSON.stringify((await page('asked')).at(-1)) === '["headland-on",{"cm":5,"until":123}]', await page('asked'));
  await page(`tick = { op: { autoSteer: true }, tools: {} }`);
  check('a change is known at once', await until('how.steer === true', 1000), await js('how'));
  const off = await js(`(async () => { window.flag = act('flag', { cm: null, until: Date.now() + 1500 }); const began = performance.now(); return [await act('steer-off', { cm: null, until: Date.now() + 1500 }), performance.now() - began]; })()`);
  check('"steering off" never waits for another order', off[0].done === true && off[1] < 1500 && (await page('asked')).at(-1)[0] === 'steer-off', off);
  const all = await js(`(async () => { const until = Date.now() + 1500; return Promise.all([flag, act('night', { cm: null, until }), act('steer-on', { cm: null, until })]); })()`);
  check('a program that does not answer is no "done"', all[0].why === 'link' && !all[0].done, all);
  check('whether an order may go beside another one the program says, and each gets its own answer', all[1].done === false && all[1].said === 'de: No headland defined' && all[2].done === true
    && JSON.stringify((await page('asked')).slice(-2).map(a => a[0])) === '["night","steer-on"]', [all, await page('asked')]);
  const before = (await page('asked')).length;
  await page(`connState = 'lost'`);
  check('while the program hears nothing for a moment its page is asked all the same: it knows how long to wait', await until('!now()', 3000) && (await act('steer-off')).done === true && (await page('asked')).length === before + 1, await page('asked'));
  const gone = await js(`(howAt = performance.now() - 6000, act('steer-on', { cm: null, until: Date.now() + 1500 }))`);
  check('a page that tells nothing any more is not asked', gone.why === 'link' && (await page('asked')).length === before + 1, [gone, await page('asked')]);
}

const only = process.argv[2], parts = [['5194', ['live'], installer], ['5195', [], system], ['5196', [], told], ['5197', [], orders]];
await Promise.all(parts.filter(p => !only || p[2].name === only).map(p => screen(...p)));
process.exit(bad.length ? 1 : 0);
