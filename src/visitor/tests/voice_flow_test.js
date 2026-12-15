/* voice_flow_test.js - unit 71 (26 Oct 2026, visitor page v0.7.1): the voice part of visitor.js, run in Node with a stand-in browser.
   Unit 73 (visitor page v0.7.2): the microphone inside the question box, swapped with the send arrow as the visitor types; listening
   shown in the box with a live level; the page's language sent as the fallback and the detected one used for the question; the
   words heard, tapped, back in the box. 71's checks kept; those the new page changes are rewritten on purpose, each saying so.
   Unit 75 (visitor page v0.7.3): both ways to ask, always - the microphone and the send arrow both in the box (the microphone first,
   the arrow the form's default button), the arrow inactive (aria-disabled) while the box is empty; Enter sends a typed question (the
   browser's implicit submission, played here by b.enter: a click on the form's first submit button); a tap on the inactive arrow puts
   the cursor in the box. 73's checks that swapped the controls are rewritten on purpose, each saying so.
   The real file's voice part (from its "v0.7.3 (26 Oct 2026, unit 75)" comment to the end) runs against a fake page (the question card,
   the answer card), a fake microphone fed with simulated levels, a fake audio context, a fake audio element and a fake fetch; virtual
   time. Nothing reaches the network. One JSON line per check ({"name", "ok", "detail"}); test_voice.py runs it where Node.js is
   installed and counts each line as a check.
       node voice_flow_test.js [path to visitor.js]                                                                                  */
'use strict';
const fs = require('fs'), vm = require('vm'), path = require('path');
const FILE = process.argv[2] || path.join(__dirname, '..', 'app', 'static', 'visitor.js');
const SRC = fs.readFileSync(FILE, 'utf8');
const MARK = '/* v0.7.3 (26 Oct 2026, unit 75)';
const VOICE = SRC.indexOf(MARK) >= 0 ? SRC.slice(SRC.indexOf(MARK)) : '';
const results = [];
function check(name, ok, detail) { results.push({ name: name, ok: !!ok, detail: ok ? '' : String(detail === undefined ? '' : detail).slice(0, 400) }); }
const MSGS = { voice_listening: 'Listening... ask your question.', voice_working: 'Writing down your words...', voice_too_long: 'Too long.',
  voice_no_speech: "I didn't catch that - tap to try again.", voice_blocked: 'The microphone is not available.', voice_rec_none: 'Recognition not available.',
  voice_none: 'Voice not available.', voice_stop: 'Stop', voice_speak: 'Ask by voice' };
const FRAME_MS = 2048 / 48000 * 1000;

