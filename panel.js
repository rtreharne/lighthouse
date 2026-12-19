(() => {
  const HOST = __HOST__;
  const TOKEN = __TOKEN__;       // per-run secret: page scripts can see the binding but cannot ask it for data
  if (window !== window.top || location.host !== HOST) return;
  const FONT_B64 = "__FONT__";
  const SKETCH_B64 = "__SKETCH__";
  const INTER_B64 = {400: "__INTER400__", 500: "__INTER500__"};     // Inter for the dense parts: lists, rows, the log
  const W_OPEN = 360, W_SHUT = 32;
  const SERIF = '"Cormorant Garamond", Garamond, "EB Garamond", Georgia, serif';
  const SANS = 'Inter, "Segoe UI", system-ui, -apple-system, sans-serif';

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
    .checks { margin: 0 0 18px; }
    .check { display: flex; gap: 12px; align-items: flex-start; padding: 7px 0; cursor: pointer; }
    .check input { margin: 5px 0 0; accent-color: #1a1a1a; width: 15px; height: 15px; flex: none; cursor: pointer; }
    .cname { display: block; font-size: 17px; color: #1a1a1a; }
    .chint { display: block; font: 400 12.5px/1.4 ${SANS}; color: #8a8a8a; margin-top: 1px; }
    .check.dim .cname, .check.dim .chint { color: #bdbdbd; }
    .btn:disabled { opacity: .45; cursor: default; }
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
    .nav { display: flex; gap: 15px; padding: 10px 16px 0; }
    .nav button { font: inherit; font-size: 15px; color: #8a8a8a; background: none; border: 0; border-radius: 0;
                  border-bottom: 1px solid transparent; padding: 0 0 4px; cursor: pointer; }
    .nav button:hover, .nav button.on { color: #1a1a1a; }
    .nav button.on { border-bottom-color: #1a1a1a; }
    .find { flex: 1; min-height: 0; display: flex; flex-direction: column; padding: 16px 18px 0; }
    .search { font: inherit; font-size: 22px; color: #1a1a1a; background: #fff; border: 0; border-radius: 0;
              border-bottom: 1px solid #1a1a1a; padding: 4px 0 6px; width: 100%; outline: none; }
    .search::placeholder { color: #8a8a8a; }
    .meta { color: #8a8a8a; font: 400 12.5px/1.5 ${SANS}; font-variant-numeric: tabular-nums; margin: 8px 0; }
    .meta .lnk { font-size: 12.5px; margin: 0 0 0 10px; }
    .list { list-style: none; margin: 0 -18px; padding: 0; flex: 1; min-height: 0; overflow-y: auto; }
    .item { padding: 6px 18px 6px 16px; border-left: 2px solid transparent; cursor: pointer; }
    .item.on { border-left-color: #1a1a1a; background: #f6f6f6; }
    .item .nm { font: 500 14px/1.35 ${SANS}; letter-spacing: -.005em; overflow-wrap: anywhere; }
    .item .sb { font: 400 12px/1.4 ${SANS}; color: #8a8a8a; font-variant-numeric: tabular-nums; margin-top: 1px; }
    .none { color: #8a8a8a; font-size: 15px; margin: 0; padding: 6px 0; }
    .none:empty { display: none; }
    .alab { margin: 12px 0 4px; font-size: 11.5px; letter-spacing: .25em; text-transform: uppercase; color: #8a8a8a; }
    .sb:empty { display: none; }
    .limiton { margin: 0 0 6px; font-size: 14px; color: #1a1a1a; overflow-wrap: anywhere; }
    .limiton:empty { display: none; }
    .adminline { margin: 0 0 12px; font-size: 14px; color: #8a8a8a; }
    .adminline:empty { display: none; }
    .adminline .lnk { font-size: 14px; margin: 0; }
    .prog { padding: 12px 16px 2px; }
    .ptop { display: flex; justify-content: space-between; font-size: 13px; letter-spacing: .08em; text-transform: uppercase; color: #1a1a1a; }
    .track { height: 2px; background: #e6e6e6; margin: 8px 0 6px; }
    .fill { height: 2px; width: 0; background: #1a1a1a; transition: width .6s ease; }
    .prog .sb { margin: 0; font: 400 12px/1.4 ${SANS}; font-variant-numeric: tabular-nums; }
    .tools { display: flex; align-items: baseline; gap: 16px; }
    .fullb { font-size: 17px; line-height: 1; cursor: pointer; }
    .fullb:hover { color: #1a1a1a; }
    .closed .fullb { display: none; }
    .full { width: 100vw; border-left: 0; }
    .full .find, .full .work { width: 100%; max-width: 1180px; margin: 0 auto; padding-left: 28px; padding-right: 28px; }
    .full .find .list { margin: 0 -28px; }
    .full .prog { width: 100%; max-width: 1180px; margin: 0 auto; padding-left: 28px; padding-right: 28px; }
    .full .nav { width: 100%; max-width: 1180px; margin: 0 auto; padding-left: 28px; padding-right: 28px; }
    .full .landing { padding-top: 24px; }
    .full .stud { display: grid; grid-template-columns: minmax(300px, 380px) 1fr; grid-template-rows: auto auto auto minmax(0, 1fr);
                  column-gap: 44px; max-width: 1180px; }
    .full .stud > .eyebrow, .full .stud > .search, .full .stud > .meta { grid-column: 1; }
    .full .stud > .list { grid-column: 1; grid-row: 4; }
    .full .stud > .none { grid-column: 1; grid-row: 5; }
    .full .stud > .detail { grid-column: 2; grid-row: 1 / span 5; margin: 0; padding: 0 0 16px 28px; border-left: 1px solid #e6e6e6; }
    .full .detail .back { display: none; }
    .list, .detail, pre { overscroll-behavior: contain; }
    .limited { margin: 4px 0 10px; }
    .detail { flex: 1; min-height: 0; overflow-y: auto; margin: 0 -18px; padding: 4px 18px 12px; }
    .sname { font-size: 24px; line-height: 1.2; margin: 8px 0 2px; }
    .sb2 { margin: 0 0 6px; font: 400 12.5px/1.4 ${SANS}; font-variant-numeric: tabular-nums; color: #8a8a8a; }
    .cline { font: 400 14px/1.4 ${SANS}; margin: 6px 0 0; overflow-wrap: anywhere; }
    .cline a { color: #1a1a1a; text-decoration: underline; text-decoration-color: #c8c8c8; text-underline-offset: .2em; }
    .cline a:hover { text-decoration-color: #1a1a1a; }
    .detail .sb { font: 400 12px/1.4 ${SANS}; font-variant-numeric: tabular-nums; color: #8a8a8a; margin: 0 0 6px; overflow-wrap: anywhere; }
    .hint { margin: 0 0 6px; font-size: 14px; color: #8a8a8a; }
    .flabel { display: block; font-size: 11.5px; letter-spacing: .25em; text-transform: uppercase; color: #8a8a8a; margin: 8px 0 0; }
    .limitbox { display: block; font: 15px/1.4 ui-monospace, Consolas, monospace; color: #1a1a1a; width: 100%; margin-top: 3px;
                border: 1px solid #c8c8c8; border-radius: 0; padding: 6px 8px; outline: none; background: #fff; text-transform: none; letter-spacing: 0; }
    .limitbox:focus { border-color: #1a1a1a; }
    .limited .row { margin: 8px 0 0; }
    .btn.small { padding: 7px 16px; margin-right: 14px; }
    .alab { overflow-wrap: anywhere; letter-spacing: .12em; }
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
  for (const w of [400, 500]) {
    if (!INTER_B64[w]) continue;
    const f = new FontFace('Inter', bytes(INTER_B64[w]).buffer, {weight: String(w)});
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
    const fullB = el('span', '\u2922', [], 'fullb');          // expand to the whole window / back
    fullB.setAttribute('role', 'button');
    fullB.onclick = (e) => { e.stopPropagation(); setFull(!full); };
    const bar = el('div', '', [mark, el('span', '', [fullB, arrow], 'tools')], 'bar');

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
      el('p', 'Every assignment, submission and extension, in one view.', [], 'lede'),
      btn('Begin', () => { setView('find'); focusSearch(); }, 'btn'),
    ], 'landing');

    // working view
    const probeB = btn('Probe this page', () => call('probe'), 'lnk');
    // what to sync: tick the steps, then one button runs them in order (the choice is remembered on this machine)
    const SYNC_STEPS = [
      ['courses', 'Course list', 'your own courses, and your admin accounts'],
      ['admin', 'Admin courses', 'courses in your limit that you are not enrolled on'],
      ['assignments', 'Assignments', 'every assignment with a deadline'],
      ['extensions', 'Extensions', 'overrides that name students (also reads assignments)'],
      ['students', 'Students', 'class lists, for search by name or number (slow)'],
    ];
    let picked;
    try { picked = JSON.parse(localStorage.getItem('lh_sync') || 'null'); } catch (e) { picked = null; }
    if (!Array.isArray(picked)) picked = ['courses', 'admin', 'assignments', 'extensions'];
    const boxes = {};
    const syncB = btn('Sync now', () => call('sync', SYNC_STEPS.map(x => x[0]).filter(k => boxes[k].checked)), 'btn');
    const syncCheck = () => {
      const on = SYNC_STEPS.map(x => x[0]).filter(k => boxes[k].checked);
      try { localStorage.setItem('lh_sync', JSON.stringify(on)); } catch (e) {}
      boxes.assignments.disabled = boxes.extensions.checked;       // the sweep reads the same pages
      boxes.assignments.parentNode.classList.toggle('dim', boxes.extensions.checked);
      syncB.dataset.none = on.length ? '' : '1';
      syncB.disabled = !on.length || syncBusy;
    };
    let syncBusy = false;
    const checks = el('div', '', SYNC_STEPS.map(([k, name, hint]) => {
      const cb = el('input'); cb.type = 'checkbox'; cb.checked = picked.includes(k); cb.onchange = syncCheck;
      boxes[k] = cb;
      return el('label', '', [cb, el('span', '', [el('span', name, [], 'cname'), el('span', hint, [], 'chint')])], 'check');
    }), 'checks');
    syncCheck();
    const stopB = btn('Stop', () => call('stop'), 'lnk');
    const csvB = btn('Download CSV', download, 'lnk');
    const clearB = btn('Clear', () => call('clear'), 'lnk');
    const status = el('p', 'Ready. A sweep reads the courses inside your limit.', [], 'status');
    const out = el('pre');
    const work = el('div', '', [
      el('p', 'Sync', [], 'eyebrow'), el('h1', 'Update from Canvas', [], 'title'), status,
      checks, el('div', '', [syncB], 'row'),
      el('div', '', [probeB, stopB, csvB, clearB], 'row'),
      out,
    ], 'work');

    // course switcher: type to narrow, arrows to move, Enter to go (Ctrl/Shift+Enter: new tab)
    const search = el('input', '', [], 'search');
    search.type = 'text';
    search.placeholder = 'Search your courses';
    search.autocomplete = 'off';
    search.spellcheck = false;
    search.setAttribute('aria-label', 'Search your courses');
    const metaText = el('span');
    const refreshB = btn('Refresh', () => { refreshing = true; showMeta(); call('refresh').then(applyCourses); }, 'lnk');
    const list = el('ul', '', [], 'list');
    list.setAttribute('role', 'listbox');
    const noneEl = el('p', '', [], 'none');
    // limit: a code filter and a term filter; commas inside one mean "or", and a course must pass both
    const limitB = btn('Limit', () => toggleLimit(), 'lnk');
    const limitOn = el('p', '', [], 'limiton');
    const field = (label, placeholder) => {
      const i = el('input', '', [], 'limitbox');
      i.type = 'text'; i.placeholder = placeholder; i.spellcheck = false; i.autocomplete = 'off';
      i.setAttribute('aria-label', label);
      i.addEventListener('keydown', (e) => {
        e.stopPropagation();
        if (e.key === 'Enter') { applyLimit(); e.preventDefault(); } else if (e.key === 'Escape') toggleLimit();
      });
      i.addEventListener('keyup', (e) => e.stopPropagation());
      i.addEventListener('keypress', (e) => e.stopPropagation());
      return [el('label', label, [i], 'flabel'), i];
    };
    const [codeL, codeBox] = field('Code', 'BIOS, LIFE');
    const [termL, termBox] = field('Term', '202627');
    const applyB = btn('Apply', () => applyLimit(), 'btn small');
    const noLimitB = btn('Show all', () => { codeBox.value = ''; termBox.value = ''; applyLimit(); }, 'lnk');
    const limitEd = el('div', '', [
      el('p', 'Commas mean \u201cor\u201d. Code matches the course code only (BIOS101), term the year (202627 or 2026-27).', [], 'hint'),
      codeL, termL, el('div', '', [applyB, noLimitB], 'row')], 'limited');
    limitEd.hidden = true;
    const find = el('div', '', [search, el('p', '', [metaText, refreshB, limitB], 'meta'), limitOn, limitEd, list, noneEl], 'find');

    // admin view: only for people Canvas shows admin accounts to (the tab stays hidden otherwise)
    const asearch = el('input', '', [], 'search');
    asearch.type = 'text'; asearch.placeholder = 'Search every course in an account'; asearch.autocomplete = 'off';
    asearch.spellcheck = false;
    asearch.setAttribute('aria-label', 'Search every course in an account');
    const alist = el('ul', '', [], 'list');
    alist.setAttribute('role', 'listbox');
    const adminB = btn('Find admin courses', () => { finding = true; showMeta(); call('admin').then(applyCourses); }, 'lnk');
    const adminNote = el('span');
    const adminLine = el('p', '', [adminNote, adminB], 'adminline');
    const alab = el('p', '', [], 'alab');
    const adminView = el('div', '', [
      el('p', 'Admin', [], 'eyebrow'),
      el('p', 'Courses you administer but are not enrolled on.', [], 'hint'),
      adminLine, asearch, alab, alist], 'find');

    // students view: type a name or 9-digit number; pick one to see their courses and extensions
    const ssearch = el('input', '', [], 'search');
    ssearch.type = 'text'; ssearch.placeholder = 'Name or student number'; ssearch.autocomplete = 'off';
    ssearch.spellcheck = false;
    ssearch.setAttribute('aria-label', 'Search students by name or student number');
    const smetaText = el('span');
    const sreadB = btn('Read students', () => { sreading = true; showSMeta(); call('students_read').then(applyStudents); }, 'lnk');
    const slist = el('ul', '', [], 'list');
    slist.setAttribute('role', 'listbox');
    const snone = el('p', '', [], 'none');
    const sdetail = el('div', '', [], 'detail');
    sdetail.hidden = true;
    // assignments view: every assignment with a deadline in the limited courses; type to narrow, open one in a new tab
    const xsearch = el('input', '', [], 'search');
    xsearch.type = 'text'; xsearch.placeholder = 'Assignment title or course'; xsearch.autocomplete = 'off';
    xsearch.spellcheck = false;
    xsearch.setAttribute('aria-label', 'Search assignments by title or course');
    const xmetaText = el('span');
    const xreadB = btn('Read assignments', () => { xreading = true; showXMeta(); call('assignments_read').then(applyAssignments); }, 'lnk');
    const xlist = el('ul', '', [], 'list');
    xlist.setAttribute('role', 'listbox');
    const xnone = el('p', '', [], 'none');
    const assignView = el('div', '', [
      el('p', 'Assignments', [], 'eyebrow'), xsearch, el('p', '', [xmetaText, xreadB], 'meta'), xlist, xnone], 'find');
    assignView.hidden = true;
    const studentsView = el('div', '', [
      el('p', 'Students', [], 'eyebrow'), ssearch, el('p', '', [smetaText, sreadB], 'meta'), slist, snone, sdetail], 'find stud');

    const here = (location.pathname.match(/^\/courses\/(\d+)/) || [])[1];
    let all = [], cv = -1, updated = 0, refreshing = false, loading = false, shown = [], matched = 0, sel = 0;
    let xreading = false, xnote = '', xv = -1, xtotal = 0, xread = 0, xupdated = 0, xmatches = 0, xhits = [], xsel = 0, xquery = 0;
    let sreading = false, snote = '', sv = -1, speople = 0, sread = 0, supdated = 0, shits = [], ssel = 0, squery = 0;
    let accounts = [], entries = [], aentries = [], asel = 0;   // entries: what the course list shows; aentries: the admin accounts
    let finding = false, note = '', adminCount = 0, adminFor = '';   // the search of your admin accounts
    let scope = {codes: [], terms: []}, total = 0;   // the saved limit, and how many courses there are without it
    const limited = () => scope.codes.length > 0 || scope.terms.length > 0;
    const describe = () => [scope.codes.length ? 'code ' + scope.codes.join(' or ') : '',
                            scope.terms.length ? 'term ' + scope.terms.join(' or ') : ''].filter(Boolean).join('  and  ');
    const toggleLimit = () => {
      limitEd.hidden = !limitEd.hidden;
      if (!limitEd.hidden) { codeBox.value = scope.codes.join(', '); termBox.value = scope.terms.join(', '); codeBox.focus(); }
      else focusSearch();
    };
    const applyLimit = () => {
      const terms = (v) => v.split(',').map(t => t.trim()).filter(Boolean);
      call('scope', {codes: terms(codeBox.value), terms: terms(termBox.value)})
        .then(r => { applyCourses(r); limitEd.hidden = true; sel = 0; render(); focusSearch(); });
    };
    const prep = (c) => Object.assign(c, {h: [c.name, c.nick, c.term, c.role].join(' ').toLowerCase()});
    const score = (c, toks) => {       // every word must match: as a word start 3, inside a word 2, scattered letters 1
      let total = 0;
      for (const t of toks) {
        const i = c.h.indexOf(t);
        if (i >= 0) { total += (i === 0 || /[^a-z0-9]/.test(c.h[i - 1])) ? 3 : 2; continue; }
        if (t.length < 3) return -1;
        let j = 0;
        for (let k = 0; k < c.h.length && j < t.length; k++) if (c.h[k] === t[j]) j++;
        if (j < t.length) return -1;
        total += 1;
      }
      return total;
    };
    const ago = (t) => {
      const s = Math.max(0, Date.now() / 1000 - t);
      if (s < 90) return 'just now';
      if (s < 5400) return Math.round(s / 60) + ' min ago';
      if (s < 129600) return Math.round(s / 3600) + ' h ago';
      return Math.round(s / 86400) + ' days ago';
    };
    const showMeta = () => {
      const q = search.value.trim();
      metaText.textContent = refreshing ? (all.length ? 'Updating your courses...' : 'Reading your courses...')
        : !all.length ? 'No courses yet.'
        : (q ? matched + ' of ' + all.length : all.length) + (limited() ? ' of ' + total : '') + ' courses \u00b7 updated ' + ago(updated);
      refreshB.hidden = refreshing;
      limitB.textContent = limited() ? 'Limit: on' : 'Limit';
      limitOn.textContent = limited() ? 'Only ' + describe() : '';
      const now = describe().replace(/\s+/g, ' ');
      adminB.hidden = finding || !limited();
      adminB.textContent = adminCount ? 'Search again' : 'Find admin courses';
      adminNote.textContent = finding ? (note || 'Searching your admin accounts...') + ' '
        : adminCount ? adminCount + ' more from your admin accounts' + (adminFor && adminFor !== now ? ' (limit changed since)' : '') + '. '
        : limited() ? 'None read yet. ' : 'Set a limit in Courses first, then read the matching admin courses. ';
    };
    const go = (entry, newTab) => {
      if (newTab) window.open(entry.url, '_blank', 'noopener'); else location.href = entry.url;
    };
    const hilite = (scroll) => {
      [...list.children].forEach((li, i) => li.classList.toggle('on', i === sel));
      if (scroll && list.children[sel]) list.children[sel].scrollIntoView({block: 'nearest'});
    };
    const ahilite = (scroll) => {
      [...alist.children].forEach((li, i) => li.classList.toggle('on', i === asel));
      if (scroll && alist.children[asel]) alist.children[asel].scrollIntoView({block: 'nearest'});
    };
    // Canvas's own admin search page does the looking; we only send it your words
    const renderAccounts = () => {
      const raw = asearch.value.trim();
      aentries = accounts.map(a => ({name: a.name,
        sub: raw ? 'Search \u201c' + raw + '\u201d in every course here' : 'Browse every course here',
        url: '/accounts/' + a.id + (raw ? '?search_term=' + encodeURIComponent(raw) : '')}));
      asel = Math.min(asel, Math.max(0, aentries.length - 1));
      alist.replaceChildren(...aentries.map((e, i) => {
        const li = el('li', '', [el('div', e.name, [], 'nm'), el('div', e.sub, [], 'sb')], 'item');
        li.setAttribute('role', 'option');
        li.onclick = (ev) => go(e, ev.ctrlKey || ev.metaKey || ev.shiftKey);
        li.onmousemove = (ev) => { if ((ev.movementX || ev.movementY) && asel !== i) { asel = i; ahilite(false); } };
        return li;
      }));
      alab.textContent = aentries.length ? 'Search all of Canvas\u2019s courses in' : '';
      ahilite(false);
    };
    const render = () => {
      const raw = search.value.trim();
      const toks = raw.toLowerCase().split(/\s+/).filter(Boolean);
      const rows = [];
      for (const c of all) { const s = toks.length ? score(c, toks) : 0; if (s >= 0) rows.push([c, s]); }
      rows.sort((a, b) => b[1] - a[1] || b[0].year - a[0].year
        || (a[0].role === 'Teacher' ? 0 : 1) - (b[0].role === 'Teacher' ? 0 : 1) || a[0].name.localeCompare(b[0].name));
      matched = rows.length;
      shown = rows.slice(0, 40).map(x => x[0]);
      // a bare number is a course ID: admins can open courses that are in nobody's list
      const jump = /^\d{3,}$/.test(raw) ? [{name: 'Go to course ' + raw, sub: '/courses/' + raw, url: '/courses/' + raw}] : [];
      const mine = jump.concat(shown.map(c => ({
        name: c.name, url: '/courses/' + c.id,
        sub: [c.term.replace(' Academic Year', ''), c.role !== 'Teacher' ? c.role : '',
              c.pub ? '' : 'unpublished', c.id === here ? 'you are here' : ''].filter(Boolean).join(' \u00b7 ')})));
      entries = mine;
      sel = Math.min(sel, Math.max(0, entries.length - 1));
      const build = (e, i) => {
        const li = el('li', '', [el('div', e.name, [], 'nm'), el('div', e.sub, [], 'sb')], 'item');
        li.setAttribute('role', 'option');
        li.onclick = (ev) => go(e, ev.ctrlKey || ev.metaKey || ev.shiftKey);
        // only a real mouse move counts: a redraw under a resting pointer must not steal the keyboard selection
        li.onmousemove = (ev) => { if ((ev.movementX || ev.movementY) && sel !== i) { sel = i; hilite(false); } };
        return li;
      };
      list.replaceChildren(...mine.map((e, i) => build(e, i)));
      noneEl.textContent = !mine.length ? (all.length ? 'No course in your list matches.' : '')
        : matched > shown.length ? (matched - shown.length) + ' more in your list. Keep typing.' : '';
      hilite(false);
      showMeta();
    };
    const applyCourses = (r) => {
      loading = false;
      if (!r) return;
      all = r.list.map(prep); cv = r.version; updated = r.updated; refreshing = r.refreshing;
      accounts = r.accounts || [];
      renderAccounts(); paint();
      scope = r.scope || {codes: [], terms: []}; total = r.total || all.length;
      adminCount = r.admin || 0; adminFor = r.admin_for || ''; finding = !!r.finding;
      render();
    };
    // ---- students
    const dateText = (iso) => iso ? new Date(iso).toLocaleDateString('en-GB', {day: 'numeric', month: 'short', year: 'numeric'}) : 'none';
    const showSMeta = () => {
      smetaText.textContent = sreading ? 'Reading students: ' + (snote || 'starting') + ' '
        : !speople ? (limited() ? 'No students read yet. ' : 'Set a limit in Courses first. ')
        : speople + ' students in ' + sread + ' courses \u00b7 read ' + ago(supdated) + ' ';
      sreadB.hidden = sreading || !limited();
      sreadB.textContent = speople ? 'Read again' : 'Read students';
    };
    // ---- assignments
    const whenText = (iso) => new Date(iso).toLocaleString('en-GB', {weekday: 'short', day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit'});
    const showXMeta = () => {
      xmetaText.textContent = xreading ? 'Reading assignments: ' + (xnote || 'starting') + ' '
        : !xread ? (limited() ? 'No assignments read yet. ' : 'Set a limit in Courses first. ')
        : xtotal + ' assignments with deadlines in ' + xread + ' courses \u00b7 read ' + ago(xupdated) + ' ';
      xreadB.hidden = xreading || !limited();
      xreadB.textContent = xread ? 'Read again' : 'Read assignments';
    };
    const hiliteX = () => [...xlist.children].forEach((li, i) => li.classList.toggle('on', i === xsel));
    const openAssignment = (h) => {
      if (!/^\d+$/.test(h.course_id) || !/^\d+$/.test(h.id)) return;
      if (full) setFull(false);                                   // from full page, drop back to the sidebar so Canvas shows
      window.open('/courses/' + h.course_id + '/assignments/' + h.id, '_blank', 'noopener,noreferrer');
    };
    let xsig = '';
    const renderAssignments = () => {
      const sig = JSON.stringify(xhits);
      if (sig !== xsig) {                                           // a read adds courses all the time: redraw only on a real change
      xsig = sig;
      const keep = xlist.scrollTop;
      xlist.replaceChildren(...xhits.map((h, i) => {
        const due = h.due ? 'due ' + whenText(h.due) : 'multiple dates';
        const li = el('li', '', [el('div', h.title || 'Assignment', [], 'nm'), el('div', h.course_name.split(' - ')[0] + ' \u00b7 ' + due, [], 'sb')], 'item');
        li.setAttribute('role', 'option');
        li.onclick = () => openAssignment(h);
        li.onmousemove = (ev) => { if ((ev.movementX || ev.movementY) && xsel !== i) { xsel = i; hiliteX(); } };
        return li;
      }));
      xlist.scrollTop = keep;
      }
      xnone.textContent = !xread ? '' : xhits.length ? (xmatches > xhits.length ? xmatches - xhits.length + ' more. Keep typing.' : '') : 'No assignment matches.';
      xsel = Math.min(xsel, Math.max(0, xhits.length - 1));
      hiliteX(); showXMeta();
    };
    const applyAssignments = (r) => {
      if (!r) return;
      xtotal = r.assignments; xread = r.read_courses; xupdated = r.updated; xreading = r.reading; xnote = r.note; xv = r.version;
      xmatches = r.matches; xhits = r.hits; renderAssignments();
    };
    const searchAssignments = () => { const q = ++xquery; call('assignments', xsearch.value).then(r => { if (q === xquery) applyAssignments(r); }); };
    let xtimer = 0;
    xsearch.addEventListener('input', () => { xsel = 0; xlist.scrollTop = 0; clearTimeout(xtimer); xtimer = setTimeout(searchAssignments, 120); });
    xsearch.addEventListener('keydown', (e) => {
      e.stopPropagation();
      if (e.key === 'ArrowDown') { xsel = Math.min(xsel + 1, xhits.length - 1); hiliteX(); e.preventDefault(); }
      else if (e.key === 'ArrowUp') { xsel = Math.max(xsel - 1, 0); hiliteX(); e.preventDefault(); }
      else if (e.key === 'Enter' && xhits[xsel]) openAssignment(xhits[xsel]);
      else if (e.key === 'Escape') { if (xsearch.value) { xsearch.value = ''; searchAssignments(); } else xsearch.blur(); }
    });
    xsearch.addEventListener('keyup', (e) => e.stopPropagation());
    xsearch.addEventListener('keypress', (e) => e.stopPropagation());
    const hiliteS = () => [...slist.children].forEach((li, i) => li.classList.toggle('on', i === ssel));
    const showStudent = async (id) => {
      const d = await call('student', id);
      if (!d) return;
      const lines = [];
      const back = btn('\u2039 Back to results', () => { sdetail.hidden = true; slist.hidden = false; snone.hidden = false; ssearch.focus(); }, 'lnk back');
      lines.push(back, el('p', d.name, [], 'sname'), el('p', d.number ? 'Student number ' + d.number : 'No 9-digit number on file (' + (d.sis || 'no SIS ID') + ')', [], 'sb2'),
        el('p', 'Support plan: not checked yet (plan file and Canvas marker still to be set up)', [], 'sb2'));
      lines.push(el('p', 'Courses (' + d.courses.length + ')', [], 'alab'));
      d.courses.forEach(c => lines.push(el('div', c.name, [], 'cline')));
      const ext = d.extensions.filter(x => x.is_extension === 'True');
      lines.push(el('p', d.swept ? 'Extensions (' + ext.length + ')' : 'Extensions', [], 'alab'));
      if (!d.swept) lines.push(el('p', 'Run a sweep in the Sync tab first.', [], 'sb2'));
      else if (!ext.length) lines.push(el('p', 'None in the last sweep.', [], 'sb2'));
      ext.forEach(x => {
        const bits = [];
        if (x.due_days && Number(x.due_days) > 0) bits.push('due +' + x.due_days + ' d');
        if (x.lock_days && Number(x.lock_days) > 0) bits.push('closes +' + x.lock_days + ' d');
        if (!bits.length) bits.push('due ' + dateText(x.due));
        const shared = Number(x.shared_with) > 5 ? ' \u00b7 with ' + x.shared_with + ' students' : '';
        // a real link to the assignment (numeric ids only), so ctrl-click and middle-click work too
        const title = el('div', '', [], 'cline');
        if (/^\d+$/.test(x.course_id) && /^\d+$/.test(x.assignment_id)) {
          const a = el('a', x.assignment_title || 'Assignment');
          a.href = '/courses/' + x.course_id + '/assignments/' + x.assignment_id;
          a.onclick = () => { if (full) setFull(false); };      // from full page, drop back to the sidebar so Canvas shows
          a.target = '_blank'; a.rel = 'noopener noreferrer';   // new tab: this page (and the student list) stays as it is
          title.appendChild(a);
        } else title.textContent = x.assignment_title || 'Assignment';
        lines.push(el('div', '', [title,
          el('div', x.course_name + ' \u00b7 ' + bits.join(', ') + shared, [], 'sb')]));
      });
      sdetail.replaceChildren(...lines);
      sdetail.hidden = false; slist.hidden = !full ? true : false; snone.hidden = !full ? true : false;
    };
    let ssig = '';
    const renderStudents = () => {
      const sig = JSON.stringify(shits);
      if (sig !== ssig) {
      ssig = sig;
      const keep = slist.scrollTop;
      slist.replaceChildren(...shits.map((h, i) => {
        const li = el('li', '', [el('div', h.name, [], 'nm'), el('div', [h.number, h.courses + (h.courses === 1 ? ' course' : ' courses')].filter(Boolean).join(' \u00b7 '), [], 'sb')], 'item');
        li.setAttribute('role', 'option');
        li.onclick = () => showStudent(h.id);
        li.onmousemove = (ev) => { if ((ev.movementX || ev.movementY) && ssel !== i) { ssel = i; hiliteS(); } };
        return li;
      }));
      slist.scrollTop = keep;
      }
      snone.textContent = !ssearch.value.trim() ? (speople ? 'Type a name or a 9-digit student number.' : '')
        : shits.length ? '' : 'No student matches.';
      ssel = Math.min(ssel, Math.max(0, shits.length - 1));
      hiliteS(); showSMeta();
    };
    const applyStudents = (r) => {
      if (!r) return;
      speople = r.people; sread = r.read_courses; supdated = r.updated; sreading = r.reading; snote = r.note; sv = r.version;
      shits = r.hits; renderStudents();
    };
    const searchStudents = () => { const q = ++squery; call('students', ssearch.value).then(r => { if (q === squery) applyStudents(r); }); };
    let stimer = 0;
    ssearch.addEventListener('input', () => { ssel = 0; slist.scrollTop = 0; sdetail.hidden = true; slist.hidden = false; clearTimeout(stimer); stimer = setTimeout(searchStudents, 120); });
    ssearch.addEventListener('keydown', (e) => {
      e.stopPropagation();
      if (e.key === 'ArrowDown') { ssel = Math.min(ssel + 1, shits.length - 1); hiliteS(); e.preventDefault(); }
      else if (e.key === 'ArrowUp') { ssel = Math.max(ssel - 1, 0); hiliteS(); e.preventDefault(); }
      else if (e.key === 'Enter' && shits[ssel]) showStudent(shits[ssel].id);
      else if (e.key === 'Escape') { if (ssearch.value) { ssearch.value = ''; searchStudents(); } else ssearch.blur(); }
    });
    ssearch.addEventListener('keyup', (e) => e.stopPropagation());
    ssearch.addEventListener('keypress', (e) => e.stopPropagation());
    const focusSearch = () => setTimeout(() => { search.focus(); search.select(); }, 0);
    search.addEventListener('input', () => { sel = 0; list.scrollTop = 0; render(); });
    search.addEventListener('keydown', (e) => {
      e.stopPropagation();           // Canvas has its own keyboard shortcuts: keep typing to ourselves
      if (e.key === 'ArrowDown') { sel = Math.min(sel + 1, entries.length - 1); hilite(true); e.preventDefault(); }
      else if (e.key === 'ArrowUp') { sel = Math.max(sel - 1, 0); hilite(true); e.preventDefault(); }
      else if (e.key === 'Enter' && entries[sel]) go(entries[sel], e.ctrlKey || e.metaKey || e.shiftKey);
      else if (e.key === 'Escape') { if (search.value) { search.value = ''; sel = 0; render(); } else search.blur(); }
    });
    asearch.addEventListener('input', () => { asel = 0; renderAccounts(); });
    asearch.addEventListener('keydown', (e) => {
      e.stopPropagation();
      if (e.key === 'ArrowDown') { asel = Math.min(asel + 1, aentries.length - 1); ahilite(true); e.preventDefault(); }
      else if (e.key === 'ArrowUp') { asel = Math.max(asel - 1, 0); ahilite(true); e.preventDefault(); }
      else if (e.key === 'Enter' && aentries[asel]) go(aentries[asel], e.ctrlKey || e.metaKey || e.shiftKey);
      else if (e.key === 'Escape') { if (asearch.value) { asearch.value = ''; asel = 0; renderAccounts(); } else asearch.blur(); }
    });
    asearch.addEventListener('keyup', (e) => e.stopPropagation());
    asearch.addEventListener('keypress', (e) => e.stopPropagation());
    search.addEventListener('keyup', (e) => e.stopPropagation());
    search.addEventListener('keypress', (e) => e.stopPropagation());

    const navFind = btn('Courses', () => { setView('find'); focusSearch(); }, '');
    const navWork = btn('Sync', () => setView('work'), '');
    const navAdmin = btn('Admin', () => { setView('admin'); setTimeout(() => asearch.focus(), 0); }, '');
    const navAssign = btn('Assignments', () => { setView('assignments'); setTimeout(() => xsearch.focus(), 0); searchAssignments(); }, '');
    const navStudents = btn('Students', () => { setView('students'); setTimeout(() => ssearch.focus(), 0); searchStudents(); }, '');
    const progLabel = el('span'), progPct = el('span'), progFill = el('div', '', [], 'fill');
    const progDetail = el('p', '', [], 'sb');
    const prog = el('div', '', [el('div', '', [progLabel, progPct], 'ptop'), el('div', '', [progFill], 'track'), progDetail], 'prog');
    prog.hidden = true;
    const dur = (sec) => {
      sec = Math.max(0, Math.round(sec));
      if (sec < 90) return sec + ' s';
      const m = Math.round(sec / 60);
      return m < 90 ? m + ' min' : Math.floor(m / 60) + ' h ' + String(m % 60).padStart(2, '0') + ' min';
    };
    const showProgress = (p) => {
      prog.hidden = !p || !open;
      if (!p) return;
      const pct = p.total ? Math.min(100, Math.round(100 * p.done / p.total)) : 0;
      progLabel.textContent = p.label;
      progPct.textContent = pct + '%';
      progFill.style.width = pct + '%';
      const rate = p.total && p.done > 0 && p.elapsed > 0 ? p.done / (p.elapsed / 60) : 0;     // per minute, over the whole run so far
      progDetail.textContent = (p.total ? p.done + ' of ' + p.total + ' ' + p.unit + ' \u00b7 ' : '')
        + (rate ? rate.toFixed(rate < 10 ? 1 : 0) + '/min \u00b7 about ' + dur((p.total - p.done) / rate * 60) + ' left \u00b7 ' + dur(p.elapsed) + ' elapsed'
                : (p.total ? 'working out the rate \u00b7 ' : 'working \u00b7 ') + dur(p.elapsed) + ' elapsed');
    };
    const nav = el('div', '', [navFind, navStudents, navAssign, navAdmin, navWork], 'nav');

    const box = el('div', '', [bar, nav, prog, landing, find, studentsView, assignView, adminView, work], 'box');
    root.appendChild(box);

    let full = sessionStorage.getItem('audit_full') === '1';
    let open = sessionStorage.getItem('audit_open') !== '0';
    let view = sessionStorage.getItem('audit_view') || 'landing';
    const paint = () => {
      const big = full && open;                                  // full page: Lighthouse covers the Canvas page
      box.classList.toggle('closed', !open);
      box.classList.toggle('full', big);
      fullB.hidden = !open;
      fullB.textContent = big ? '\u2923' : '\u2922';
      fullB.title = big ? 'Back to the sidebar (Esc)' : 'Full page';
      document.documentElement.style.overflow = big ? 'hidden' : '';
      const v = view === 'admin' && !accounts.length ? 'find' : view;    // no admin accounts: no Admin view
      landing.hidden = !(open && v === 'landing');
      find.hidden = !(open && v === 'find');
      adminView.hidden = !(open && v === 'admin');
      studentsView.hidden = !(open && v === 'students');
      assignView.hidden = !(open && v === 'assignments');
      work.hidden = !(open && v === 'work');
      nav.hidden = !(open && v !== 'landing');
      if (!open) prog.hidden = true;
      navAdmin.hidden = !accounts.length;
      navFind.classList.toggle('on', v === 'find');
      navAdmin.classList.toggle('on', v === 'admin');
      navStudents.classList.toggle('on', v === 'students');
      navAssign.classList.toggle('on', v === 'assignments');
      navWork.classList.toggle('on', v === 'work');
      arrow.textContent = open ? '\u00bb' : '\u00ab';
      bar.title = open ? 'Fold the panel' : 'Open Lighthouse';
      // push the page left so the sidebar never covers Canvas content
      document.documentElement.style.marginRight = big ? '' : (open ? W_OPEN : W_SHUT) + 'px';
    };
    const setFull = (on) => {
      full = on; sessionStorage.setItem('audit_full', on ? '1' : '0'); paint();
      if (!on || view === 'find') focusSearch();
    };
    const setView = (v) => { view = v; sessionStorage.setItem('audit_view', v); paint(); };
    bar.onclick = () => { open = !open; sessionStorage.setItem('audit_open', open ? '1' : '0'); paint(); };
    paint();

    const call = async (op, arg) => {
      try { return await window.__audit(TOKEN, op, arg); } catch (e) { return null; }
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
      showProgress(r.progress);
      syncBusy = r.busy; probeB.disabled = r.busy; syncCheck();
      stopB.disabled = !r.busy;
      csvB.disabled = !r.csv;
      if (r.busy) status.textContent = 'Working. The progress is under the tabs.';
      else if (status.textContent.startsWith('Working')) status.textContent = 'Idle.';
      if (r.cv !== cv && !loading) { loading = true; call('courses').then(applyCourses); }
      if (r.refreshing !== refreshing) { refreshing = r.refreshing; showMeta(); }
      if (r.finding !== finding || (r.finding && r.note !== note)) { finding = r.finding; note = r.note; showMeta(); }
      if (r.reading !== sreading || (r.reading && r.snote !== snote)) { sreading = r.reading; snote = r.snote; showSMeta(); }
      if (r.sv !== sv) { sv = r.sv; searchStudents(); }
      if (r.areading !== xreading || (r.areading && r.anote !== xnote)) { xreading = r.areading; xnote = r.anote; showXMeta(); }
      if (r.av !== xv) { xv = r.av; searchAssignments(); }
    };
    // Alt+K from anywhere on the page: open the sidebar at the course search
    const onKey = (e) => {
      if (e.key === 'Escape' && full && open) { e.preventDefault(); e.stopPropagation(); setFull(false); return; }
      if (e.altKey && !e.ctrlKey && !e.metaKey && e.code === 'KeyK') {
        e.preventDefault(); e.stopPropagation();
        open = true; sessionStorage.setItem('audit_open', '1');
        setView('find'); focusSearch();
      }
    };
    document.addEventListener('keydown', onKey, true);
    document.documentElement.appendChild(host);
    loading = true; call('courses').then(applyCourses);
    searchStudents();
    searchAssignments();
    poll();
    const timer = setInterval(poll, 1000);
    host._lhStop = () => {
      clearInterval(timer);
      document.removeEventListener('keydown', onKey, true);
      host.remove();
      document.documentElement.style.marginRight = '';
      document.documentElement.style.overflow = '';
    };
  };

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mount);
  else mount();
})();
