/* MNAR visitor guide - visitor.js v0.6.8 (14 Oct 2026). Progressive enhancement: the page works without this file (its forms post).
   With it:
   1. the progress state while the guide works (the gold line under the bar, "Looking it up…" on the Ask button);
   2. a question goes by fetch to the SAME POST /ask (origin lock, rate limit and shield unchanged) with X-Visitor-Fragment: answer;
      the answer is put in place, focus moves to it, and the address stays /ask?ref=<work> (history.replaceState) - no POST in the
      history, so Back never asks to resubmit;
   3. a language change keeps the visitor on the same page and asks the same question again in the new language: the question waits
      in THIS tab's sessionStorage for one page load and is removed the moment it is read - never in a URL, never sent anywhere but
      the POST body of /ask;
   4. "Was this useful?" says thank you in place (v0.6.8: with a word on what the answer is for) - the buttons go;
   5. v0.6.8: the unofficial translations of the titles on the page (and of the hours line) that the guide was still preparing when the
      page was drawn are read back from GET /titles (the process's memory only - titles it showed) and filled in; the originals stay.
   6.-8. v0.7.0 (unit 69), v0.7.1 (unit 71, one tap to ask by voice), v0.7.2 (unit 73, the voice in the question box, the language
      detected) and v0.7.3 (unit 75, both ways to ask, always): the guide's voice - see the second part of this file.
   No third party, no inline script, no eval: the page can carry a Content-Security-Policy of script-src 'self'. */