// ---------------------------------------------------------------- a small stand-in DOM
function simple(el, part) {
  const m = part.match(/^([a-zA-Z]*)((?:#[\w-]+|\.[\w-]+|\[[^\]]+\])*)$/);
  if (!m) throw new Error('selector ' + part);
  if (m[1] && el.tagName !== m[1].toUpperCase()) return false;
  for (const b of (m[2].match(/#[\w-]+|\.[\w-]+|\[[^\]]+\]/g) || [])) {
    if (b[0] === '#') { if (el.id !== b.slice(1)) return false; }
    else if (b[0] === '.') { if (!el.classList.contains(b.slice(1))) return false; }
    else {
      const mm = b.match(/^\[([\w-]+)(?:=["']?([^"'\]]*)["']?)?\]$/), v = el.getAttribute(mm[1]);
      if (v === null || (mm[2] !== undefined && v !== mm[2])) return false;
    }
  }
  return true;
}
function matchSel(el, sel) {
  const parts = sel.trim().split(/\s+/);
  if (!simple(el, parts[parts.length - 1])) return false;
  let e = el.parentNode;
  for (let i = parts.length - 2; i >= 0; i--) {
    while (e && e.tagName && !simple(e, parts[i])) e = e.parentNode;
    if (!e || !e.tagName) return false;
    e = e.parentNode;
  }
  return true;
}
class El {
  constructor(tag, attrs, doc) {
    this.tagName = tag.toUpperCase(); this.attrs = {}; this.children = []; this.parentNode = null; this._text = ''; this.value = '';
    this.hidden = false; this.ownerDocument = doc; this.submissions = []; const cls = new Set();
    this.readOnly = false; this.focused = false; this.style = { props: {}, setProperty(k, v) { this.props[k] = String(v); } };
    this.classList = { add: c => cls.add(c), remove: c => cls.delete(c), contains: c => cls.has(c), _s: cls };
    for (const k in (attrs || {})) this.setAttribute(k, attrs[k]);
  }
  setAttribute(k, v) {
    v = String(v);
    if (k === 'class') { this.classList._s.clear(); v.split(/\s+/).filter(Boolean).forEach(c => this.classList._s.add(c)); return; }
    if (k === 'hidden') { this.hidden = true; return; }
    if (k === 'value') { this.value = v; return; }
    this.attrs[k] = v;
  }
  getAttribute(k) { if (k === 'class') return [...this.classList._s].join(' '); if (k === 'value') return this.value; return k in this.attrs ? this.attrs[k] : null; }
  hasAttribute(k) { return k in this.attrs || (k === 'hidden' && this.hidden); }
  removeAttribute(k) { delete this.attrs[k]; if (k === 'hidden') this.hidden = false; }
  get id() { return this.attrs.id || ''; }
  get name() { return this.attrs.name || ''; }
  appendChild(c) { c.parentNode = this; this.children.push(c); return c; }
  get textContent() { return this._text + this.children.map(c => c.textContent).join(''); }
  set textContent(v) { this._text = String(v); this.children = []; }
  matches(sel) { return sel.split(',').some(s => matchSel(this, s)); }
  closest(sel) { let e = this; while (e && e.tagName) { if (e.matches(sel)) return e; e = e.parentNode; } return null; }
  querySelectorAll(sel) { const out = []; const walk = e => { for (const c of e.children) { if (c.matches(sel)) out.push(c); walk(c); } }; walk(this); return out; }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
  click() { this.ownerDocument._event('click', this); }
  focus() { this.focused = true; if (this.ownerDocument) this.ownerDocument.active = this; }
  setSelectionRange() {}
  removeChild(c) { const i = this.children.indexOf(c); if (i >= 0) this.children.splice(i, 1); c.parentNode = null; return c; }
  requestSubmit(sub) {
    const ev = this.ownerDocument._event('submit', this, { submitter: sub });
    if (!ev.defaultPrevented) {
      const data = {}; for (const i of this.querySelectorAll('input')) data[i.name] = i.value;
      this.submissions.push(data); this.ownerDocument.log.push('submit');
    }
  }
}
class Doc {
  constructor(log) { this.log = log; this.listeners = {}; this.root = new El('html', {}, this); this.active = null; }
  get documentElement() { return this.root; }
  createElement(t) { return new El(t, {}, this); }
  getElementById(id) { return this.root.querySelector('#' + id); }
  querySelector(s) { return this.root.querySelector(s); }
  querySelectorAll(s) { return this.root.querySelectorAll(s); }
  addEventListener(t, f) { (this.listeners[t] = this.listeners[t] || []).push(f); }
  dispatchEvent(ev) { for (const f of (this.listeners[ev.type] || [])) f(ev); return !ev.defaultPrevented; }
  _event(type, target, extra) {
    const ev = Object.assign({ type: type, target: target, defaultPrevented: false, preventDefault() { this.defaultPrevented = true; } }, extra || {});
    if (type === 'click') this.log.push('click:' + (target.id || target.getAttribute('class')));
    this.dispatchEvent(ev);
    if (type === 'click' && !ev.defaultPrevented && target.tagName === 'BUTTON' && (target.getAttribute('type') || 'submit') === 'submit') {
      const f = target.closest('form'); if (f) f.requestSubmit(target);
    }
    return ev;
  }
}

// ---------------------------------------------------------------- the stand-in browser around the page
function browser(o) {
  o = o || {};
  const log = [], reqs = [], audios = [], procs = [], timers = [], blobs = {};
  let now = 0, urlN = 0;
  const doc = new Doc(log);
  const h = (t, a, parent) => { const e = new El(t, a, doc); (parent || doc.root).appendChild(e); return e; };
  doc.root.setAttribute('lang', o.page || 'en');                   /* the page in English unless a check says otherwise */
  const main = h('main'), slot = h('div', { id: 'answer-slot' }, main), card = h('section', { class: 'ask-card' }, main);
  const form = h('form', { class: 'ask', id: 'askf', method: 'post', action: '/ask#answer' }, card);
  h('input', { type: 'hidden', name: 'lang', value: o.formLang || 'auto' }, form);
  const field = h('div', { class: o.voiceOff ? 'field' : 'field has-voice' }, form);             /* v0.7.3: both controls, the microphone first */
  const q = h('input', { id: 'q', name: 'q', type: 'text', placeholder: 'Ask a question' }, field);
  let mic = null, vstatus = null;
  if (!o.voiceOff) {
    mic = h('button', { type: 'button', id: 'micb', class: 'mic', 'aria-pressed': 'false', 'data-msgs': JSON.stringify(MSGS), 'data-max': '15', hidden: '' }, field);
    h('span', { class: 'b-l' }, mic)._text = 'Ask by voice';
    h('span', { class: 'lvl' }, field);
    vstatus = h('span', { id: 'vstatus', class: 'visually-hidden', role: 'status' }, field);
  }
  const askb = h('button', { type: 'submit', id: 'askb', class: 'send' }, field); h('span', { class: 'b-l' }, askb)._text = 'Ask';   /* v0.7.3: the arrow last, the default button */
  h('p', { id: 'q-hint', class: 'q-hint' }, form);
  const track = { stop() { log.push('mic-stop'); } };
  const stream = { getTracks: () => [track] };
  const w = {};
  w.window = w; w.document = doc; w.Promise = Promise; w.URLSearchParams = URLSearchParams; w.Blob = Blob; w.JSON = JSON;
  w.btoa = s => Buffer.from(s, 'binary').toString('base64');
  w.setTimeout = (f, ms) => { const t = { id: timers.length + 1, at: now + (ms || 0), f: f, done: false }; timers.push(t); return t.id; };
  w.clearTimeout = id => { const t = timers.find(x => x.id === id); if (t) t.done = true; };
  w.URL = { createObjectURL: b => { const u = 'blob:' + (++urlN); blobs[u] = b; return u; }, revokeObjectURL: () => {} };
  const tag = u => (blobs[u] && blobs[u].part) || (blobs[u] ? 'silence' : String(u));
  w.fetch = (url, opt) => {
    const body = Object.fromEntries(new URLSearchParams(String(opt.body)));
    reqs.push({ url: url, body: body, at: now }); log.push('fetch:' + url + (body.part ? ':' + body.part : ''));
    if (url === '/voice/text') {
      const j = o.recognised === undefined ? { ok: true, text: 'Quels sont les horaires ?', lang: 'fr', detected: 'fr-FR' } : o.recognised;   /* Speech heard French */
      return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(j) });
    }
    const st = (o.speakStatus && o.speakStatus[body.part]) || 200;
    const b = new Blob(['ID3 ' + body.part]); b.part = body.part;
    return Promise.resolve({ ok: st === 200, status: st, blob: () => Promise.resolve(b) });
  };
  w.navigator = {
    mediaDevices: o.noMic ? undefined : { getUserMedia: () => { log.push('getUserMedia'); return o.denied ? Promise.reject(new Error('denied')) : Promise.resolve(stream); } },
    audioSession: { set type(v) { log.push('session:' + v); } }
  };
  w.AudioContext = function () {
    this.sampleRate = 48000; this.state = 'running'; this.destination = {};
    this.resume = () => Promise.resolve();
    this.close = () => { log.push('ac-close'); this.state = 'closed'; return Promise.resolve(); };
    this.createMediaStreamSource = () => ({ connect() {}, disconnect() {} });
    this.createScriptProcessor = n => { const p = { n: n, onaudioprocess: null, connect() {}, disconnect() {} }; procs.push(p); return p; };
    log.push('ac-new');
  };
  w.Audio = function () {
    const a = this; let src = ''; audios.push(a);
    Object.defineProperty(a, 'src', { get: () => src, set: v => { src = v; log.push('src:' + tag(v)); w.setTimeout(() => { if (a.oncanplaythrough) a.oncanplaythrough(); }, 50); } });
    a.setAttribute = () => {}; a.load = () => {}; a.pause = () => log.push('pause');
    a.play = () => {
      log.push('play:' + tag(src) + '@' + Math.round(now));
      if (o.blockPlay && tag(src) !== 'silence') { const e = new Error('blocked'); e.name = 'NotAllowedError'; return Promise.reject(e); }
      return Promise.resolve();
    };
    a.end = () => { if (a.onended) a.onended(); };
  };
  const b = { w: w, doc: doc, log: log, reqs: reqs, audios: audios, procs: procs, form: form, q: q, askb: askb, mic: mic, field: field,
              vstatus: vstatus, slot: slot, t: () => now, h: h };
  b.type = text => { q.value = text; doc._event('input', q); };                                  /* the visitor types (or empties the box) */
  b.enter = () => {                                    /* v0.7.3: Enter or a phone's Send key in the box - the browser's implicit submission: a click on the form's default button (its first submit button) */
    const d = form.querySelectorAll('button').filter(x => (x.getAttribute('type') || 'submit') === 'submit')[0];
    if (d && !d.hasAttribute('disabled')) d.click();
  };
  b.lang = () => form.querySelector('input[name=lang]').value;
  w.__mnarVoiceTest = api => { b.api = api; };
  b.advance = ms => {
    const until = now + ms;
    for (;;) {
      const due = timers.filter(t => !t.done && t.at <= until).sort((x, y) => x.at - y.at)[0];
      if (!due) break;
      now = due.at; due.done = true; due.f();
    }
    now = until;
  };
  b.flush = () => new Promise(r => setImmediate(r)).then(() => new Promise(r => setImmediate(r)));
  b.feed = async plan => {                           // [[level, ms], ...] - frames of 2048 samples at 48 kHz, time moving with them
    let stopAt = null;
    for (const [lv, ms] of plan) {
      const n = Math.round(ms / FRAME_MS);
      for (let i = 0; i < n; i++) {
        const p = procs[procs.length - 1];
        if (!p || !p.onaudioprocess) return stopAt;
        const x = new Float32Array(2048); for (let k = 0; k < x.length; k++) x[k] = k % 2 ? -lv : lv;
        b.advance(FRAME_MS);
        const had = log.includes('mic-stop');
        p.onaudioprocess({ inputBuffer: { getChannelData: () => x } });
        if (!had && log.includes('mic-stop')) stopAt = now;
      }
    }
    return stopAt;
  };
  b.answer = (opts2) => {                             // the answer card, as the page draws it
    slot.children = [];
    const sec = h('section', Object.assign({ id: 'answer', class: 'answer-card answered' }, opts2.voice ? { 'data-asked': 'voice' } : {}), slot);
    const p = h('p', { class: 'asked' }, sec);
    if (opts2.voice) { p.setAttribute('class', 'asked asked-voice'); const e = h('button', { type: 'button', class: 'asked-q asked-edit', 'data-lang': 'fr' }, p); e._text = 'Quels sont les horaires ?'; }   /* v0.7.2: the words heard, a quiet button */
    const f = h('form', { class: 'voice', method: 'post', action: '/voice/speak', 'data-parts': String(opts2.parts || 2) }, sec);
    for (const [k, v] of [['text', 'The museum is open today. Last entry is at 17:15.'], ['lang', 'en'], ['exp', '9999999999'], ['sig', 'sig'], ['answer_id', 'a1b2c3']])
      h('input', { type: 'hidden', name: k, value: v }, f);
    const lb = h('button', { type: 'submit', class: 'listen', 'aria-pressed': 'false', 'data-listen': 'Listen', 'data-stop': 'Stop' }, f); h('span', {}, lb)._text = 'Listen';
    h('p', { class: 'voice-none', hidden: '' }, f);
    return f;
  };
  b.event = type => doc.dispatchEvent({ type: type, defaultPrevented: false, preventDefault() {} });
  vm.createContext(w);
  vm.runInContext(VOICE, w, { filename: 'visitor.js (voice part)' });
  return b;
}
const idx = (log, x) => log.findIndex(e => e === x || e.startsWith(x));
function wavSeconds(b64) {
  const buf = Buffer.from(b64.replace(/-/g, '+').replace(/_/g, '/'), 'base64');
  return buf.length > 44 && buf.toString('ascii', 0, 4) === 'RIFF' ? buf.readUInt32LE(40) / 2 / buf.readUInt32LE(24) : -1;
}

(async function () {
  check('the voice part of visitor.js is there (v0.7.3) [73: rewritten on purpose - the version] [75: rewritten on purpose - the version]', VOICE.length > 1000, 'marker not found');
  if (!VOICE) { finish(); return; }
  // ------------------------------------------------------------ 1 the level check, alone
  const api = browser().api;
  function run(plan, opts) {
    const v = api.Vad(opts); let t = 0;
    for (const [lv, ms] of plan) { const n = Math.round(ms / FRAME_MS); for (let i = 0; i < n; i++) { t += FRAME_MS; const r = v.feed(lv, FRAME_MS); if (r) return { end: r, at: t, began: v.began() }; } }
    return { end: '', at: t, began: v.began() };
  }
  const a = run([[0.002, 600], [0.09, 400], [0.004, 170], [0.09, 600], [0.003, 3000]]);
  check('the level check: silence after speech ends listening about a second after the last word (speech 0.6 s to 1.77 s)',
        a.end === 'speech' && Math.abs(a.at - (1770 + 1000)) <= 2 * FRAME_MS, JSON.stringify(a));
  const pause = run([[0.002, 400], [0.09, 900], [0.003, 800], [0.09, 700], [0.002, 3000]]);
  check('the level check: a pause to think (0.8 s) does not cut the visitor off; listening ends about a second after the second part',
        pause.end === 'speech' && Math.abs(pause.at - (400 + 900 + 800 + 700 + 1000)) <= 2 * FRAME_MS, JSON.stringify(pause));
  const s = run([[0.002, 9000]]);
  check('the level check: silence alone ends listening at about 5 s, nothing heard', s.end === 'none' && Math.abs(s.at - 5000) <= FRAME_MS, JSON.stringify(s));
  const blip = run([[0.002, 500], [0.3, 43], [0.002, 8000]]);
  check('the level check: a click (one slice) is not speech - nothing heard, ends at about 5 s', blip.end === 'none' && Math.abs(blip.at - 5000) <= FRAME_MS, JSON.stringify(blip));
  const noisy = run([[0.03, 1000], [0.15, 1200], [0.03, 3000]]);
  check("the level check: in a noisy room (the room's level learnt as it goes) speech is heard and listening ends about a second after it",
        noisy.end === 'speech' && Math.abs(noisy.at - 3200) <= 2 * FRAME_MS, JSON.stringify(noisy));
  const long = run([[0.1, 20000]]);
  check('the level check: someone who never stops is cut at 15 s, heard', long.end === 'speech' && Math.abs(long.at - 15000) <= FRAME_MS, JSON.stringify(long));
  const quick = run([[0.08, 1500], [0.002, 3000]]);
  check('the level check: speech from the first slice (no pause after the tap) is heard; ends about a second after it',
        quick.end === 'speech' && Math.abs(quick.at - 2500) <= 2 * FRAME_MS, JSON.stringify(quick));
  check('the level check: where the speech began (the recording sent starts half a second before it)', Math.abs(a.began - 600) <= FRAME_MS, String(a.began));
  check('usable words: two letters or digits in any script - "?", "***", "a", "؟" are not; "Hi", "几点", "¿Qué?" are',
        !api.usable('?') && !api.usable('***') && !api.usable('a') && !api.usable(' ؟ ') && !api.usable('') && api.usable('Hi') && api.usable('几点') && api.usable('¿Qué?'));

  // ------------------------------------------------------------ 2 one tap, and the question is sent
  let b = browser();
  b.mic.click(); await b.flush();
  check('one tap: listening starts (the microphone asked for; "Listening..." in the box itself and said aloud; the box held while it listens; the button says Stop); the player is unlocked during the tap, before the microphone [73: rewritten on purpose - the box shows the state, no line under it] [75: rewritten on purpose - the send arrow stays where it is (nothing else moves) and the microphone shows its stop square (.rec)]',
        b.log.includes('getUserMedia') && b.vstatus.textContent === MSGS.voice_listening && b.q.getAttribute('placeholder') === MSGS.voice_listening
        && b.q.readOnly === true && b.field.classList.contains('listening') && b.mic.getAttribute('aria-pressed') === 'true' && !b.mic.hidden && !b.askb.hidden && b.mic.classList.contains('rec')
        && b.mic.querySelector('.b-l').textContent === 'Stop' && idx(b.log, 'play:silence') >= 0 && idx(b.log, 'play:silence') < idx(b.log, 'getUserMedia'),
        b.log.join(' '));
  let lvSeen = [];
  const _sp = b.field.style.setProperty.bind(b.field.style);
  b.field.style.setProperty = (k, v) => { if (k === '--lv') lvSeen.push(Number(v)); _sp(k, v); };
  let stopAt = await b.feed([[0.002, 500], [0.09, 1200], [0.003, 2000]]);
  await b.flush(); await b.flush();
  const tx = b.reqs.find(r => r.url === '/voice/text');
  check('listening ends by itself about a second after the speech; the microphone is released at once (the track stopped, the recording\'s audio closed, the phone back to playback)',
        stopAt !== null && Math.abs(stopAt - 2700) <= 2 * FRAME_MS && b.log.includes('ac-close') && b.log.includes('session:playback')
        && b.mic.getAttribute('aria-pressed') === 'false', String(stopAt) + ' ' + b.log.join(' '));
  check('the recording sent: 16 kHz WAV from half a second before the speech to the end of listening, with the page\'s language (en) as the fallback only - no language menu [73: rewritten on purpose - 71 sent the language chosen beside the microphone]',
        tx && tx.body.lang === 'en' && Math.abs(wavSeconds(tx.body.audio) - (0.5 + 1.2 + 1.0)) <= 0.12, tx ? wavSeconds(tx.body.audio) + ' ' + tx.body.lang : 'no request');
  check('the box shows the voice\'s level while it listens (a gold line under the words, --lv up to 1 with the speech) and lets it go when listening ends; the box is free again',
        lvSeen.some(v => v >= 0.5) && lvSeen.some(v => v < 0.1) && b.field.style.props['--lv'] === '0' && !b.field.classList.contains('listening') && b.q.readOnly === false,
        JSON.stringify(lvSeen.slice(0, 40)));
  check('the words heard are sent at once in the language Speech detected (fr) while the page is in English, with no Ask press: the question form goes with q = the words, lang = fr, via = voice; the visitor tapped once [73: rewritten on purpose - the language is the detected one]',
        b.form.submissions.length === 1 && b.form.submissions[0].q === 'Quels sont les horaires ?' && b.form.submissions[0].lang === 'fr'
        && b.form.submissions[0].via === 'voice' && b.log.filter(e => e.startsWith('click:')).length === 1 && !b.log.includes('click:askb'),
        JSON.stringify(b.form.submissions) + ' ' + b.log.filter(e => e.startsWith('click:')).join(' '));

  b = browser(); b.mic.click(); await b.flush();
  stopAt = await b.feed([[0.002, 7000]]); await b.flush();
  check("silence alone: listening ends at about 5 s with \"I didn't catch that - tap to try again\" in the box and said aloud, the microphone back for the retry; the microphone released; nothing sent [75: rewritten on purpose - the send arrow stays, inactive (the box is empty)]",
        stopAt !== null && Math.abs(stopAt - 5000) <= 2 * FRAME_MS && b.vstatus.textContent === MSGS.voice_no_speech && b.q.getAttribute('placeholder') === MSGS.voice_no_speech
        && !b.mic.hidden && !b.askb.hidden && b.askb.getAttribute('aria-disabled') === 'true' && !b.mic.classList.contains('rec') && !b.reqs.length && !b.form.submissions.length,
        String(stopAt) + ' ' + b.vstatus.textContent + ' ' + b.reqs.length);

  for (const [rec, why] of [[{ ok: false, reason: 'no_speech', message: MSGS.voice_no_speech }, 'nothing recognised'], [{ ok: true, text: ' ? ', lang: 'fr' }, 'recognised but not usable']]) {
    b = browser({ recognised: rec }); b.mic.click(); await b.flush();
    await b.feed([[0.002, 300], [0.09, 900], [0.002, 1500]]); await b.flush(); await b.flush();
    check('empty recognition is never sent (' + why + '): no question, the retry line shown', !b.form.submissions.length && b.vstatus.textContent === MSGS.voice_no_speech,
          JSON.stringify(b.form.submissions) + ' ' + b.vstatus.textContent);
  }

  b = browser(); b.mic.click(); await b.flush();
  await b.feed([[0.002, 300], [0.09, 800]]);
  b.mic.click(); await b.flush(); await b.flush();
  check('a tap while listening ends it early: the microphone released at once, the words sent', b.log.includes('mic-stop') && b.form.submissions.length === 1, b.log.join(' '));

  b = browser({ denied: true }); b.mic.click(); await b.flush();
  check('the microphone refused: "The microphone is not available" and the button back to its label; nothing sent',
        b.vstatus.textContent === MSGS.voice_blocked && b.mic.getAttribute('aria-pressed') === 'false' && !b.form.submissions.length);

  // ------------------------------------------------------------ 3 the answer, read aloud
  b = browser(); b.mic.click(); await b.flush();
  await b.feed([[0.002, 400], [0.09, 1000], [0.002, 1500]]); await b.flush(); await b.flush();
  let f = b.answer({ voice: true, parts: 2 });
  b.event('mnar:answer'); await b.flush(); await b.flush();
  const beforeLoad = b.log.filter(e => e.startsWith('play:first')).length;
  b.advance(60); await b.flush();
  const pFirst = idx(b.log, 'play:first');
  b.audios[0].end(); await b.flush(); await b.flush(); b.advance(60); await b.flush();
  const pRest = idx(b.log, 'play:rest');
  const speakReqs = b.reqs.filter(r => r.url === '/voice/speak');
  check('the answer to a voice question plays as it arrives, with no other tap, only after the microphone was released (track stopped, audio closed)',
        pFirst > 0 && idx(b.log, 'mic-stop') < pFirst && idx(b.log, 'ac-close') < pFirst, b.log.join(' '));
  check('the first sentence is asked for first and spoken before the rest; both asked for at once, so the rest is ready when the first ends',
        speakReqs.length === 2 && speakReqs[0].body.part === 'first' && speakReqs[1].body.part === 'rest' && pFirst > 0 && pRest > pFirst
        && idx(b.log, 'fetch:/voice/speak:rest') < pFirst, b.log.join(' '));
  check('each clip plays once it is loaded (its load event), never before', beforeLoad === 0 && pFirst > 0, b.log.join(' '));
  check('the same player plays the unlock, the first sentence and the rest (one audio element)', b.audios.length === 1, String(b.audios.length));
  check('no AI disclosure is asked for: the read-aloud requests carry the answer\'s words and part only',
        speakReqs.every(r => !('first' in r.body) && r.body.text === 'The museum is open today. Last entry is at 17:15.'), JSON.stringify(speakReqs.map(r => r.body)));
  b.event('mnar:asking'); await b.flush();
  check('a new question stops the answer being read', b.log.includes('pause'), b.log.join(' '));

  b = browser();
  f = b.answer({ voice: false, parts: 2 });
  b.event('mnar:answer'); await b.flush(); await b.flush(); b.advance(1000); await b.flush();
  const quiet = !b.reqs.length && !b.log.some(e => e.startsWith('play:'));
  b.doc._event('submit', f); await b.flush(); await b.flush(); b.advance(60); await b.flush();
  const lFirst = idx(b.log, 'play:first');
  b.audios[0].end(); await b.flush(); await b.flush(); b.advance(60); await b.flush();
  check('a typed question\'s answer is not read unless asked; Listen reads it through the same player and path - unlocked by its tap, first sentence then the rest',
        quiet && idx(b.log, 'play:silence') >= 0 && idx(b.log, 'play:silence') < lFirst && idx(b.log, 'play:rest') > lFirst && b.audios.length === 1, b.log.join(' '));

  b = browser(); f = b.answer({ voice: false, parts: 1 });
  b.doc._event('submit', f); await b.flush(); await b.flush(); b.advance(60); await b.flush();
  check('a one-sentence answer is read in one clip (part=all)', b.reqs.length === 1 && b.reqs[0].body.part === 'all' && idx(b.log, 'play:all') > 0, b.log.join(' '));

  b = browser({ speakStatus: { rest: 204 } }); f = b.answer({ voice: false, parts: 2 });
  b.doc._event('submit', f); await b.flush(); await b.flush(); b.advance(60); await b.flush(); b.audios[0].end(); await b.flush(); await b.flush(); b.advance(60); await b.flush();
  check('no rest to read (204): the first sentence plays and the player stops cleanly', idx(b.log, 'play:first') > 0 && idx(b.log, 'play:rest') < 0
        && f.querySelector('.voice-none').hidden && f.querySelector('button.listen').getAttribute('aria-pressed') === 'false', b.log.join(' '));

  b = browser({ speakStatus: { first: 503, rest: 503 } }); f = b.answer({ voice: false, parts: 2 });
  b.doc._event('submit', f); await b.flush(); await b.flush();
  check('Speech failing: the "voice not available" line shows under the text answer, Listen back to its label', !f.querySelector('.voice-none').hidden
        && f.querySelector('button.listen').getAttribute('aria-pressed') === 'false', b.log.join(' '));

  b = browser({ blockPlay: true }); b.mic.click(); await b.flush();
  await b.feed([[0.002, 300], [0.09, 900], [0.002, 1500]]); await b.flush(); await b.flush();
  f = b.answer({ voice: true, parts: 2 }); b.event('mnar:answer'); await b.flush(); await b.flush(); b.advance(60); await b.flush(); await b.flush();
  check('a browser that still holds the sound back: no error line, the Listen button is there to tap', f.querySelector('.voice-none').hidden
        && f.querySelector('button.listen').getAttribute('aria-pressed') === 'false', b.log.join(' '));

  // ------------------------------------------------------------ 4 v0.7.2: one control inside the box; the words heard, tapped
  b = browser(); f = b.answer({ voice: true, parts: 2 });
  const words = b.doc.querySelector('.asked-edit');
  b.form.appendChild(new El('input', { type: 'hidden', name: 'via', value: 'voice' }, b.doc));   /* the voice question's own field, still there */
  b.event('mnar:answer'); await b.flush();
  if (words) { words.click(); await b.flush(); }
  check('the words heard, tapped: they go back into the box to correct and send, in the language they were heard in (lang = fr), as a typed question now (no via); the send arrow active and the box has the focus [73: rewritten on purpose - "Ask again" is gone] [75: rewritten on purpose - the microphone stays beside the arrow]',
        !!words && b.q.value === 'Quels sont les horaires ?' && b.lang() === 'fr' && !b.form.querySelector('input[name=via]') && !b.askb.hidden && b.askb.getAttribute('aria-disabled') === null && !b.mic.hidden
        && b.q.focused && !b.log.includes('getUserMedia'), b.q.value + ' ' + b.lang() + ' ' + b.log.join(' '));
  b = browser();
  const st = () => [b.mic.hidden, b.askb.hidden, b.askb.getAttribute('aria-disabled')];
  const t0 = st(); b.type('When');
  const t1 = st(); b.type('');
  const t2 = st(); b.type('   ');
  const t3 = st();
  check('both ways to ask, always: the microphone and the send arrow both show, typed or empty; the arrow inactive (aria-disabled) while the box is empty, active as soon as the visitor types, inactive again when the box is emptied (spaces count as empty) [75: rewritten on purpose - 73 swapped one control for the other]',
        JSON.stringify([t0, t1, t2, t3]) === JSON.stringify([[false, false, 'true'], [false, false, null], [false, false, 'true'], [false, false, 'true']]), JSON.stringify([t0, t1, t2, t3]));
  b = browser(); b.type('When does the museum open?'); b.enter(); await b.flush();
  check("v0.7.3 Enter (or a phone keyboard's Send key) sends a typed question: the send arrow is the form's default button, so the browser's implicit submission clicks it and the question goes as typed (no via) - the microphone, a plain button, never takes it",
        b.form.submissions.length === 1 && b.form.submissions[0].q === 'When does the museum open?' && !('via' in b.form.submissions[0]) && b.log.includes('click:askb')
        && !b.log.includes('getUserMedia'), JSON.stringify(b.form.submissions) + ' ' + b.log.join(' '));
  b = browser(); b.q.focused = false; b.askb.click(); b.enter(); await b.flush();
  check('v0.7.3 the inactive arrow (the box empty): a tap or Enter sends nothing and listens to nothing - the cursor goes to the box',
        !b.form.submissions.length && b.q.focused === true && !b.log.includes('getUserMedia'), JSON.stringify(b.form.submissions) + ' ' + b.log.join(' '));
  b = browser(); b.type('Opening hours?'); b.askb.click(); await b.flush();
  check('v0.7.3 the active arrow: a tap sends the typed question', b.form.submissions.length === 1 && b.form.submissions[0].q === 'Opening hours?',
        JSON.stringify(b.form.submissions));
  b = browser({ voiceOff: true });
  const off = [b.askb.hidden, b.doc.getElementById('micb')]; b.type('x'); b.type('');
  check('with the voice off the box shows only the send arrow, typed or empty', off[0] === false && off[1] === null && b.askb.hidden === false, JSON.stringify(off));
  b = browser({ noMic: true });
  check('a browser that cannot record: no microphone, the send arrow only', b.mic.hidden === true && b.askb.hidden === false, JSON.stringify([b.mic.hidden, b.askb.hidden]));
  b = browser({ formLang: 'de' }); b.mic.click(); await b.flush();
  await b.feed([[0.002, 300], [0.09, 900], [0.002, 1500]]); await b.flush(); await b.flush();
  const txd = b.reqs.find(r => r.url === '/voice/text');
  check("the fallback sent is the visitor's own choice of answer language where they made one (de), else the page's", txd && txd.body.lang === 'de', txd ? txd.body.lang : 'no request');
  b = browser({ recognised: { ok: true, text: 'Opening hours?', lang: 'en', detected: '' } }); b.mic.click(); await b.flush();
  await b.feed([[0.002, 300], [0.09, 900], [0.002, 1500]]); await b.flush(); await b.flush();
  check("nothing detected: the question goes in the language the page answers with (the server's reply, here the page's own: en)",
        b.form.submissions.length === 1 && b.form.submissions[0].lang === 'en' && b.form.submissions[0].via === 'voice', JSON.stringify(b.form.submissions));
  b.q.value = ''; b.event('mnar:answer'); await b.flush();
  check('after the answer the question card is drawn anew with an empty box: the next question is one tap - the microphone shows again, the send arrow inactive [75: rewritten on purpose - 73 hid the arrow; it stays, inactive while the box is empty]',
        !b.mic.hidden && !b.askb.hidden && b.askb.getAttribute('aria-disabled') === 'true', JSON.stringify([b.mic.hidden, b.askb.hidden, b.askb.getAttribute('aria-disabled')]));
  finish();
})().catch(e => { check('the test ran to the end', false, e && e.stack); finish(); });

function finish() {
  for (const r of results) process.stdout.write(JSON.stringify(r) + '\n');
  const bad = results.filter(r => !r.ok).length;
  process.stdout.write(JSON.stringify({ summary: true, ok: results.length - bad, failed: bad }) + '\n');
  process.exitCode = bad ? 1 : 0;
}
