(() => {
  const HOST = __HOST__;
  if (window !== window.top || location.host !== HOST) return;
  const FONT_B64 = "__FONT__";
  const SKETCH_B64 = "__SKETCH__";
  const W_OPEN = 360, W_SHUT = 32;
  const SERIF = '"Cormorant Garamond", Garamond, "EB Garamond", Georgia, serif';

  const CSS = `
    :host { all: initial; }
    [hidden] { display: none !important; }
    .box { font: 500 17px/1.5 ${SERIF}; color: #1a1a1a; background: #fff; -webkit-font-smoothing: antialiased;
           border-left: 1px solid #c8c8c8; box-sizing: border-box; width: ${W_OPEN}px; height: 100vh;
           display: flex; flex-direction: column; }
    .box * { box-sizing: border-box; }
    .box.closed { width: ${W_SHUT}px; }
    .bar { display: flex; align-items: baseline; justify-content: space-between; padding: 12px 16px;
           border-bottom: 1px solid #e6e6e6; color: #8a8a8a; cursor: pointer; user-select: none; }
    .mark { font-size: 11.5px; letter-spacing: .4em; }
    .closed .bar { flex: 1; flex-direction: column-reverse; justify-content: flex-end; align-items: center;
                   gap: 14px; padding: 12px 0; border-bottom: 0; }
    .closed .mark { writing-mode: vertical-rl; }
    .landing { flex: 1; min-height: 0; display: flex; flex-direction: column; align-items: center;
               justify-content: center; text-align: center; padding: 8px 20px 16px; }
    .sketch { display: block; width: auto; height: min(42vh, 330px); max-width: 100%;
              margin: 0 auto -1.1rem; animation: unveil 2.4s cubic-bezier(.2,.6,.2,1) .1s both; }
    .word { font-size: 27px; letter-spacing: .4em; margin-left: .4em; white-space: nowrap; position: relative; }
    .word span { display: inline-block; animation: unveil 1.6s cubic-bezier(.2,.6,.2,1) both;
                 animation-delay: calc(1.2s + var(--i) * .09s); }
    .rule { width: 64px; height: 1px; background: #c8c8c8; margin: 14px auto 0;
            animation: draw .9s cubic-bezier(.4,0,.2,1) 2.8s both; }
    .lede { color: #8a8a8a; font-size: 16px; margin: 16px 0 20px; max-width: 250px; }
    .work { flex: 1; min-height: 0; display: flex; flex-direction: column; padding: 22px 18px 14px; }
    .eyebrow { font-size: 11.5px; letter-spacing: .3em; text-transform: uppercase; color: #8a8a8a; margin: 0 0 6px; }
    .title { font-size: 27px; font-weight: 500; line-height: 1.2; margin: 0 0 6px; }
    .status { color: #8a8a8a; font-size: 15.5px; margin: 0 0 16px; }
    .row { margin: 0 0 14px; }
    .btn { font: inherit; font-size: 12px; letter-spacing: .25em; text-transform: uppercase; color: #fff;
           background: #1a1a1a; border: 1px solid #1a1a1a; border-radius: 0; padding: 11px 22px; cursor: pointer; }
    .btn:hover { background: #000; }
    .lnk { font: inherit; font-size: 15px; color: #8a8a8a; background: none; border: 0; padding: 0;
           margin: 0 14px 0 0; text-decoration: underline; text-underline-offset: .2em; cursor: pointer; }
    .lnk:hover { color: #1a1a1a; }
    .btn:disabled, .lnk:disabled { opacity: .35; cursor: default; }
    .lnk:disabled { text-decoration: none; }
    pre { margin: 0; flex: 1; min-height: 0; overflow: auto; border-left: 2px solid #1a1a1a; padding: 4px 0 4px 12px;
          white-space: pre-wrap; font: 12px/1.5 ui-monospace, Consolas, monospace; color: #1a1a1a; }
    .foot { padding: 12px 16px; border-top: 1px solid #e6e6e6; font-size: 14px; color: #8a8a8a; }
    @keyframes unveil { from { opacity: 0; filter: blur(14px); transform: translateY(.06em) scale(1.04); }
                        60% { opacity: 1; } to { opacity: 1; filter: blur(0); transform: none; } }
    @keyframes draw { from { transform: scaleX(0); } to { transform: scaleX(1); } }
    @media (prefers-reduced-motion: reduce) { .sketch, .word span, .rule { animation: none; } }`;

  const bytes = (b64) => Uint8Array.from(atob(b64), c => c.charCodeAt(0));

  // Font and sketch arrive as data, not URLs, so Canvas's content security policy has nothing to refuse.
  if (FONT_B64) {
    const f = new FontFace('Cormorant Garamond', bytes(FONT_B64).buffer, {weight: '500'});
    f.load().then(() => document.fonts.add(f)).catch(() => {});
  }

  const mount = () => {
    const old = document.getElementById('extension-audit-panel');
    if (old) { if (old._lhStop) old._lhStop(); else old.remove(); }
    const host = document.createElement('div');
    host.id = 'extension-audit-panel';
    host.style.cssText = 'all:initial;position:fixed;top:0;right:0;bottom:0;z-index:2147483647';
    const root = host.attachShadow({mode: 'closed'});
    const sheet = new CSSStyleSheet();
    sheet.replaceSync(CSS);
    root.adoptedStyleSheets = [sheet];

    const el = (tag, text, kids = [], cls = '') => {
      const e = document.createElement(tag);
      if (text) e.textContent = text;
      if (cls) e.className = cls;
      kids.forEach(k => e.appendChild(k));
      return e;
    };
    const btn = (label, fn, cls) => { const b = el('button', label, [], cls); b.onclick = fn; return b; };

    const mark = el('span', 'LIGHTHOUSE', [], 'mark');
    const arrow = el('span');
    const bar = el('div', '', [mark, arrow], 'bar');

    // landing view
    const sketch = el('canvas', '', [], 'sketch');
    sketch.width = 600; sketch.height = 742;
    sketch.setAttribute('role', 'img');
    sketch.setAttribute('aria-label', 'A black and white sketch of a lighthouse, waves breaking around its base in a storm.');
    if (SKETCH_B64) {
      createImageBitmap(new Blob([bytes(SKETCH_B64)], {type: 'image/webp'})).then(bm => {
        sketch.width = bm.width; sketch.height = bm.height;
        sketch.getContext('2d').drawImage(bm, 0, 0);
      }).catch(() => {});
    }
    const word = el('div', '', [], 'word');
    word.setAttribute('role', 'heading');
    word.setAttribute('aria-label', 'Lighthouse');
    [...'LIGHTHOUSE'].forEach((ch, i) => {
      const s = el('span', ch);
      s.style.setProperty('--i', i);
      s.setAttribute('aria-hidden', 'true');
      word.appendChild(s);
    });
    const landing = el('div', '', [
      sketch, word, el('div', '', [], 'rule'),
      el('p', 'Individual extensions across your Canvas courses.', [], 'lede'),
      btn('Begin', () => setView('work'), 'btn'),
    ], 'landing');

    // working view
    const probeB = btn('Probe this page', () => call('probe'), 'lnk');
    const runB = btn('Run sweep', () => call('run'), 'btn');
    const stopB = btn('Stop', () => call('stop'), 'lnk');
    const csvB = btn('Download CSV', download, 'lnk');
    const clearB = btn('Clear', () => call('clear'), 'lnk');
    const status = el('p', 'Log in to Canvas, then run a sweep.', [], 'status');
    const out = el('pre');
    const work = el('div', '', [
      el('p', 'Audit', [], 'eyebrow'), el('h1', 'Course extensions', [], 'title'), status,
      el('div', '', [runB], 'row'),
      el('div', '', [probeB, stopB, csvB, clearB], 'row'),
      out,
    ], 'work');

    const foot = el('div', 'Read-only. Nothing leaves this machine.', [], 'foot');
    const box = el('div', '', [bar, landing, work, foot], 'box');
    root.appendChild(box);

    let open = sessionStorage.getItem('audit_open') !== '0';
    let view = sessionStorage.getItem('audit_view') || 'landing';
    const paint = () => {
      box.classList.toggle('closed', !open);
      landing.hidden = !(open && view === 'landing');
      work.hidden = !(open && view === 'work');
      foot.hidden = !open;
      arrow.textContent = open ? '\u00bb' : '\u00ab';
      bar.title = open ? 'Fold the panel' : 'Open Lighthouse';
      // push the page left so the sidebar never covers Canvas content
      document.documentElement.style.marginRight = (open ? W_OPEN : W_SHUT) + 'px';
    };
    const setView = (v) => { view = v; sessionStorage.setItem('audit_view', v); paint(); };
    bar.onclick = () => { open = !open; sessionStorage.setItem('audit_open', open ? '1' : '0'); paint(); };
    paint();

    const call = async (op, arg) => {
      try { return await window.__audit(op, arg); } catch (e) { return null; }
    };
    async function download() {
      const text = await call('csv');
      if (!text) { status.textContent = 'No results yet: run a sweep first.'; return; }
      const a = document.createElement('a');
      a.href = URL.createObjectURL(new Blob([text], {type: 'text/csv'}));
      a.download = 'extensions.csv';
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 10000);
    }

    let n = 0;
    const poll = async () => {
      const r = await call('poll', n);
      if (!r) return;
      if (r.lines.length) {
        out.textContent = (out.textContent + r.lines.join('\n') + '\n').slice(-30000);
        out.scrollTop = out.scrollHeight;
        n = r.next;
      }
      probeB.disabled = runB.disabled = r.busy;
      stopB.disabled = !r.busy;
      csvB.disabled = !r.csv;
      if (r.busy) status.textContent = 'Working. Stay on this tab until it finishes.';
      else if (status.textContent.startsWith('Working')) status.textContent = 'Idle.';
    };
    document.documentElement.appendChild(host);
    poll();
    const timer = setInterval(poll, 1000);
    host._lhStop = () => { clearInterval(timer); host.remove(); document.documentElement.style.marginRight = ''; };
  };

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mount);
  else mount();
})();