(function () {
  'use strict';
  var d = document;
  var KEY = 'mnar.reask';
  var FRESH_MS = 120000;
  var HEADER = { 'X-Visitor-Fragment': 'answer', 'Accept': 'text/html' };
  var busy = false;
  var canFetch = !!(window.fetch && window.URLSearchParams && window.FormData && window.history && history.replaceState &&
                    'content' in d.createElement('template'));

  function waiting(on) {
    d.body.classList.toggle('waiting', on);
    var slot = d.getElementById('answer-slot');
    if (slot) slot.setAttribute('aria-busy', on ? 'true' : 'false');
  }

  function buttonBusy(b, on) {
    if (!b) return;
    var label = b.id === 'askb' ? b.firstElementChild : null;
    if (on) {
      if (label && !b.hasAttribute('data-label')) { b.setAttribute('data-label', label.textContent); label.textContent = b.getAttribute('data-working') || label.textContent; }
      b.classList.add('busy');
      b.setAttribute('aria-disabled', 'true');
    } else {
      if (label && b.hasAttribute('data-label')) { label.textContent = b.getAttribute('data-label'); b.removeAttribute('data-label'); }
      b.classList.remove('busy');
      b.removeAttribute('aria-disabled');
    }
  }

  // the front door (hero, Plan your visit) steps aside once an answer is on screen - the same page the server draws after a post
  function front(show) {
    var parts = d.querySelectorAll('[data-front]');
    for (var i = 0; i < parts.length; i++) parts[i].hidden = !show;
    var main = d.querySelector('main');
    if (main) main.classList.toggle('lifted', show);
    d.body.classList.toggle('has-answer', !show);
  }

  function swapChildren(id, from) {
    var to = d.getElementById(id);
    if (!to || !from) return;
    while (to.firstChild) to.removeChild(to.firstChild);
    while (from.firstChild) to.appendChild(d.adoptNode(from.firstChild));
  }

  // the language entries keep the work that is on screen (the server draws them so for a page it renders itself)
  function relink(ref) {
    var links = d.querySelectorAll('a[data-lang]');
    for (var i = 0; i < links.length; i++) {
      var u = new URL(links[i].getAttribute('href'), location.href);
      u.pathname = '/ask';
      if (ref) u.searchParams.set('ref', ref); else u.searchParams.delete('ref');
      links[i].setAttribute('href', u.pathname + u.search);
    }
  }

  function place(html) {
    var t = d.createElement('template');
    t.innerHTML = html;
    var frag = t.content;
    var answer = frag.querySelector('#answer');
    var card = frag.querySelector('.ask-card');
    var oldCard = d.querySelector('main .ask-card');
    if (answer) {
      var ref = answer.getAttribute('data-ref') || '';
      front(false);
      swapChildren('answer-slot', frag.querySelector('#answer-slot'));
      swapChildren('keep-slot', frag.querySelector('#keep-slot'));
      history.replaceState(history.state, '', '/ask' + (ref ? '?ref=' + encodeURIComponent(ref) : ''));
      relink(ref);
    }
    if (card && oldCard) oldCard.parentNode.replaceChild(d.adoptNode(card), oldCard);
    var target = answer ? d.getElementById('answer') : d.querySelector('main .ask-card .notice');
    if (target) target.focus();
    fillTranslations(0);
    try { d.dispatchEvent(new CustomEvent('mnar:answer')); } catch (e) { /* v0.7.0: the voice reads it, where it can */ }
  }

  // v0.6.8: a title's unofficial translation (and the hours line's) the guide was still preparing - asked again a few times, then left
  var TR_DELAYS = [1200, 3500, 9000];
  function fillTranslations(attempt) {
    if (!window.fetch || !window.JSON) return;
    var lang = d.documentElement.getAttribute('lang') || 'en';
    var waiting = d.querySelectorAll('.title-tr[data-tr-ref][hidden]');
    var hours = d.querySelector('[data-tr-hours][data-tr-pending]');
    var refs = [];
    for (var i = 0; i < waiting.length; i++) {
      var r = waiting[i].getAttribute('data-tr-ref');
      if (r && refs.indexOf(r) < 0) refs.push(r);
    }
    if ((!refs.length && !hours) || attempt >= TR_DELAYS.length) return;
    setTimeout(function () {
      fetch('/titles?lang=' + encodeURIComponent(lang) + '&refs=' + encodeURIComponent(refs.slice(0, 16).join(',')) + (hours ? '&hours=1' : ''),
            { credentials: 'same-origin', cache: 'no-store', headers: { 'Accept': 'application/json' }, redirect: 'error' })
        .then(function (resp) { if (!resp.ok) throw new Error('titles ' + resp.status); return resp.json(); })
        .then(function (data) {
          var got = (data && data.titles) || {};
          var els = d.querySelectorAll('.title-tr[data-tr-ref][hidden]');
          for (var j = 0; j < els.length; j++) {
            var tr = got[els[j].getAttribute('data-tr-ref')];
            var span = els[j].querySelector('.tr-text');
            if (tr && span) { span.textContent = tr; els[j].hidden = false; }
          }
          if (data && data.hours) {
            var hs = d.querySelectorAll('[data-tr-hours][data-tr-pending]');
            for (var k = 0; k < hs.length; k++) {
              hs[k].textContent = data.hours;
              hs[k].setAttribute('lang', lang);
              hs[k].removeAttribute('data-tr-pending');
              var mark = hs[k].nextElementSibling;
              if (mark && mark.classList.contains('tr-ai')) mark.hidden = false;
            }
          }
          fillTranslations(attempt + 1);
        })
        .catch(function () { /* the originals stay */ });
    }, TR_DELAYS[attempt]);
  }

  // the old way, when fetch cannot do it (offline, an edge error page, a redirect): the browser posts the form itself
  function native(form, sub) {
    form.setAttribute('data-native', '1');
    if (sub && sub.name && !form.querySelector('input[type=hidden][name="' + sub.name + '"]')) {
      var h = d.createElement('input');
      h.type = 'hidden'; h.name = sub.name; h.value = sub.value;
      form.appendChild(h);
    }
    HTMLFormElement.prototype.submit.call(form);
  }

  function send(form, data, sub) {
    busy = true;
    try { d.dispatchEvent(new CustomEvent('mnar:asking')); } catch (e) { /* v0.7.0: a spoken answer stops */ }
    waiting(true);
    buttonBusy(sub, true);
    var action = (form.getAttribute('action') || '/ask').split('#')[0];
    fetch(action, { method: 'POST', body: data, credentials: 'same-origin', headers: HEADER, cache: 'no-store', redirect: 'error' })
      .then(function (r) {
        if (!r.ok || (r.headers.get('content-type') || '').indexOf('text/html') !== 0) throw new Error('fragment ' + r.status);
        return r.text();
      })
      .then(function (html) { place(html); finish(sub); })
      .catch(function () { finish(sub); native(form, sub); });
  }

  function finish(sub) {
    busy = false;
    waiting(false);
    buttonBusy(sub, false);
  }

  function submitter(ev, form) {
    if (ev.submitter) return ev.submitter;
    var named = form.querySelectorAll('button[name]');
    return named.length === 1 ? named[0] : null;
  }

  d.addEventListener('submit', function (ev) {
    var form = ev.target;
    if (!canFetch || !form || form.hasAttribute('data-native') || (form.getAttribute('method') || '').toLowerCase() !== 'post') return;
    var action = (form.getAttribute('action') || '').split('#')[0];
    var sub = submitter(ev, form);
    if (action === '/ask') {
      var data = new URLSearchParams(new FormData(form));
      if (sub && sub.name) data.set(sub.name, sub.value);
      ev.preventDefault();
      if (busy) return;
      if (!(data.get('q') || '').trim()) { var q = d.getElementById('q'); if (q) q.focus(); return; }
      send(form, data, sub);
    } else if (action === '/useful') {
      if (!sub || !sub.name) return;
      ev.preventDefault();
      if (form.getAttribute('aria-busy') === 'true') return;
      form.setAttribute('aria-busy', 'true');
      var fd = new URLSearchParams(new FormData(form));
      fd.set(sub.name, sub.value);
      fetch('/useful', { method: 'POST', body: fd, credentials: 'same-origin', headers: HEADER, cache: 'no-store', redirect: 'error' })
        .then(function (r) {
          if (!r.ok) throw new Error('useful ' + r.status);
          var p = d.createElement('p');
          p.className = 'thanks';
          p.setAttribute('lang', d.documentElement.getAttribute('lang') || 'en');
          p.setAttribute('tabindex', '-1');
          p.setAttribute('role', 'status');
          p.textContent = form.getAttribute('data-thanks') || '';
          var note = form.getAttribute('data-thanks-note');
          if (note) { var sn = d.createElement('span'); sn.className = 'thanks-note'; sn.textContent = ' ' + note; p.appendChild(sn); }
          form.parentNode.replaceChild(p, form);
          p.focus();
        })
        .catch(function () { native(form, sub); });
    }
  });

  // a language entry: the question on screen waits in this tab's sessionStorage for the next page, which asks it again
  d.addEventListener('click', function (ev) {
    if (!canFetch || ev.defaultPrevented || ev.button !== 0 || ev.ctrlKey || ev.metaKey || ev.shiftKey || ev.altKey) return;
    var a = ev.target && ev.target.closest ? ev.target.closest('a[data-lang]') : null;
    if (!a) return;
    var answer = d.getElementById('answer');
    var q = answer ? answer.querySelector('.asked-q') : null;
    var text = q ? q.textContent.trim() : '';
    if (!text) return;
    try {
      sessionStorage.setItem(KEY, JSON.stringify({ q: text, ref: answer.getAttribute('data-ref') || '', lang: a.getAttribute('data-lang'), at: Date.now() }));
    } catch (e) { /* storage off: the new page opens without the answer */ }
  });

  function reask() {
    var raw = null;
    try { raw = sessionStorage.getItem(KEY); sessionStorage.removeItem(KEY); } catch (e) { return; }
    if (!raw || !canFetch) return;
    var p = null;
    try { p = JSON.parse(raw); } catch (e) { return; }
    var form = d.getElementById('askf');
    if (!p || !p.q || !form || !(Date.now() - (p.at || 0) < FRESH_MS)) return;
    var langInput = form.querySelector('input[name=lang]');
    var input = form.querySelector('input[name=q]');
    if (!input || (p.lang && p.lang !== (langInput ? langInput.value : 'auto'))) return;
    // the question goes back into the box (if fetch fails, the form posts it as it always did) and the work it was about with it
    input.value = p.q;
    var refInput = form.querySelector('input[name=ref]');
    if (p.ref) {
      if (!refInput) { refInput = d.createElement('input'); refInput.type = 'hidden'; refInput.name = 'ref'; form.insertBefore(refInput, form.firstChild); }
      refInput.value = p.ref;
    }
    var data = new URLSearchParams(new FormData(form));
    var b = d.getElementById('askb');
    var slot = d.getElementById('answer-slot');
    if (slot && b) {
      var wait = d.createElement('p');
      wait.className = 'answer-wait';
      wait.textContent = b.getAttribute('data-working') || '…';
      while (slot.firstChild) slot.removeChild(slot.firstChild);
      slot.appendChild(wait);
      front(false);
    }
    send(form, data, b);
  }

  window.addEventListener('pageshow', function (ev) { if (ev.persisted) finish(d.getElementById('askb')); });
  reask();
  fillTranslations(0);
})();

/* v0.7.3 (26 Oct 2026, unit 75): both ways to ask, always (v0.7.2, unit 73: the voice in the question box, the language detected;
   v0.7.1, unit 71: one tap; v0.7.0, unit 69: the guide's voice). Where the browser can record and play (iPhone and Android included):
   6. BOTH controls inside the question box, always (Alex, 20:41: "if i want to type there's no way to press "enter" there's just the
      mic button?"): the send arrow at its end - faded and inactive while the box is empty (aria-disabled; a tap then puts the cursor
      in the box), active as soon as there is text - and the microphone just before it. Enter, and a phone keyboard's Send key, send a
      typed question (the form's own submit button: nothing here stops it). While listening the microphone is a stop button (a tap
      ends it early) and nothing else moves. A tap on the microphone and the visitor speaks: the box says "Listening..." and shows the voice's level as it comes, and the state is
      said aloud (aria-live). Listening ends by itself about a second after they stop talking (a level check on each slice of the
      recording against the room's own level, learnt as it goes), at 15 seconds at most, or at a second tap; nothing heard within
      about 5 seconds ends it with "I didn't catch that - tap to try again" in the box. The microphone is released (every track
      stopped, the recording's audio closed) the moment listening ends. The recording (16 kHz mono WAV, from half a second before the
      speech) goes to POST /voice/text with the page's language as the fallback only: Speech detects the language among the twelve,
      and usable words are SENT AT ONCE in that language, by the same POST /ask as a typed question (via=voice). The answer shows the
      words quietly with the language heard; a tap on them puts them in the box to correct and send. The box is empty again, so the
      next question is one tap. Nothing usable is never sent;
   7. the answer to a voice question is read aloud as it arrives, through the same player as Listen: one audio element, unlocked by the
      visitor's tap, so it plays without a second tap, and only once the microphone has been released. Each clip is fully loaded before
      it plays, and the first begins with a short silence (the server's lead-in), so the phone's switch from recording to playback
      never clips the first word; the first sentence is asked for first and played first, the rest after it, at the voice's normal
      speed. Listen does the same on any answer. The voice is an AI voice and the card says so; the AI disclosure is written on every
      answer and is not read;
   8. a failure is quiet: the text answer stays, a short "voice not available" line appears. Nothing plays unless asked. */
(function () {
  'use strict';
  var w = window, d = w.document, nav = w.navigator || {};
  var AC = w.AudioContext || w.webkitAudioContext;
  var canHear = !!(w.Audio && w.fetch && w.URLSearchParams && w.Promise && w.Blob && w.URL && w.URL.createObjectURL);
  var canSpeak = !!(canHear && AC && nav.mediaDevices && nav.mediaDevices.getUserMedia);
  var FRAME = 2048;                                     /* one slice of the recording, about 43 ms at 48 kHz: one level check */
  var rec = null, player = null, unlocked = false, playing = null, silent = null, released = w.Promise.resolve();
  var LETTERS = null;
  try { LETTERS = new RegExp('[\\p{L}\\p{N}]', 'gu'); } catch (e) { LETTERS = /[0-9A-Za-z\u00C0-\uFFFF]/g; }

  function box() { return d.getElementById('q'); }
  function mic() { return d.getElementById('micb'); }
  function sendb() { return d.getElementById('askb'); }
  function msgs() { var b = mic(); try { return JSON.parse((b && b.getAttribute('data-msgs')) || '{}'); } catch (e) { return {}; } }
  function maxS() { var b = mic(); return Math.min(15, parseInt((b && b.getAttribute('data-max')) || '15', 10) || 15); }
  function say(text) { var s = d.getElementById('vstatus'); if (s) s.textContent = text || ''; }   /* said aloud (aria-live) */
  function hint(text) {                                 /* shown in the box itself, in place of its usual placeholder */
    var q = box(); if (!q) return;
    if (!q.hasAttribute('data-ph')) q.setAttribute('data-ph', q.getAttribute('placeholder') || '');
    q.setAttribute('placeholder', text);
  }
  function restore() { var q = box(); if (q && q.hasAttribute('data-ph')) q.setAttribute('placeholder', q.getAttribute('data-ph')); }
  function status(text) { say(text); if (text) hint(text); else restore(); }
  function empty() { var q = box(); return !q || !String(q.value || '').replace(/\s+/g, ''); }
  function toggle() {                                   /* v0.7.3: both, always - the microphone where the browser can record; the
                                                           arrow inactive (aria-disabled) while the box is empty, active with text */
    var b = sendb(), m = mic();
    if (m) m.hidden = !canSpeak;
    if (!b) return;
    b.hidden = false;
    if (b.classList.contains('busy')) return;           /* "Looking it up...": the first part of this file holds it */
    if (empty()) b.setAttribute('aria-disabled', 'true'); else b.removeAttribute('aria-disabled');
  }
  function pageLang() {                                 /* the fallback only: the visitor's chosen answer language, else the page's */
    var f = d.getElementById('askf'), i = f && f.querySelector('input[name="lang"]'), v = i ? i.value : '';
    return v && v !== 'auto' ? v : (d.documentElement.getAttribute('lang') || '');
  }
  function meter(v) {                                   /* the voice's level, live, in the box */
    var q = box(), fl = q && q.parentNode; if (!fl || !fl.style) return;
    try { fl.style.setProperty('--lv', String(Math.round(Math.min(1, v) * 100) / 100)); } catch (e) { /* no meter */ }
  }
  function session(kind) {                              /* Safari's Audio Session API, where there is one */
    try { if (nav.audioSession) nav.audioSession.type = kind; } catch (e) { /* not supported: the default */ }
  }
  function usable(t) { var m = String(t || '').match(LETTERS); return !!m && m.length >= 2; }   /* two letters or digits, any script */
  function level(x) { var s = 0; for (var i = 0; i < x.length; i++) s += x[i] * x[i]; return Math.sqrt(s / (x.length || 1)); }

  /* --- listening ends by itself: each slice's level against the room's own (the quietest slice of the last two seconds) */
  function Vad(o) {
    o = o || {};
    var startMs = o.startMs || 160, silenceMs = o.silenceMs || 1000, noneMs = o.noneMs || 5000, maxMs = o.maxMs || 15000;
    var minLevel = o.minLevel || 0.015, ratio = o.ratio || 2.5, windowMs = o.windowMs || 2000, floorMax = o.floorMax || 0.02;
    /* the room's level is the quietest slice of the last 2 s, but never taken above floorMax: someone who starts talking the
       moment they tap would otherwise teach it their own voice and never be heard (found by the offline test, 26 Oct) */
    var t = 0, run = 0, runStart = 0, quiet = 0, heard = false, began = 0, lv = [], ms = [], span = 0;
    return {
      feed: function (level, dt) {
        t += dt; lv.push(level); ms.push(dt); span += dt;
        while (lv.length > 1 && span - ms[0] >= windowMs) { span -= ms.shift(); lv.shift(); }
        var floor = Math.min(floorMax, Math.min.apply(null, lv)), on = level >= Math.max(minLevel, floor * ratio);
        if (on) {
          if (!run) runStart = t - dt;
          run += dt; quiet = 0;
          if (!heard && run >= startMs) { heard = true; began = runStart; }
        } else { run = 0; quiet += dt; }
        if (heard && quiet >= silenceMs) return 'speech';
        if (!heard && t >= noneMs) return 'none';
        if (t >= maxMs) return heard ? 'speech' : 'none';
        return '';
      },
      heard: function () { return heard; },
      began: function () { return began; },
      ms: function () { return t; }
    };
  }

  /* --- the visitor's question: one tap, then nothing more to press */
  function setRec(on) {
    var b = mic(), q = box(), m = msgs();
    if (q) { q.readOnly = !!on; var fl = q.parentNode; if (fl && fl.classList) { if (on) fl.classList.add('listening'); else fl.classList.remove('listening'); } }
    if (!on) meter(0);
    toggle();
    if (!b) return;
    var l = b.querySelector('.b-l');
    b.setAttribute('aria-pressed', on ? 'true' : 'false');
    if (on) b.classList.add('rec'); else b.classList.remove('rec');
    if (!l) return;
    if (!b.hasAttribute('data-label')) b.setAttribute('data-label', l.textContent);
    l.textContent = on ? (m.voice_stop || 'Stop') : b.getAttribute('data-label');
  }
  function listen() {
    var m = msgs();
    if (rec) { end(rec, 'tap'); return; }                /* a tap while listening ends it early */
    if (!canSpeak) { status(m.voice_blocked); return; }
    stopPlay();                                         /* a spoken answer stops when the visitor asks again */
    unlock();                                           /* this tap unlocks the answer's player: it plays later without another tap */
    var ctx;
    try { ctx = new AC(); } catch (e) { status(m.voice_blocked); return; }
    try { if (ctx.resume) ctx.resume(); } catch (e) { /* it runs */ }
    session('play-and-record');
    var r = { ctx: ctx, parts: [], n: 0, rate: ctx.sampleRate || 48000, vad: Vad({ maxMs: maxS() * 1000 }), done: false, stream: null };
    r.max = Math.floor(maxS() * r.rate);
    rec = r; setRec(true); status(m.voice_listening);
    nav.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } })
      .then(function (stream) {
        r.stream = stream;
        if (r.done) { release(r); return; }            /* tapped again before the microphone came: it goes at once */
        var src = r.ctx.createMediaStreamSource(stream), proc = r.ctx.createScriptProcessor(FRAME, 1, 1);
        r.src = src; r.proc = proc;
        proc.onaudioprocess = function (e) {
          if (r.done) return;
          var x = e.inputBuffer.getChannelData(0);
          r.parts.push(new Float32Array(x)); r.n += x.length;
          var lv = level(x);
          meter(lv / 0.12);
          var why = r.vad.feed(lv, 1000 * x.length / r.rate);
          if (why) end(r, why);
        };
        src.connect(proc); proc.connect(r.ctx.destination);   /* the processor writes nothing: silence out */
        r.timer = w.setTimeout(function () { end(r, r.vad.heard() ? 'speech' : 'none'); }, maxS() * 1000 + 2000);   /* never held */
      })
      .catch(function () { r.done = true; if (rec === r) rec = null; release(r); setRec(false); status(m.voice_blocked); });
  }
  function release(r) {             /* the microphone goes the moment listening ends: every track stopped, the recording's audio closed */
    try { if (r.proc) { r.proc.onaudioprocess = null; r.proc.disconnect(); } } catch (e) { /* already */ }
    try { if (r.src) r.src.disconnect(); } catch (e) { /* already */ }
    if (r.stream) {
      var ts = r.stream.getTracks();
      for (var i = 0; i < ts.length; i++) { try { ts[i].stop(); } catch (e) { /* already */ } }
      r.stream = null;
    }
    var c = r.ctx; r.ctx = null;
    if (c && c.close) { try { released = w.Promise.resolve(c.close()).then(null, function () {}); } catch (e) { /* closed */ } }
    session('playback');                                /* iPhone: the answer through the loudspeaker, not the earpiece */
  }
  function end(r, why) {
    if (r.ended) return;
    r.ended = r.done = true;
    w.clearTimeout(r.timer);
    if (rec === r) rec = null;
    release(r);
    setRec(false);
    var m = msgs(), heard = r.vad.heard();
    if (why === 'tap' && !heard && r.vad.ms() < 400) { r.parts = null; status(''); return; }   /* a tap, nothing yet: no question */
    if (why === 'none' || !r.n || (!heard && why !== 'tap')) { r.parts = null; status(m.voice_no_speech); return; }
    status(m.voice_working);
    var from = heard ? Math.max(0, Math.floor((r.vad.began() - 500) * r.rate / 1000)) : 0;
    var pcm = merge(r.parts, Math.min(r.n, r.max)).subarray(Math.min(from, r.n));
    r.parts = null;                                     /* the recording is not kept */
    var lang = pageLang(), body = new w.URLSearchParams();
    body.set('audio', b64(wav(pcm, r.rate)));
    body.set('lang', lang);                             /* the fallback: Speech detects the language among the twelve */
    w.fetch('/voice/text', { method: 'POST', body: body, credentials: 'same-origin', cache: 'no-store', redirect: 'error' })
      .then(function (resp) { return resp.json(); })
      .then(function (j) {
        if (!j || !j.ok || !usable(j.text)) { status((j && j.message) || m.voice_no_speech); return; }   /* never sent */
        status('');
        ask(j.text, j.lang || lang);                    /* the language detected (else the page's): the guide answers in it */
      })
      .catch(function () { status(m.voice_rec_none); });
  }
  function hidden(f, name, value) {
    var i = f.querySelector('input[name="' + name + '"]');
    if (!i) { i = d.createElement('input'); i.setAttribute('type', 'hidden'); i.setAttribute('name', name); f.appendChild(i); }
    i.value = value;
  }
  function ask(text, lang) {                            /* the words heard, sent at once: the same POST /ask as a typed question */
    var f = d.getElementById('askf'), q = d.getElementById('q'), b = d.getElementById('askb');
    if (!f || !q) return;
    q.value = text;
    toggle();
    if (lang) hidden(f, 'lang', lang);
    hidden(f, 'via', 'voice');
    if (f.requestSubmit) { try { if (b) f.requestSubmit(b); else f.requestSubmit(); return; } catch (e) { /* an older browser */ } }
    if (b) b.click();
  }
  function edit(e) {                                    /* the words heard, tapped: in the box to correct and send - a typed question now */
    var f = d.getElementById('askf'), q = box();
    if (!f || !q) return;
    q.value = String(e.textContent || '').replace(/\s+/g, ' ').trim();
    var l = e.getAttribute('data-lang'); if (l) hidden(f, 'lang', l);
    var v = f.querySelector('input[name="via"]'); if (v && v.parentNode) v.parentNode.removeChild(v);
    restore(); say(''); toggle();
    try { q.focus(); q.setSelectionRange(q.value.length, q.value.length); } catch (x) { /* focused */ }
  }
  function merge(parts, n) {
    var out = new Float32Array(n), o = 0;
    for (var i = 0; i < parts.length && o < n; i++) { var p = parts[i].subarray(0, Math.min(parts[i].length, n - o)); out.set(p, o); o += p.length; }
    return out;
  }
  function wav(x, rate) {                               /* 16 kHz mono 16-bit PCM, the input Speech's short-audio API takes */
    var ratio = rate / 16000, len = Math.min(Math.floor(x.length / ratio), 16000 * maxS()), pcm = new Int16Array(len);
    for (var i = 0; i < len; i++) {
      var a = Math.floor(i * ratio), b = Math.min(x.length, Math.floor((i + 1) * ratio)), s = 0, c = 0;
      for (var j = a; j < b; j++) { s += x[j]; c++; }
      var v = c ? s / c : (x[a] || 0); v = v < -1 ? -1 : (v > 1 ? 1 : v);
      pcm[i] = v < 0 ? v * 32768 : v * 32767;
    }
    var buf = new ArrayBuffer(44 + len * 2), dv = new DataView(buf);
    function str(o, s) { for (var k = 0; k < s.length; k++) dv.setUint8(o + k, s.charCodeAt(k)); }
    str(0, 'RIFF'); dv.setUint32(4, 36 + len * 2, true); str(8, 'WAVE'); str(12, 'fmt '); dv.setUint32(16, 16, true);
    dv.setUint16(20, 1, true); dv.setUint16(22, 1, true); dv.setUint32(24, 16000, true); dv.setUint32(28, 32000, true);
    dv.setUint16(32, 2, true); dv.setUint16(34, 16, true); str(36, 'data'); dv.setUint32(40, len * 2, true);
    for (var k = 0; k < len; k++) dv.setInt16(44 + k * 2, pcm[k], true);
    return new Uint8Array(buf);
  }
  function b64(u8) {
    var s = '', CH = 0x8000;
    for (var i = 0; i < u8.length; i += CH) s += String.fromCharCode.apply(null, u8.subarray(i, i + CH));
    return w.btoa(s).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  }

  /* --- the answer, read aloud: ONE player for Listen and for a spoken question's answer */
  function element() {
    if (!player) { player = new w.Audio(); player.preload = 'auto'; try { player.setAttribute('playsinline', ''); } catch (e) { /* fine */ } }
    return player;
  }
  function silence() {                                  /* a tenth of a second of silence, played during the tap to unlock the player */
    if (silent === null) { try { silent = w.URL.createObjectURL(new w.Blob([wav(new Float32Array(1600), 16000)], { type: 'audio/wav' })); } catch (e) { silent = ''; } }
    return silent;
  }
  function unlock() {
    var a = element();
    if (unlocked) return;
    unlocked = true;
    try { a.src = silence(); var p = a.play(); if (p && p.then) p.then(null, function () {}); } catch (e) { /* the Listen button stays */ }
  }
  function val(f, name) { var i = f.querySelector('input[name="' + name + '"]'); return i ? i.value : ''; }
  function label(f, on) {
    var b = f && f.querySelector('button.listen'); if (!b) return;
    b.setAttribute('aria-pressed', on ? 'true' : 'false');
    if (on) b.classList.add('playing'); else b.classList.remove('playing');
    var s = b.querySelector('span'); if (s) s.textContent = b.getAttribute(on ? 'data-stop' : 'data-listen') || s.textContent;
  }
  function none(f) { var p = f && f.querySelector('.voice-none'); if (p) p.hidden = false; label(f, false); }
  function stopPlay() {
    var p = playing; if (!p) return;
    playing = null;
    try { player.pause(); } catch (e) { /* stopped */ }
    for (var i = 0; i < p.urls.length; i++) { try { w.URL.revokeObjectURL(p.urls[i]); } catch (e) { /* gone */ } }
    label(p.form, false);
  }
  function clip(f, part) {                              /* one part of the answer, fully loaded (null: no rest to read) */
    var body = new w.URLSearchParams(), keys = ['text', 'lang', 'exp', 'sig', 'answer_id'];
    for (var i = 0; i < keys.length; i++) body.set(keys[i], val(f, keys[i]));
    body.set('part', part); body.set('fmt', 'mp3');
    var p = w.fetch('/voice/speak', { method: 'POST', body: body, credentials: 'same-origin', cache: 'no-store', redirect: 'error' })
      .then(function (r) { if (r.status === 204) return null; if (!r.ok) throw new Error('voice ' + r.status); return r.blob(); });
    p.then(null, function () {});                       /* handled where it is played */
    return p;
  }
  function sound(a, blob, mine) {                       /* plays one clip once it is loaded; resolves when it ends */
    return new w.Promise(function (ok, bad) {
      var url = w.URL.createObjectURL(blob), fired = false;
      mine.urls.push(url);
      function go() {
        if (fired || playing !== mine) return;
        fired = true;
        var p; try { p = a.play(); } catch (e) { bad(e); return; }
        if (p && p.then) p.then(null, bad);
      }
      a.onended = function () { if (playing === mine) ok(true); };
      a.onerror = function () { bad(new Error('audio')); };
      a.oncanplaythrough = go;                          /* the clip fully loaded before it plays */
      a.src = url;
      try { a.load(); } catch (e) { /* loads on play */ }
      w.setTimeout(go, 700);                            /* a browser that keeps the event back until play() */
    });
  }
  function play(f) {
    stopPlay();
    var a = element(), mine = { form: f, urls: [] };
    playing = mine; label(f, true);
    var clips = f.getAttribute('data-parts') === '2' ? [clip(f, 'first'), clip(f, 'rest')] : [clip(f, 'all')];   /* asked at once */
    var i = 0;
    function next() {
      if (playing !== mine) return;
      if (i >= clips.length) { playing = null; label(f, false); return; }
      clips[i++].then(function (blob) {
        if (playing !== mine) return 'stopped';
        if (!blob) return 'skip';
        return released.then(function () { return playing === mine ? sound(a, blob, mine) : 'stopped'; });   /* the microphone first */
      }).then(function (r) { if (r !== 'stopped') next(); }, function (e) {
        if (playing !== mine) return;
        playing = null; label(f, false);
        if (!(e && e.name === 'NotAllowedError')) none(f);   /* sound held back by the browser: the Listen button is there */
      });
    }
    next();
  }

  d.addEventListener('click', function (ev) {
    var t = ev.target && ev.target.closest ? ev.target : null;
    if (!t) return;
    var e = t.closest('.asked-edit');
    if (e) { ev.preventDefault(); edit(e); return; }
    var s = t.closest('#askb');
    if (s && empty() && !s.classList.contains('busy')) { /* v0.7.3: the inactive arrow - nothing to send: the cursor goes to the box */
      ev.preventDefault();
      var q = box(); if (q) { try { q.focus(); } catch (x) { /* focused */ } }
      return;
    }
    if (!t.closest('#micb')) return;
    ev.preventDefault();
    listen();
  });
  d.addEventListener('input', function (ev) {          /* the visitor types: the arrow active; the box emptied: inactive again */
    if (!ev.target || ev.target.id !== 'q') return;
    restore(); toggle();
  });
  d.addEventListener('submit', function (ev) {          /* Listen (or Stop) on an answer */
    var f = ev.target;
    if (!canHear || !f || !f.classList || !f.classList.contains('voice')) return;
    ev.preventDefault();
    if (playing && playing.form === f) { stopPlay(); return; }
    unlock(); play(f);
  });
  d.addEventListener('mnar:asking', function () { stopPlay(); });
  d.addEventListener('mnar:answer', function () {
    toggle();                                           /* the question card is drawn anew: an empty box, the arrow inactive */
    var card = d.getElementById('answer');            /* a voice question's answer is read as it arrives, once */
    if (!card || card.getAttribute('data-asked') !== 'voice' || !unlocked || card.hasAttribute('data-read')) return;
    card.setAttribute('data-read', '1');
    var f = card.querySelector('form.voice');
    if (f) play(f);
  });
  if (w.__mnarVoiceTest) w.__mnarVoiceTest({ Vad: Vad, usable: usable, level: level, wav: wav, toggle: toggle });   /* the offline test only */
  toggle();
})();
