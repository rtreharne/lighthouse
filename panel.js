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
    .nav { display: flex; gap: 11px; padding: 10px 14px 0; }
    .nav button { font: inherit; font-size: 14px; color: #8a8a8a; background: none; border: 0; border-radius: 0;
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
    .fullb, .gearb { font-size: 17px; line-height: 1; cursor: pointer; }
    .fullb:hover, .gearb:hover, .gearb.on { color: #1a1a1a; }
    .closed .fullb, .closed .gearb, .closed .site { display: none; }
    .brand { display: flex; align-items: baseline; gap: 12px; min-width: 0; }
    .site { font: 400 11.5px/1 ${SANS}; color: #8a8a8a; letter-spacing: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .settings > .eyebrow { margin-bottom: 20px; }
    .settings .alab { margin: 40px 0 10px; }
    .settings .alab:first-of-type { margin-top: 8px; }
    .settings .hint { margin: 0 0 18px; line-height: 1.55; }
    .settings .hint:empty { display: none; }
    .settings .limitbox { margin: 0 0 18px; padding: 11px 12px; }
    .settings .row { margin: 0 0 14px; }
    .settings .btn.small { margin-right: 0; }
    .ext .xr { padding: 12px 0; border-bottom: 1px solid #e6e6e6; }
    .ext .xr .nm { font: 500 14px/1.35 ${SANS}; overflow-wrap: anywhere; }
    .ext .xr .sb { font: 400 12px/1.5 ${SANS}; color: #8a8a8a; font-variant-numeric: tabular-nums; margin-top: 2px; }
    .ext .xr .nm a { color: inherit; text-decoration: none; }
    .ext .xr .nm a:hover { text-decoration: underline; text-underline-offset: 2px; }
    .ext .xr .sb a { color: inherit; text-decoration: underline; text-underline-offset: 2px; }
    .ext .xr .acts { margin-top: 8px; }
    .ext .xr .acts .lnk { margin-right: 16px; }
    .ext .who { font: 400 12px/1.7 ${SANS}; color: #1a1a1a; margin-top: 8px; overflow-wrap: anywhere; }
    .ext h3 { font: 400 11px/1 ${SANS}; letter-spacing: .22em; text-transform: uppercase; color: #8a8a8a; margin: 34px 0 6px; }
    .settings .sumline { font: 400 13px/1.6 ${SANS}; margin: 6px 0 14px; }
    .settings .daysrow { display: flex; gap: 12px; align-items: center; margin: 0 0 14px; }
    .settings .daysrow input { width: 80px; margin: 0; }
    .settings .sure { margin: 22px 0 0; padding: 18px 20px; }
    .settings .sure p { margin: 0 0 18px; line-height: 1.55; }
    .settings .sure .btn { margin-right: 18px; }
    .sure { margin: 10px 0 0; padding: 12px 14px; border-left: 2px solid #1a1a1a; background: #f6f6f6; font: 400 13.5px/1.5 ${SANS}; }
    .sure p { margin: 0 0 10px; }
    .full { width: 100vw; border-left: 0; }
    .full .find, .full .work { width: 100%; max-width: 1180px; margin: 0 auto; padding-left: 28px; padding-right: 28px; }
    .full .find .list { margin: 0 -28px; }
    .full .prog { width: 100%; max-width: 1180px; margin: 0 auto; padding-left: 28px; padding-right: 28px; }
    .full .nav { width: 100%; max-width: 1180px; margin: 0 auto; padding-left: 28px; padding-right: 28px; }
    .full .landing { padding-top: 24px; }
    .full .stud { display: grid; grid-template-columns: minmax(300px, 380px) 1fr; grid-template-rows: auto auto auto auto minmax(0, 1fr);
                  column-gap: 44px; max-width: 1180px; }
    .full .stud > .eyebrow, .full .stud > .search, .full .stud > .meta, .full .stud > .extbar { grid-column: 1; }
    .full .stud > .eyebrow { grid-row: 1; } .full .stud > .search { grid-row: 2; } .full .stud > .extbar { grid-row: 3; } .full .stud > .meta { grid-row: 4; }
    .full .stud > .list { grid-column: 1; grid-row: 5; }
    .full .stud > .none { grid-column: 1; grid-row: 6; }
    .full .stud > .detail { grid-column: 2; grid-row: 1 / span 6; margin: 0; padding: 0 0 16px 28px; border-left: 1px solid #e6e6e6; }
    .full .stud .detail .back { display: none; }
    .list, .detail, pre { overscroll-behavior: contain; }
    .limited { margin: 4px 0 10px; }
    .detail { flex: 1; min-height: 0; overflow-y: auto; margin: 0 -18px; padding: 4px 18px 12px; }
    .sname { font-size: 24px; line-height: 1.2; margin: 8px 0 2px; }
    .sd { padding-bottom: 56px; padding-right: 28px; }
    .sd .back { margin-bottom: 28px; }
    .sd .sname { margin: 0 0 10px; font-size: 28px; }
    .sd .sb2 { margin: 6px 0; font-size: 13px; }
    .sd .plancard { margin: 40px 0 8px; padding: 26px 28px 30px; border: 1px solid #e6e6e6; }
    .sd .plancard .alab { margin: 0 0 14px; }
    .sd .planstate { margin: 0 0 12px; font: 500 15px/1.4 ${SANS}; color: #1a1a1a; }
    .sd .plancard .hint { margin: 0 0 24px; max-width: 46em; line-height: 1.65; }
    .sd > .alab { margin: 56px 0 16px; }
    .sd .cline { margin: 0; padding: 13px 0; border-bottom: 1px solid #f0f0f0; font-size: 14.5px; }
    .sd .xline { padding: 14px 0; border-bottom: 1px solid #f0f0f0; }
    .sd .xline .cline { border: 0; padding: 0 0 4px; }
    .sb2 { margin: 0 0 6px; font: 400 12.5px/1.4 ${SANS}; font-variant-numeric: tabular-nums; color: #8a8a8a; }
    .stats { display: grid; grid-template-columns: repeat(auto-fit, minmax(130px, 1fr)); gap: 14px 18px; margin: 14px 0 6px; padding: 12px 0; border-top: 1px solid #e6e6e6; border-bottom: 1px solid #e6e6e6; }
    .info { margin: 6px 0 4px; min-height: 2.8em; font: 400 13px/1.4 ${SANS}; font-variant-numeric: tabular-nums; color: #1a1a1a; }
    .legend { margin: 4px 0 6px; font: 400 12px/1.5 ${SANS}; color: #8a8a8a; }
    .rep > * { margin-left: 0; margin-right: 0; }
    .rep .eyebrow { margin-top: 28px; }
    .rep .sname { margin: 10px 0 6px; }
    .rep .stats { margin: 28px 0 12px; padding: 22px 0; gap: 24px 28px; }
    .rep .alab { margin: 44px 0 14px; }
    .rep .cline { margin: 0; padding: 10px 0; border-bottom: 1px solid #f0f0f0; }
    .rep .legend { margin: 14px 0 10px; }
    .rep .info { margin: 14px 0 10px; }
    .rep .callout { margin: 18px 0 12px; padding: 12px 16px; }
    .rep .sb2 { margin: 8px 0; }
    .rep .cline .lnk { font: inherit; padding: 0; text-align: left; text-decoration: underline; text-decoration-color: #c8c8c8; text-underline-offset: .2em; }
    .rep .cline .lnk:hover { text-decoration-color: #1a1a1a; }
    .miss { margin: 6px 0; padding: 6px 10px; border-left: 2px solid #1a1a1a; background: #f6f6f6; }
    .miss .cline { font-weight: 500; }
    .samp { width: 100%; border-collapse: collapse; font: 400 13px/1.4 ${SANS}; font-variant-numeric: tabular-nums; }
    .samp th { text-align: left; font: 400 11px/1.3 ${SANS}; letter-spacing: .1em; text-transform: uppercase; color: #8a8a8a; padding: 0 12px 10px 0; border-bottom: 1px solid #1a1a1a; white-space: nowrap; }
    .samp td { padding: 12px 12px 12px 0; border-bottom: 1px solid #e6e6e6; vertical-align: top; }
    .samp tr.done td { color: #8a8a8a; }
    .samp td.num, .samp th.num { text-align: right; }
    .samp td.chk { text-align: center; } .samp th.chk { text-align: center; }
    .samp input[type=checkbox] { width: 16px; height: 16px; accent-color: #1a1a1a; cursor: pointer; }
    .samp input.note { width: 100%; min-width: 220px; box-sizing: border-box; font: 400 13px/1.4 ${SANS}; padding: 6px 8px; border: 1px solid #e6e6e6; background: #fff; color: #1a1a1a; border-radius: 0; }
    .samp input.note:focus { outline: none; border-color: #1a1a1a; }
    .samp a { color: #1a1a1a; text-decoration: underline; text-decoration-color: #c8c8c8; text-underline-offset: .2em; }
    .samp a:hover { text-decoration-color: #1a1a1a; }
    .samp .lnk { font: inherit; padding: 0; text-decoration: underline; text-decoration-color: #c8c8c8; text-underline-offset: .2em; }
    .peek { position: fixed; z-index: 10; width: 380px; max-width: calc(100vw - 24px); box-sizing: border-box; padding: 14px 16px; background: #fff; border: 1px solid #1a1a1a; box-shadow: 0 6px 24px rgba(0,0,0,.12); pointer-events: none; font: 400 12.5px/1.45 ${SANS}; color: #1a1a1a; }
    .peek .pn { font: 500 14px/1.3 ${SANS}; margin: 0 0 2px; }
    .peek .pm { color: #8a8a8a; margin: 0 0 8px; }
    .peek .pr { display: flex; justify-content: space-between; gap: 12px; padding: 3px 0; border-top: 1px solid #f0f0f0; font-variant-numeric: tabular-nums; }
    .peek .pr span:last-child { white-space: nowrap; color: #555; }
    .peek .pr.miss2 { background: #f6f6f6; border-left: 2px solid #1a1a1a; padding-left: 6px; font-weight: 500; }
    .peek .pc { margin: 8px 0 0; padding-top: 8px; border-top: 1px solid #e6e6e6; color: #555; }
    .callout { margin: 6px 0; padding: 8px 12px; border-left: 2px solid #1a1a1a; background: #f6f6f6; font: 400 13px/1.45 ${SANS}; }
    .stats .nm { font: 500 20px/1.2 ${SANS}; font-variant-numeric: tabular-nums; }
    .cline { font: 400 14px/1.4 ${SANS}; margin: 6px 0 0; overflow-wrap: anywhere; }
    .cline a { color: #1a1a1a; text-decoration: underline; text-decoration-color: #c8c8c8; text-underline-offset: .2em; }
    .detail .sb2 a { color: #1a1a1a; text-decoration: underline; text-decoration-color: #c8c8c8; text-underline-offset: .2em; }
    .detail .sb2 a:hover { text-decoration-color: #1a1a1a; }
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
    /* Polish: one gutter for every edge, Cormorant for display (mark, titles, tabs, search), Inter for everything you read */
    .box { --gx: 28px; }
    .full { --gx: 40px; }
    .bar { padding: 18px var(--gx); gap: 16px; }
    .tools { gap: 14px; flex: none; }
    .nav { display: flex; justify-content: space-between; gap: 10px; padding: 14px var(--gx) 0; }
    .nav button { font-size: 14px; padding-bottom: 5px; white-space: nowrap; }
    .full .nav { justify-content: flex-start; gap: 36px; padding: 18px var(--gx) 0; }
    .full .nav button { font-size: 16.5px; padding-bottom: 6px; }
    .eyebrow { color: #1a1a1a; }
    .years { display: flex; gap: 2px; padding: 14px var(--gx) 0 calc(var(--gx) - 9px); }
    .years button { font: 500 10.5px/1 ${SANS}; letter-spacing: .1em; text-transform: uppercase; color: #8a8a8a; background: none; border: 1px solid transparent; border-radius: 0; padding: 7px 9px; cursor: pointer; white-space: nowrap; }
    .years button:hover { color: #1a1a1a; }

    .years button.on { color: #1a1a1a; border-color: #1a1a1a; }
    .full .years { width: 100%; max-width: 1180px; margin: 0 auto; padding-left: calc(var(--gx) - 9px); padding-right: var(--gx); }
    .years.extbar, .full .years.extbar { width: auto; max-width: none; margin: 0 0 0 -9px; padding: 18px 0 4px 0; flex-wrap: wrap; }
    .settings .daysrow span { font: 400 13px/1 ${SANS}; color: #8a8a8a; }
    .prog, .full .prog { padding: 16px var(--gx) 4px; }
    .landing { padding: 8px var(--gx) 20px; }
    .work, .full .work { padding: 32px var(--gx) 36px; overflow-y: auto; overscroll-behavior: contain; }
    .find, .full .find { padding: 28px var(--gx) 0; }
    .settings, .full .settings { overflow-y: auto; overscroll-behavior: contain; padding-bottom: 56px; }
    .full .settings > * { max-width: 720px; }
    .full .bar { padding-left: max(var(--gx), calc((100vw - 1180px) / 2 + var(--gx))); padding-right: max(var(--gx), calc((100vw - 1180px) / 2 + var(--gx))); }
    .list, .full .find .list { margin: 0 calc(var(--gx) * -1); }
    .item { padding: 10px var(--gx) 10px calc(var(--gx) - 2px); }
    .detail { margin: 0 calc(var(--gx) * -1); padding: 8px var(--gx) 36px; }
    pre { min-height: 160px; }
    .eyebrow { font-size: 13px; letter-spacing: .3em; margin: 0 0 12px; }
    .title { margin: 0 0 10px; }
    .status { font: 400 13.5px/1.65 ${SANS}; margin: 0 0 26px; }
    .lede { font: 400 14px/1.7 ${SANS}; margin: 20px 0 26px; }
    .hint { font: 400 13px/1.65 ${SANS}; margin: 0 0 14px; }
    .none { font: 400 13px/1.6 ${SANS}; padding: 10px 0; }
    .adminline, .limiton { font: 400 13px/1.6 ${SANS}; margin: 0 0 16px; }
    .adminline .lnk { font-size: 13px; }
    .alab, .flabel { font: 500 10.5px/1.4 ${SANS}; letter-spacing: .2em; margin: 22px 0 8px; }
    .check { padding: 10px 0; gap: 14px; }
    .check input { margin-top: 3px; }
    .cname { font: 500 14px/1.45 ${SANS}; }
    .chint { font: 400 12.5px/1.55 ${SANS}; margin-top: 3px; }
    .checks { margin: 0 0 28px; }
    .row { margin: 0 0 20px; }
    .lnk { font: 400 13px/1.4 ${SANS}; margin-right: 18px; text-underline-offset: .25em; }
    .meta .lnk { font-size: 12px; }
    .meta { margin: 12px 0 14px; }
    .btn { font: 500 11px/1 ${SANS}; letter-spacing: .16em; padding: 14px 26px; }
    .btn.small { padding: 11px 20px; }
    .limitbox { font: 400 13.5px/1.4 ${SANS}; padding: 10px 12px; margin-top: 6px; }
    .search { padding: 6px 0 10px; }
    .settings > .eyebrow { margin: 4px 0 20px; }
    .settings .alab, .ext h3 { margin: 48px 0 12px; }
    .settings > .eyebrow + .alab { margin-top: 8px; }
    .settings .hint { margin: 0 0 20px; }
    .settings .limitbox { margin: 0 0 22px; }
    .settings .row { margin: 0 0 20px; }
    .settings .sure { padding: 20px 22px; }
    .ext .xr { padding: 18px 0; }
    .ext .xr .sb a { color: #8a8a8a; text-decoration-color: #c8c8c8; }
    .ext .xr .sb a:hover { color: #1a1a1a; text-decoration-color: #1a1a1a; }
    .settings .sumline { margin: 0 0 8px; }
    .sumline .stats { margin: 6px 0 14px; padding: 18px 0; gap: 18px 24px; }
    .actrow { display: flex; align-items: center; gap: 20px; flex-wrap: wrap; margin: 0 0 22px; }
    .actrow .lnk { margin: 0; }
    .ext .xr.odd { background: #fff200; margin: 0 -14px; padding-left: 14px; padding-right: 14px; border-bottom-color: #f0dc00; }
    .ext .xr.odd .sb { color: #1a1a1a; }
    .actrow .sb { font: 400 12.5px/1.4 ${SANS}; color: #8a8a8a; font-variant-numeric: tabular-nums; margin: 0; }
    .ext .xr .acts { margin-top: 12px; }
    .ext .who { margin-top: 12px; }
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
    const syncTab = el('span', '\u21BB', [], 'gearb');           // update from Canvas (the Sync view)
    syncTab.setAttribute('role', 'button'); syncTab.title = 'Sync: update from Canvas'; syncTab.setAttribute('aria-label', 'Sync: update from Canvas');
    syncTab.onclick = (e) => { e.stopPropagation(); setView(view === 'work' ? 'find' : 'work'); };
    const gearB = el('span', '\u2699', [], 'gearb');           // settings
    gearB.setAttribute('role', 'button'); gearB.title = 'Settings'; gearB.setAttribute('aria-label', 'Settings');
    gearB.onclick = (e) => { e.stopPropagation(); setView(view === 'settings' ? 'find' : 'settings'); };
    const site = el('span', HOST, [], 'site');                 // which Canvas site this is, always in view
    site.title = 'The Canvas site Lighthouse is using';
    const bar = el('div', '', [el('span', '', [mark, site], 'brand'), el('span', '', [syncTab, gearB, fullB, arrow], 'tools')], 'bar');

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
      ['submissions', 'Submissions', 'grades, rubric marks, comments and markers (slow; reads assignments first)'],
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

    // settings view: which Canvas site, and forget everything
    const callS = (op, arg) => window.__audit(TOKEN, op, arg).catch(() => null);
    const sure = (text, yes, onYes, word) => {                 // an inline "are you sure"; with `word`, that word must be typed first
      const b = el('div', '', [], 'sure'); b.hidden = true;
      const msg = el('p', text), yesB = btn(yes, async () => { yesB.disabled = true; await onYes(); }, 'btn small'), noB = btn('Cancel', () => { b.hidden = true; }, 'lnk');
      const typed = el('input', '', [], 'limitbox');
      typed.type = 'text'; typed.autocomplete = 'off'; typed.spellcheck = false; typed.hidden = !word;
      typed.placeholder = word ? 'Type ' + word + ' to confirm' : '';
      typed.setAttribute('aria-label', word ? 'Type ' + word + ' to confirm' : 'Confirm');
      ['keydown', 'keyup', 'keypress'].forEach(k => typed.addEventListener(k, (ev) => ev.stopPropagation()));
      const ready = () => { yesB.disabled = !!word && typed.value.trim().toLowerCase() !== word; };
      typed.addEventListener('input', ready);
      b.append(msg, typed, yesB, noB);
      return {box: b, show: (t) => { if (t) msg.textContent = t; typed.value = ''; ready(); b.hidden = false; }, hide: () => { b.hidden = true; }, msg};
    };
    const urlBox = el('input', '', [], 'limitbox');
    urlBox.type = 'text'; urlBox.spellcheck = false; urlBox.autocomplete = 'off'; urlBox.value = 'https://' + HOST;
    urlBox.setAttribute('aria-label', 'Canvas address');
    ['keydown', 'keyup', 'keypress'].forEach(k => urlBox.addEventListener(k, (ev) => ev.stopPropagation()));
    const urlMsg = el('p', '', [], 'hint');
    const switchAsk = sure('', 'Yes, switch', async () => {
      const r = await callS('set_url', {url: urlBox.value});
      if (r && r.ok) { switchAsk.msg.textContent = 'Switching to ' + r.url + '. Lighthouse is restarting; this window reopens there in a few seconds.'; return; }
      switchAsk.hide(); urlMsg.textContent = (r && r.error) || 'Could not switch.';
    });
    const switchB = btn('Switch site', () => {
      urlMsg.textContent = '';
      const t = urlBox.value.trim().replace(/\/+$/, '').toLowerCase();
      if (t === ('https://' + HOST).toLowerCase() || t === HOST.toLowerCase()) { urlMsg.textContent = 'Lighthouse is already using ' + HOST + '.'; return; }
      switchAsk.show('Switch to ' + urlBox.value.trim() + '? Lighthouse restarts. The data it has for each Canvas site is kept apart, so nothing is mixed up and nothing is lost.');
    }, 'btn small');
    const forgetAsk = sure('This deletes everything Lighthouse has learned on this computer, for every Canvas site: courses, students, grades, rubric marks, moderation samples, ticks and notes. It keeps your Canvas address and your Canvas login. It cannot be undone and there is no copy.', 'Yes, forget everything', async () => {
      const r = await callS('forget', 'forget everything');
      if (r && r.ok) { forgetAsk.msg.textContent = 'Forgotten. Lighthouse is restarting; this window reopens in a few seconds.'; return; }
      forgetAsk.hide(); forgetMsg.textContent = (r && r.error) || 'Could not forget.';
    }, 'forget');
    const forgetMsg = el('p', '', [], 'hint');
    const forgetB = btn('Forget everything\u2026', () => { forgetMsg.textContent = ''; forgetAsk.show(); }, 'btn small');
    const daysBox = el('input', '', [], 'limitbox');
    daysBox.type = 'number'; daysBox.min = '1'; daysBox.max = '365'; daysBox.value = '7';
    daysBox.setAttribute('aria-label', 'Default extension in days');
    ['keydown', 'keyup', 'keypress'].forEach(k => daysBox.addEventListener(k, (ev) => ev.stopPropagation()));
    const daysMsg = el('p', '', [], 'hint');
    const daysB = btn('Save', async () => {
      const r = await callS('ext_days', {days: daysBox.value});
      daysMsg.textContent = r && r.days ? 'Saved: ' + r.days + ' days.' : ((r && r.error) || 'Could not save.');
      if (r && r.days) daysBox.value = r.days;
    }, 'btn small');
    callS('ext_days').then(r => { if (r && r.days) daysBox.value = r.days; });
    const minBox = el('input', '', [], 'limitbox');
    minBox.type = 'number'; minBox.min = '1'; minBox.max = '50'; minBox.value = '3';
    minBox.setAttribute('aria-label', 'Smallest override that counts, in students');
    ['keydown', 'keyup', 'keypress'].forEach(k => minBox.addEventListener(k, (ev) => ev.stopPropagation()));
    const minMsg = el('p', '', [], 'hint');
    const minB = btn('Save', async () => {
      const r = await callS('ext_min', {n: minBox.value});
      minMsg.textContent = r && r.n ? 'Saved: ' + r.n + ' students.' : ((r && r.error) || 'Could not save.');
      if (r && r.n) minBox.value = r.n;
    }, 'btn small');
    callS('ext_min').then(r => { if (r && r.n) minBox.value = r.n; });
    const settingsView = el('div', '', [
      el('p', 'Settings', [], 'eyebrow'),
      el('p', 'Default extension', [], 'alab'),
      el('p', 'How many days later an extension moves the close date. The due date is never changed.', [], 'hint'),
      el('div', '', [daysBox, el('span', 'days'), daysB], 'daysrow'), daysMsg,
      el('p', 'One-off overrides', [], 'alab'),
      el('p', 'An override that names fewer students than this is treated as a one-off for a single student: it does not make that student entitled, and it does not make an assignment count as extended. A student with one-offs on two or more assignments still counts.', [], 'hint'),
      el('div', '', [minBox, el('span', 'students or more'), minB], 'daysrow'), minMsg,
      el('p', 'Canvas site', [], 'alab'),
      el('p', 'Lighthouse works only on the Canvas site below. Use a test or beta copy of Canvas while you try things out.', [], 'hint'),
      urlBox, el('p', '', [switchB], 'row'), urlMsg, switchAsk.box,
      el('p', 'Forget everything', [], 'alab'),
      el('p', 'Wipe what Lighthouse has stored on this computer.', [], 'hint'),
      el('p', '', [forgetB], 'row'), forgetMsg, forgetAsk.box], 'find settings');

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
    const sdetail = el('div', '', [], 'detail sd');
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
    const adetail = el('div', '', [], 'detail');
    adetail.hidden = true;
    const xmeta = el('p', '', [xmetaText, xreadB], 'meta'), xeyebrow = el('p', 'Assignments', [], 'eyebrow');
    const assignView = el('div', '', [xeyebrow, xsearch, xmeta, xlist, xnone, adetail], 'find');
    assignView.hidden = true;
    let sext = '';                                              // '' all, 'yes' has an extension, 'no' has none
    const extBtns = {};
    const extBar = el('div', '', [['', 'All students'], ['yes', 'Has extensions'], ['no', 'No extensions']].map(([k, t]) => {
      const b = btn(t, () => { sext = k; Object.keys(extBtns).forEach(x => extBtns[x].classList.toggle('on', x === k)); ssel = 0; slist.scrollTop = 0; searchStudents(); }, '');
      b.classList.toggle('on', k === ''); extBtns[k] = b; return b;
    }), 'years extbar');
    const studentsView = el('div', '', [
      el('p', 'Students', [], 'eyebrow'), ssearch, extBar, el('p', '', [smetaText, sreadB], 'meta'), slist, snone, sdetail], 'find stud');

    const here = (location.pathname.match(/^\/courses\/(\d+)/) || [])[1];
    let all = [], cv = -1, updated = 0, refreshing = false, loading = false, shown = [], matched = 0, sel = 0;
    let xreading = false, xnote = '', xv = -1, xtotal = 0, xread = 0, xupdated = 0, xmatches = 0, xhits = [], xsel = 0, xquery = 0;
    let smatches = 0, sreading = false, snote = '', sv = -1, speople = 0, sread = 0, supdated = 0, shits = [], ssel = 0, squery = 0;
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
    let curYear = '';                                            // the year-group filter: '', '1', '2', '3' or 'm'
    const YEAR_NAMES = {'1': 'Year 1', '2': 'Year 2', '3': 'Year 3', m: 'Masters'};
    const showSMeta = () => {
      smetaText.textContent = sreading ? 'Reading students: ' + (snote || 'starting') + ' '
        : !speople ? (limited() ? 'No students read yet. ' : 'Set a limit in Courses first. ')
        : (smatches !== speople ? smatches + ' of ' : '') + speople + (curYear ? ' ' + YEAR_NAMES[curYear] : '') + ' students in ' + sread + ' courses \u00b7 read ' + ago(supdated) + ' ';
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
    // ---- one assignment: its submissions (grade, marker, rubric marks, comments), read through Canvas's own read-only queries
    let cur = null, aquery = 0, asig = '', subv = -1, subReading = false;
    const dlText = (text, name) => {
      const a = document.createElement('a');
      a.href = URL.createObjectURL(new Blob([text], {type: 'text/csv'}));
      a.download = name; a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 10000);
    };
    const headShown = (on) => { xeyebrow.hidden = xsearch.hidden = xmeta.hidden = !on; };
    const closeAssignment = () => { cur = null; asig = ''; adetail.hidden = true; xlist.hidden = false; xnone.hidden = false; headShown(true); xsearch.focus(); };
    const showAssignment = (h) => {
      if (!/^\d+$/.test(h.course_id) || !/^\d+$/.test(h.id)) return;
      cur = h; asig = ''; xlist.hidden = true; xnone.hidden = true; adetail.hidden = false; headShown(false);
      adetail._top = null; adetail._q = null; adetail.replaceChildren();
      paintAssignment(null);
    };
    const subLine = (x) => [x.grade === null || x.grade === undefined ? 'no grade' : String(x.grade),
      x.grader ? 'marked by ' + x.grader : '', x.marks ? x.marks + ' rubric marks' : '', x.comments ? x.comments + (x.comments === 1 ? ' comment' : ' comments') : '',
      x.late ? 'late' : '', x.missing ? 'missing' : '', x.excused ? 'excused' : ''].filter(Boolean).join(' \u00b7 ');
    let reportScroll = null;                                        // where the report was, so Back to report returns to the same spot
    const showSubmission = async (id, fromReport) => {
      if (fromReport) reportScroll = adetail.scrollTop;
      const d = await call('submission', {assignment_id: cur.id, id});
      if (!d) return;
      const lines = [fromReport ? btn('\u2039 Back to report', () => showReport(), 'lnk back') : btn('\u2039 Back to students', () => { paintAssignment(null); }, 'lnk back'),
        el('p', d.name, [], 'sname'),
        el('p', (d.number ? 'Student number ' + d.number + ' \u00b7 ' : '') + (d.grade === null ? 'no grade' : 'grade ' + d.grade) +
          (d.assessors.length ? ' \u00b7 marked by ' + d.assessors.join(', ') : ''), [], 'sb2'),
        el('p', 'Submitted ' + (d.submitted_at ? dateText(d.submitted_at) : 'never') + (d.graded_at ? ' \u00b7 graded ' + dateText(d.graded_at) : '') +
          (d.attempt ? ' \u00b7 attempt ' + d.attempt : ''), [], 'sb2')];
      const crit = d.criteria || [], seen = new Set();
      const scored = (m) => m.points !== null && m.points !== undefined;
      const miss = crit.filter(c => !d.marks.some(m => m.criterion === c.description && scored(m))).length;
      const sg = el('a', 'Go to submission in SpeedGrader');
      sg.href = '/courses/' + cur.course_id + '/gradebook/speed_grader?assignment_id=' + encodeURIComponent(cur.id) + '&student_id=' + encodeURIComponent(d.user_id);
      sg.target = '_blank'; sg.rel = 'noopener noreferrer'; sg.onclick = () => { if (full) setFull(false); };
      lines.splice(3, 0, el('p', '', [sg], 'sb2'));
      lines.push(el('p', 'Rubric (' + (crit.length ? crit.length - miss + ' of ' + crit.length + ' criteria scored' : d.marks.length + ' marks') + ')', [], 'alab'));
      if (miss) lines.push(el('p', miss + (miss === 1 ? ' criterion has' : ' criteria have') + ' no mark (highlighted).', [], 'callout'));
      if (!crit.length && !d.marks.length) lines.push(el('p', 'No rubric marks.', [], 'sb2'));
      const markRow = (m) => el('div', '', [el('div', m.criterion || 'Criterion', [], 'cline'),
        el('div', [m.points === null ? '' : m.points + (m.criterion_points === null ? '' : ' / ' + m.criterion_points), m.rating, m.assessor].filter(Boolean).join(' \u00b7 '), [], 'sb'),
        m.comment ? el('div', m.comment, [], 'sb') : el('span')]);
      crit.forEach(c => {
        const ms = d.marks.filter(m => m.criterion === c.description);
        ms.forEach(m => seen.add(m));
        if (ms.some(scored)) { ms.forEach(m => lines.push(markRow(m))); return; }
        lines.push(el('div', '', [el('div', c.description || 'Criterion', [], 'cline'),
          el('div', 'Not marked' + (c.points === null || c.points === undefined ? '' : ' (worth ' + c.points + ')') + (ms.length ? ' \u00b7 ' + ms.map(m => m.assessor).filter(Boolean).join(', ') : ''), [], 'sb')], 'miss'));
      });
      d.marks.filter(m => !seen.has(m)).forEach(m => lines.push(markRow(m)));
      lines.push(el('p', 'Comments (' + d.comments.length + ')', [], 'alab'));
      if (!d.comments.length) lines.push(el('p', 'No comments.', [], 'sb2'));
      d.comments.forEach(c => lines.push(el('div', '', [el('div', c.text, [], 'cline'),
        el('div', [c.author, c.at ? dateText(c.at) : '', c.draft ? 'draft' : ''].filter(Boolean).join(' \u00b7 '), [], 'sb')])));
      adetail.replaceChildren(...lines);
      asig = '';
    };
    // ---- moderation report: marks, fails, outstanding marking, incomplete rubrics, markers compared on horizontal boxplots
    let rlevel = 'ug';
    const NS = 'http://www.w3.org/2000/svg';
    const svgel = (tag, attrs, parent, text) => {
      const n = document.createElementNS(NS, tag);
      for (const k in attrs) n.setAttribute(k, attrs[k]);
      if (text !== undefined) n.textContent = text;
      if (parent) parent.appendChild(n);
      return n;
    };
    const f1 = (v) => (Math.round(v * 10) / 10).toFixed(1);
    const boxplot = (rep, info) => {
      const rows = [Object.assign({name: 'All marks'}, rep.stats)].concat(rep.markers.length > 1 ? rep.markers : []);
      const W = Math.max(520, (adetail.clientWidth || 700) - 56), L = 190, R = 16, RH = 38, T = 6, H = T + rows.length * RH + 28;
      const lo = Math.max(0, Math.floor(Math.min(...rows.map(r => r.min), rep.boundary) / 10) * 10 - 0);
      const hi = Math.min(100, Math.max(Math.ceil(Math.max(...rows.map(r => r.max)) / 10) * 10, lo + 10));
      const X = (v) => L + (v - lo) / (hi - lo) * (W - L - R);
      const svg = svgel('svg', {viewBox: '0 0 ' + W + ' ' + H, width: W, role: 'img', 'aria-label': 'Boxplot of marks by marker'});
      svg.style.maxWidth = 'none'; svg.style.height = 'auto'; svg.style.display = 'block'; svg.style.font = '12.5px Inter, "Segoe UI", sans-serif';
      for (let t = lo; t <= hi; t += 10) {
        svgel('line', {x1: X(t), x2: X(t), y1: T, y2: H - 24, stroke: '#e6e6e6'}, svg);
        svgel('text', {x: X(t), y: H - 8, 'text-anchor': 'middle', fill: '#8a8a8a', 'font-size': 11.5}, svg, String(t));
      }
      if (rep.boundary >= lo && rep.boundary <= hi) {
        svgel('line', {x1: X(rep.boundary), x2: X(rep.boundary), y1: T, y2: H - 24, stroke: '#1a1a1a', 'stroke-dasharray': '4 3'}, svg);
      }
      rows.forEach((r, i) => {
        const y = T + i * RH + RH / 2, g = svgel('g', {tabindex: 0, style: 'cursor:pointer;outline:none'}, svg);
        const label = (r.name.length > 24 ? r.name.slice(0, 23) + '\u2026' : r.name) + ' (' + r.n + ')';
        svgel('text', {x: L - 8, y: y + 4, 'text-anchor': 'end', fill: r.flag ? '#1a1a1a' : '#555', 'font-weight': r.flag ? 600 : 400}, g, label);
        if (r.flag) svgel('circle', {cx: 8, cy: y, r: 3, fill: '#1a1a1a'}, g);
        svgel('rect', {x: L, y: y - RH / 2, width: W - L - R, height: RH, fill: 'transparent'}, g);
        svgel('line', {x1: X(r.lo), x2: X(r.q1), y1: y, y2: y, stroke: '#1a1a1a'}, g);
        svgel('line', {x1: X(r.q3), x2: X(r.hi), y1: y, y2: y, stroke: '#1a1a1a'}, g);
        svgel('line', {x1: X(r.lo), x2: X(r.lo), y1: y - 5, y2: y + 5, stroke: '#1a1a1a'}, g);
        svgel('line', {x1: X(r.hi), x2: X(r.hi), y1: y - 5, y2: y + 5, stroke: '#1a1a1a'}, g);
        svgel('rect', {x: X(r.q1), y: y - 9, width: Math.max(1, X(r.q3) - X(r.q1)), height: 18, fill: i === 0 ? '#e6e6e6' : '#f4f4f4', stroke: '#1a1a1a'}, g);
        svgel('line', {x1: X(r.median), x2: X(r.median), y1: y - 9, y2: y + 9, stroke: '#1a1a1a', 'stroke-width': 2.5}, g);
        svgel('path', {d: 'M' + X(r.mean) + ' ' + (y - 5) + 'L' + (X(r.mean) + 5) + ' ' + y + 'L' + X(r.mean) + ' ' + (y + 5) + 'L' + (X(r.mean) - 5) + ' ' + y + 'Z', fill: '#fff', stroke: '#1a1a1a'}, g);
        (r.outliers || []).forEach(o => {
          const c = svgel('circle', {cx: X(o.pct), cy: y, r: 3.5, fill: '#fff', stroke: '#1a1a1a'}, g);
          c.addEventListener('mouseenter', (ev) => { ev.stopPropagation(); info.textContent = o.name + ': ' + f1(o.pct) + '% (outlier, ' + r.name + ')'; });
        });
        const say = () => { info.textContent = r.name + ': ' + r.n + ' marks \u00b7 median ' + f1(r.median) + ' \u00b7 mean ' + f1(r.mean) + ' \u00b7 middle half ' +
          f1(r.q1) + '\u2013' + f1(r.q3) + ' \u00b7 range ' + f1(r.min) + '\u2013' + f1(r.max) + ' \u00b7 sd ' + f1(r.sd) + ' \u00b7 ' + r.fails_text +
          (r.drift === null || r.drift === undefined ? '' : ' \u00b7 ' + (r.drift >= 0 ? '+' : '') + f1(r.drift) + ' points against the others') + (r.flag ? ' \u00b7 CHECK' : ''); };
        r.fails_text = (r.fails === undefined ? rep.fails : r.fails) + ' below ' + rep.boundary;
        g.addEventListener('mouseenter', say); g.addEventListener('focus', say); g.addEventListener('click', say);
      });
      return svg;
    };
    // a slim preview on hover or focus; a click still opens the full page
    const peekCache = new Map();
    let peekEl = null, peekTimer = 0, peekFor = null;
    const peekHide = () => { clearTimeout(peekTimer); peekFor = null; if (peekEl) { peekEl.remove(); peekEl = null; } };
    const peekShow = async (target, id) => {
      peekFor = target;
      const key = cur.id + ':' + id;
      let d = peekCache.get(key);
      if (!d) { d = await call('submission', {assignment_id: cur.id, id}); if (d) peekCache.set(key, d); }
      if (!d || peekFor !== target) return;
      const crit = d.criteria || [], scored = (m) => m.points !== null && m.points !== undefined;
      const rows = crit.length ? crit.map(c => {
        const m = d.marks.find(x => x.criterion === c.description && scored(x));
        return m ? el('div', '', [el('span', c.description || 'Criterion'), el('span', m.points + (m.criterion_points === null ? '' : ' / ' + m.criterion_points))], 'pr')
                 : el('div', '', [el('span', c.description || 'Criterion'), el('span', 'not marked')], 'pr miss2');
      }) : d.marks.map(m => el('div', '', [el('span', m.criterion || 'Criterion'), el('span', m.points === null ? '' : String(m.points))], 'pr'));
      const c0 = d.comments.find(c => c.text);
      const kids = [el('p', d.name, [], 'pn'), el('p', (d.grade === null ? 'no grade' : 'grade ' + d.grade) + (d.assessors.length ? ' \u00b7 ' + d.assessors.join(', ') : '') + ' \u00b7 ' + d.comments.length + (d.comments.length === 1 ? ' comment' : ' comments'), [], 'pm'), ...rows];
      if (c0) kids.push(el('p', c0.text.length > 240 ? c0.text.slice(0, 239) + '\u2026' : c0.text, [], 'pc'));
      if (!rows.length) kids.splice(2, 0, el('p', 'No rubric marks.', [], 'pm'));
      if (peekEl) peekEl.remove();
      peekEl = el('div', '', kids, 'peek'); root.appendChild(peekEl);
      const r = target.getBoundingClientRect(), h = peekEl.offsetHeight, w = peekEl.offsetWidth;
      const left = Math.max(12, Math.min(r.left, innerWidth - w - 12));
      peekEl.style.left = left + 'px';
      peekEl.style.top = (r.bottom + 8 + h > innerHeight - 8 ? Math.max(8, r.top - 8 - h) : r.bottom + 8) + 'px';
    };
    const peekable = (target, id) => {
      const on = () => { clearTimeout(peekTimer); peekTimer = setTimeout(() => peekShow(target, id), 220); };
      target.addEventListener('mouseenter', on); target.addEventListener('focus', on);
      target.addEventListener('mouseleave', peekHide); target.addEventListener('blur', peekHide); target.addEventListener('click', peekHide);
      return target;
    };
    adetail.addEventListener('scroll', peekHide);
    const showReport = async () => {
      peekHide(); peekCache.clear();
      if (!cur) return;
      if (!full) setFull(true);                                   // the boxplots need the width
      const rep = await call('moderation', {assignment_id: cur.id, level: rlevel});
      if (!rep || !rep.stats) { adetail.replaceChildren(btn('\u2039 Back to assignment', () => paintAssignment(null), 'lnk back'), el('p', 'No marks to report yet. Read submissions first.', [], 'sb2')); return; }
      const st = rep.stats, info = el('p', 'Hover or tab to a row for its figures.', [], 'info');
      const stat = (k, v) => el('div', '', [el('div', v, [], 'nm'), el('div', k, [], 'sb')]);
      const toggle = el('p', '', [], 'sb2');
      [['ug', 'Undergraduate (40)'], ['pg', 'Postgraduate (50)']].forEach(([k, name]) => {
        const b = btn(name, () => { rlevel = k; showReport(); }, k === rlevel ? 'btn' : 'lnk');
        toggle.append(b, el('span', '  '));
      });
      const list = (rows, fmt) => el('div', '', rows.map(x => {
        const row = el('div', '', [peekable(btn(x.name, () => showSubmission(x.id, true), 'lnk'), x.id), el('span', fmt(x))], 'cline');
        return row;
      }));
      const more = (shown, n) => n > shown ? el('p', (n - shown) + ' more not listed.', [], 'sb2') : el('span');
      const lines = [btn('\u2039 Back to assignment', () => paintAssignment(null), 'lnk back'),
        el('p', 'Moderation report', [], 'eyebrow'), el('p', rep.title, [], 'sname'),
        el('p', rep.course_name.split(' - ')[0] + ' \u00b7 out of ' + rep.points + (rep.no_points ? ' (no points set: nothing can be graded as a percentage)' : ''), [], 'sb2'), toggle,
        el('div', '', [stat('graded', String(rep.graded) + ' of ' + rep.submissions), stat('mean', f1(st.mean) + '%'), stat('median', f1(st.median) + '%'),
          stat('standard deviation', f1(st.sd)), stat('lowest \u2013 highest', f1(st.min) + ' \u2013 ' + f1(st.max)),
          stat('below ' + rep.boundary + '%', rep.fails + ' (' + f1(rep.fail_pct) + '%)')], 'stats'),
        el('p', 'Markers compared', [], 'alab'), boxplot(rep, info),
        el('p', 'Box: middle half of the marks \u00b7 bar: median \u00b7 diamond: mean \u00b7 whiskers: 1.5 \u00d7 the middle half \u00b7 circles: outliers \u00b7 dashed line: pass mark.', [], 'legend'), info];
      const flagged = rep.markers.filter(m => m.flag);
      lines.push(el('p', rep.markers.length < 2 ? 'Only one marker recorded, so there is nothing to compare.' :
        flagged.length ? 'Check: ' + flagged.map(m => m.name + ' (' + (m.drift >= 0 ? '+' : '') + f1(m.drift) + ' points)').join(', ') + '.'
        : 'No marker\u2019s mean is 5 or more points from the others\u2019.', [], flagged.length ? 'callout' : 'sb2'));
      lines.push(el('p', 'A marker is flagged when their mean is 5 or more points from everyone else\u2019s (at least 5 marks each). Markers come from rubric assessors; marks without a rubric are grouped as \u201cMarker not recorded\u201d.', [], 'legend'));
      const sm = rep.sample;
      if (sm) {
        const head = el('p', 'Moderation sample (' + sm.rows.length + ')', [], 'alab');
        const prog = el('p', '', [], 'sb2');
        const showProg = () => { prog.textContent = sm.rows.filter(r => r.checked).length + ' of ' + sm.rows.length + ' checked \u00b7 every fail plus ' + Math.round(sm.fraction * 100) +
          '% of each band (at least one): ' + sm.bands.map(b => b.label + ' ' + b.picked + (b.label.indexOf('Fail') === 0 ? '' : ' of ' + b.n)).join(', ') + '.'; };
        showProg();
        const save = (id, patch) => call('moderation_note', Object.assign({assignment_id: cur.id, id}, patch));
        const th = (t, c) => el('th', t, [], c || '');
        const tb = el('tbody');
        sm.rows.forEach(r => {
          const sg = el('a', r.name);
          sg.href = '/courses/' + cur.course_id + '/gradebook/speed_grader?assignment_id=' + encodeURIComponent(cur.id) + '&student_id=' + encodeURIComponent(r.user_id);
          sg.target = '_blank'; sg.rel = 'noopener noreferrer'; sg.title = 'Open in SpeedGrader'; sg.onclick = () => { if (full) setFull(false); };
          const cb = el('input'); cb.type = 'checkbox'; cb.checked = r.checked; cb.setAttribute('aria-label', 'Checked: ' + r.name);
          const note = el('input', '', [], 'note'); note.type = 'text'; note.value = r.notes; note.maxLength = 2000; note.placeholder = 'Notes'; note.setAttribute('aria-label', 'Notes: ' + r.name);
          ['keydown', 'keyup', 'keypress'].forEach(k => note.addEventListener(k, (ev) => ev.stopPropagation()));
          const tr = el('tr', '', [el('td', '', [sg]), el('td', r.number || ''), el('td', f1(r.pct) + '%', [], 'num'), el('td', r.band), el('td', r.marker),
            el('td', '', [peekable(btn('Rubric', () => showSubmission(r.id, true), 'lnk'), r.id)]), el('td', '', [cb], 'chk'), el('td', '', [note])], r.checked ? 'done' : '');
          cb.onchange = () => { r.checked = cb.checked; tr.className = r.checked ? 'done' : ''; showProg(); save(r.id, {checked: r.checked}); };
          let t = 0;
          note.addEventListener('input', () => { clearTimeout(t); t = setTimeout(() => save(r.id, {notes: note.value}), 400); });
          note.addEventListener('change', () => { clearTimeout(t); save(r.id, {notes: note.value}); });
          tb.append(tr);
        });
        const table = el('table', '', [el('thead', '', [el('tr', '', [th('Student'), th('Number'), th('Mark', 'num'), th('Band'), th('Marker'), th('Details'), th('Checked?', 'chk'), th('Notes')])]), tb], 'samp');
        lines.push(head, prog, sm.rows.length ? table : el('p', 'No marks to sample from.', [], 'sb2'),
          el('p', '', [btn('Draw a new sample', async () => { await call('moderation_redraw', {assignment_id: cur.id, level: rlevel}); showReport(); }, 'lnk')], 'sb2'));
      }
      lines.push(el('p', 'Outstanding marking (' + rep.outstanding.n + ')', [], 'alab'));
      lines.push(rep.outstanding.n ? list(rep.outstanding.list, x => (x.number ? ' \u00b7 ' + x.number : '') + ' \u00b7 submitted ' + dateText(x.submitted)) : el('p', 'Everything submitted has a mark.', [], 'sb2'));
      lines.push(more(rep.outstanding.list.length, rep.outstanding.n));
      lines.push(el('p', 'Rubric problems (' + rep.rubric.n + ')', [], 'alab'));
      lines.push(!rep.rubric.criteria ? el('p', 'This assignment has no rubric.', [], 'sb2')
        : rep.rubric.n ? list(rep.rubric.list, x => ' \u00b7 ' + x.problem + (x.marker ? ' \u00b7 ' + x.marker : '') + (x.grade ? ' \u00b7 grade ' + x.grade : ''))
        : el('p', 'Every mark has a complete rubric (' + rep.rubric.criteria + ' criteria).', [], 'sb2'));
      lines.push(more(rep.rubric.list.length, rep.rubric.n));
      adetail.replaceChildren(el('div', '', lines, 'rep'));
      if (reportScroll !== null) { adetail.scrollTop = reportScroll; reportScroll = null; }
    };
    const paintAssignment = async (r) => {
      if (!cur) return;
      const q = ++aquery;
      const p = r || await call('submissions', {assignment_id: cur.id, query: adetail._q ? adetail._q.value : ''});
      if (!p || q !== aquery || !cur) return;
      subReading = p.reading; subv = p.version;
      const e = p.entry;
      if (!adetail._top) {                                        // built once per assignment, so the search box keeps its focus
        const qin = el('input', '', [], 'search');
        qin.type = 'text'; qin.placeholder = 'Student name, number, grade or marker'; qin.autocomplete = 'off'; qin.spellcheck = false;
        ['keydown', 'keyup', 'keypress'].forEach(k => qin.addEventListener(k, (ev) => ev.stopPropagation()));
        let t = 0;
        qin.addEventListener('input', () => { clearTimeout(t); t = setTimeout(() => paintAssignment(null), 150); });
        adetail._q = qin; adetail._top = el('div'); adetail._body = el('div');
      }
      const open = el('a', 'Open in Canvas'); open.href = '/courses/' + cur.course_id + '/assignments/' + cur.id;
      open.target = '_blank'; open.rel = 'noopener noreferrer'; open.onclick = () => { if (full) setFull(false); };
      const readB = btn(e ? 'Read again' : 'Read submissions', () => { call('submissions_read', {course_id: cur.course_id, assignment_id: cur.id}).then(paintAssignment); }, 'lnk');
      readB.disabled = p.reading;
      const status = p.reading ? 'Reading submissions: ' + (p.note || 'starting')
        : !e ? 'Submissions not read yet. A large class takes a minute or two.'
        : e.skipped ? 'Skipped: ' + e.skipped + '. Lighthouse does not reveal names on anonymously marked assignments.'
        : e.n + ' submissions \u00b7 ' + e.graded + ' graded \u00b7 ' + e.with_rubric + ' with rubric marks \u00b7 ' + e.comments + ' comments \u00b7 ' +
          (e.graders || 'no') + ' marker name' + (e.graders === 1 ? '' : 's') + ' \u00b7 read ' + ago(e.read_at);
      const csv = (kind, name) => async () => { const tx = await call('submissions_csv', {assignment_id: cur.id, kind}); if (tx) dlText(tx, name); };
      const hasData = !!(e && !e.skipped && e.n);
      adetail._top.replaceChildren(btn('\u2039 Back to assignments', closeAssignment, 'lnk back'),
        el('p', cur.title || 'Assignment', [], 'sname'),
        el('p', cur.course_name.split(' - ')[0] + (cur.due ? ' \u00b7 due ' + whenText(cur.due) : ' \u00b7 multiple dates'), [], 'sb2'),
        el('p', '', [open, el('span', '  \u00b7  '), readB], 'sb2'), el('p', status, [], 'sb2'),
        ...(hasData ? [el('p', '', [btn('Moderation report', () => showReport(), 'btn'), el('span', '  ')], 'sb2'),
          el('p', '', [btn('Download CSV', csv('summary', 'submissions.csv'), 'lnk'), el('span', '  \u00b7  '),
          btn('Download rubric marks CSV', csv('marks', 'rubric-marks.csv'), 'lnk')], 'sb2')] : []));
      adetail._q.hidden = !hasData;
      adetail._body.replaceChildren(...(hasData ? [el('ul', '', p.hits.map(x => {
        const li = el('li', '', [el('div', x.name, [], 'nm'), el('div', [x.number, subLine(x)].filter(Boolean).join(' \u00b7 '), [], 'sb')], 'item');
        li.onclick = () => showSubmission(x.id);
        return li;
      }), 'list'), el('p', p.matches > p.hits.length ? (p.matches - p.hits.length) + ' more. Keep typing.' : p.matches ? '' : 'No student matches.', [], 'none')] : []));
      if (adetail.firstChild !== adetail._top) adetail.replaceChildren(adetail._top, adetail._q, adetail._body);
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
        li.onclick = () => showAssignment(h);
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
      else if (e.key === 'Enter' && xhits[xsel]) showAssignment(xhits[xsel]);
      else if (e.key === 'Escape') { if (xsearch.value) { xsearch.value = ''; searchAssignments(); } else xsearch.blur(); }
    });
    xsearch.addEventListener('keyup', (e) => e.stopPropagation());
    xsearch.addEventListener('keypress', (e) => e.stopPropagation());
    const hiliteS = () => [...slist.children].forEach((li, i) => li.classList.toggle('on', i === ssel));
    const showStudent = async (id, note) => {
      const d = await call('student', id);
      if (!d) return;
      const lines = [];
      const back = btn('\u2039 Back to results', () => { sdetail.hidden = true; slist.hidden = false; snone.hidden = false; ssearch.focus(); }, 'lnk back');
      lines.push(back, el('p', d.name, [], 'sname'), el('p', d.number ? 'Student number ' + d.number : 'No 9-digit number on file (' + (d.sis || 'no SIS ID') + ')', [], 'sb2'),
        d.years && d.years.length ? el('p', d.years.join(', '), [], 'sb2') : '');
      const canvasExt = d.extensions.some(x => x.is_extension === 'True');
      const hasExt = !d.excluded && (d.plan || canvasExt);
      const planMsg = el('p', note || '', [], 'hint');
      const rmAsk = sure('This changes Canvas (' + d.host + '). It takes this student off the extensions on ' + d.removable + ' upcoming assignment' + (d.removable === 1 ? '' : 's') + ', one at a time, through each assignment\u2019s edit form. Each is read back, recorded and can be undone. Assignments that have already closed are never touched, and an override with only this student on it is left for you to remove by hand. Lighthouse will then stop adding them anywhere until you mark them as having extensions again.', 'Yes, remove', async () => {
        rmAsk.hide(); planMsg.textContent = 'Removing\u2026 about ' + Math.max(1, d.removable) + ' assignment(s), one at a time. Keep this tab open.';
        const s = await call('ext_remove', {student: d.id, confirm: 'remove'});
        if (!s || !s.ok) { planMsg.textContent = (s && s.message) || 'Could not start.'; return; }
        for (let i = 0; i < 400; i++) {
          await new Promise(res => setTimeout(res, 1500));
          const j = await call('ext_log');
          if (j && !j.running && j.result) { showStudent(d.id, j.result.message); searchStudents(); return; }
          if (j && j.running && j.progress) planMsg.textContent = 'Working ' + j.progress + '\u2026 keep this tab open.';
        }
      }, 'remove');
      const planB = btn(hasExt ? 'Remove extensions' : 'Has extensions', async () => {
        if (!hasExt) { await call('plan', {id: d.id, on: true}); showStudent(d.id); return; }
        if (!canvasExt) { await call('plan', {id: d.id, on: false}); showStudent(d.id); return; }          // only marked here: nothing in Canvas to take off
        if (!d.can_write) { planMsg.textContent = 'Writing is off for ' + d.host + '.'; return; }
        rmAsk.show();
      }, 'btn small');
      lines.push(el('div', '', [
        el('p', 'Support plan', [], 'alab'),
        el('p', d.excluded ? 'Extensions removed. Lighthouse will not add them anywhere.' : d.plan ? 'Has extensions (marked by you). This student is treated as entitled.' : canvasExt ? 'Has extensions (already set up in Canvas).' : 'No extensions.', [], 'planstate'),
        el('p', d.excluded ? 'Mark them as having extensions again to let Lighthouse add them to upcoming assignments.' : hasExt ? 'The Extensions tab will offer to add them to every upcoming assignment that has extensions, in each course they are enrolled on. Exempt and closed assignments are skipped. Remove extensions takes them off the upcoming ones in Canvas (' + d.removable + ' now) after you confirm.' : 'Marking a student makes them entitled. The Extensions tab will then offer to add them to every upcoming assignment that has extensions, in each course they are enrolled on. Exempt and closed assignments are skipped, and nothing is written to Canvas until you confirm there.', [], 'hint'),
        planB, planMsg, rmAsk.box], 'plancard'));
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
          el('div', x.course_name + ' \u00b7 ' + bits.join(', ') + shared, [], 'sb')], 'xline'));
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
        const li = el('li', '', [el('div', h.name, [], 'nm'), el('div', [h.number, h.years, h.courses + (h.courses === 1 ? ' course' : ' courses'), h.plan ? 'support plan' : h.ext ? 'has extensions' : ''].filter(Boolean).join(' \u00b7 '), [], 'sb')], 'item');
        li.setAttribute('role', 'option');
        li.onclick = () => showStudent(h.id);
        li.onmousemove = (ev) => { if ((ev.movementX || ev.movementY) && ssel !== i) { ssel = i; hiliteS(); } };
        return li;
      }));
      slist.scrollTop = keep;
      }
      snone.textContent = shits.length ? (smatches > shits.length ? (smatches - shits.length) + ' more. Keep typing to narrow.' : '')
        : !speople ? '' : 'No student matches.';
      ssel = Math.min(ssel, Math.max(0, shits.length - 1));
      hiliteS(); showSMeta();
    };
    const applyStudents = (r) => {
      if (!r) return;
      speople = r.people; sread = r.read_courses; supdated = r.updated; sreading = r.reading; snote = r.note; sv = r.version;
      shits = r.hits; smatches = r.matches || shits.length; renderStudents();
    };
    const searchStudents = () => { const q = ++squery; call('students', {q: ssearch.value, ext: sext}).then(r => { if (q === squery) applyStudents(r); }); };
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
    // extensions view: a read-only preview of what extensions would add (nothing is written to Canvas)
    const eSum = el('div', '', [], 'sumline'), eBody = el('div', '', [], 'ext');
    const dtext = (iso) => iso ? new Date(iso).toLocaleDateString('en-GB', {day: 'numeric', month: 'short', year: 'numeric'}) : 'several dates';
    const how = el('div', '', [
      el('p', 'Who is entitled. Lighthouse has no list of support plans yet. A student counts as entitled when they are named on an extension that is already set up in Canvas (an \u201cAssign to\u201d override that closes later than the assignment). Overrides for fewer than 3 students are treated as one-offs and ignored, unless the same student has them on two or more assignments. Change the size in Settings.', [], 'hint'),
      el('p', 'Students who do not fit. A few entitled students may be named on only some of the assignments that carry extensions. They are listed first, highlighted in yellow. These are often students who are repeating a year or module, or whose plan changed part-way, so check them by hand.', [], 'hint'),
      el('p', 'Which assignments. Only upcoming ones. An upcoming assignment where nobody has an extension is treated as exempt: extensions are not offered on it, so nothing is added. Use Include if that is wrong. Assignments that have already closed are never changed.', [], 'hint'),
      el('p', 'What changes. For each entitled student who is missing, Lighthouse adds them to the assignment\u2019s extension in Canvas so that its close date moves later by the number of days shown. The due date is never changed.', [], 'hint'),
      el('p', 'Is it safe. Nothing is written until you click an add button and type a word to confirm. Each change is saved through the normal Canvas edit form, read back to check it, and recorded so you can undo it (see \u201cChanges made by Lighthouse\u201d). It only works on the Canvas site chosen in Settings, and only the test site is allowed to change at the moment.', [], 'hint'),
      el('p', 'Where the numbers come from. The last Sync, plus any changes Lighthouse has made since. Click the \u21bb icon at the top and update Extensions, Assignments and Students to refresh. The year buttons narrow everything to one year group.', [], 'hint')]);
    how.hidden = true;
    const howB = btn('How this works', () => { how.hidden = !how.hidden; howB.textContent = how.hidden ? 'How this works' : 'Hide the explanation'; }, 'lnk');
    const extView = el('div', '', [
      el('p', 'Extensions', [], 'eyebrow'),
      el('p', 'Some students are entitled to extra time on assignments. This page finds those students from the extensions already set up in Canvas, shows which upcoming assignments they are missing from, and can add them so the close date moves later. Nothing changes in Canvas until you confirm.', [], 'hint'),
      el('p', '', [howB], 'row'), how,
      eSum, eBody], 'find settings');
    const courseLink = (a) => {                                 // a plain link to the course, in a new tab
      const l = el('a', a.course); l.href = '/courses/' + encodeURIComponent(a.course_id); l.target = '_blank'; l.rel = 'noopener';
      return l;
    };
    const assignLink = (a) => {                                 // a plain link to the assignment, in a new tab
      const l = el('a', a.title); l.href = '/courses/' + encodeURIComponent(a.course_id) + '/assignments/' + encodeURIComponent(a.id); l.target = '_blank'; l.rel = 'noopener';
      return l;
    };
    const rowText = (a) => {                                    // the line under an assignment's name, in plain words
      const bits = [(a.state === 'past' ? 'closed ' : 'closes ') + dtext(a.due)];
      if (a.state.endsWith('(you)')) bits.push(a.state.startsWith('exempt') ? 'exempt (your choice)' : 'included (your choice)');
      if (a.add_n) bits.push(a.add_n + (a.add_n === 1 ? ' student' : ' students') + ' to add' + (a.new_override ? ' (a new extension would be set up)' : ''));
      else if (a.named) bits.push(a.named + (a.named === 1 ? ' student has' : ' students have') + ' an extension' + (a.state.startsWith('included') && a.named >= a.entitled_here ? ': nothing to add' : ''));
      else if (a.state.startsWith('exempt')) bits.push('no extensions on it');
      return ' \u00b7 ' + bits.join(' \u00b7 ');
    };
    async function loadExt() {
      const r = await call('ext_plan');
      if (!r) { eSum.textContent = 'Could not build the preview.'; return; }
      const xstat = (k, v) => el('div', '', [el('div', String(v), [], 'nm'), el('div', k, [], 'sb')]);
      if (r.entitled) {
        const tiles = [xstat('students entitled to an extension', r.entitled), xstat('of them enrolled in these courses', r.entitled_enrolled),
                       xstat('to add across the upcoming assignments', r.additions), xstat('days later: the close date only', r.days)];
        if (r.new_overrides) tiles.push(xstat('assignments needing a new extension set up', r.new_overrides));
        eSum.replaceChildren(el('div', '', tiles, 'stats'),
          ...(r.moved_due ? [el('p', r.moved_due + ' existing rows also move the due date: check them.', [], 'hint')] : []));
      } else eSum.replaceChildren(el('p', 'No extensions found yet. Click the \u21bb icon at the top and update Extensions, Assignments and Students first, so Lighthouse can read what is already set up in Canvas.', [], 'hint'));
      const parts = [];
      const section = (t) => el('h3', t);
      const todoRows = r.assignments.filter(a => a.add_n && a.state.startsWith('included'));
      if (r.can_write && todoRows.length) {
        const allMsg = el('p', '', [], 'hint');
        const nNew = todoRows.filter(a => a.new_override).length, nAdd = todoRows.reduce((n, a) => n + a.add_n, 0);
        const allAsk = sure('This changes Canvas (' + r.host + '). It goes through ' + todoRows.length + ' assignment(s) one at a time, adding ' + nAdd + ' student(s)' + (nNew ? ' and creating ' + nNew + ' new extensions override(s)' : '') + '. Each is saved through the assignment\u2019s edit form, read back and recorded so it can be undone. It stops at the first assignment that does not read back as intended. Nothing is changed for exempt or already closed assignments.', 'Yes, apply all', async () => {
          allAsk.hide(); allMsg.textContent = 'Applying\u2026 about ' + Math.max(1, Math.round(nAdd * 3.2 / 60)) + ' minute(s) in all, one assignment at a time. Keep this tab open.';
          const s = await call('ext_apply_all', {confirm: 'apply all'});
          if (!s || !s.ok) { allMsg.textContent = (s && s.message) || 'Could not start.'; return; }
          watchJob(allMsg);
        }, 'apply all');
        const allB = btn('Add all missing students\u2026', () => allAsk.show(), 'btn small');
        const stopJ = btn('Stop', () => call('stop'), 'lnk');
        parts.push(el('div', '', [allB, el('span', nAdd + ' student' + (nAdd === 1 ? '' : 's') + ' across ' + todoRows.length + ' assignment' + (todoRows.length === 1 ? '' : 's') + ', one at a time', [], 'sb'), stopJ], 'actrow'), allMsg, allAsk.box);
      }
      const states = [['included', 'Upcoming assignments with extensions'], ['exempt', 'Upcoming, no extensions offered (exempt)'], ['past', 'Already closed: never changed']];
      const stateHint = {included: 'Entitled students who are missing from one of these can be added. Each one shows how many.', exempt: 'Nobody has an extension on these, so Lighthouse assumes none are offered and adds nothing. Choose Include on any where that is wrong.', past: 'The close date has passed, so Lighthouse leaves these alone.'};
      states.forEach(([key, title]) => {
        const rows = r.assignments.filter(a => a.state.split(' ')[0] === key);
        if (!rows.length) return;
        parts.push(section(title + ' (' + rows.length + ')'), el('p', stateHint[key], [], 'hint'));
        rows.forEach(a => {
          const who = el('div', '', [], 'who'); who.hidden = true;
          who.textContent = a.add_n ? a.add.map(s => (s.name || 'Student ' + s.id) + (s.number ? ' ' + s.number : '')).join(', ') + (a.add_n > a.add.length ? ' and ' + (a.add_n - a.add.length) + ' more' : '') : '';
          const acts = el('div', '', [], 'acts');
          if (a.state !== 'past') {
            const exemptNow = a.state.startsWith('exempt');
            acts.append(btn(exemptNow ? 'Include it' : 'Mark as exempt', async () => { await call('ext_exempt', {assignment_id: a.id, exempt: !exemptNow}); loadExt(); }, 'lnk'));
            if (a.manual !== null && a.manual !== undefined) acts.append(btn('Let Lighthouse decide', async () => { await call('ext_exempt', {assignment_id: a.id, exempt: null}); loadExt(); }, 'lnk'));
          }
          if (a.add_n) acts.append(btn('Who would be added', () => { who.hidden = !who.hidden; }, 'lnk'));
          const applyMsg = el('p', '', [], 'hint');
          const ask = sure('This changes Canvas (' + r.host + '). It adds ' + a.add_n + ' student(s) to the extensions override of this assignment, through its edit form: the close date moves later by that override\u2019s days, the due date is not touched. What it saves is read back and recorded so it can be undone.', 'Yes, apply', async () => {
            ask.hide(); applyMsg.textContent = 'Applying\u2026 about ' + Math.max(1, Math.round(a.add_n * 3.2 / 60)) + ' minute(s): each student is typed into the form, then it saves and reads back. Keep this tab open.';
            const s = await call('ext_apply', {assignment_id: a.id, confirm: 'apply'});
            if (!s || !s.ok) { applyMsg.textContent = (s && s.message) || 'Could not start.'; return; }
            watchJob(applyMsg);
          }, 'apply');
          if (a.add_n && r.can_write && !a.new_override && a.state.startsWith('included')) acts.append(btn('Add ' + a.add_n + (a.add_n === 1 ? ' student' : ' students') + '\u2026', () => ask.show(), 'lnk'));
          else if (a.add_n && !r.can_write) acts.append(el('span', 'Writing is off for ' + r.host, [], 'sb'));
          const row = el('div', '', [el('div', '', [assignLink(a)], 'nm'),
            el('div', '', [courseLink(a), document.createTextNode(rowText(a))], 'sb'),
            acts, who, applyMsg, ask.box], 'xr');
          parts.push(row);
        });
      });
      if (r.students.length) {
        parts.push(section('Entitled students (' + r.entitled + ')'), el('p', 'Named on an extension in Canvas, so treated as entitled to extra time on every upcoming assignment that offers extensions.', [], 'hint'));
        const odd = r.students.filter(s => s.on && s.on.length).length;
        if (odd) parts.push(el('p', odd + ' of them ' + (odd === 1 ? 'is' : 'are') + ' missing from some of the assignments with extensions in their own courses. ' + (odd === 1 ? 'That student is' : 'Those students are') + ' listed first, with where they do appear. They are highlighted in yellow. They are often students who are repeating a year or module, so they only appear on some of this year\u2019s extensions. Other possible reasons: a plan that started or ended part-way, or an extension added by hand. Worth checking each one.', [], 'hint'));
        r.students.forEach(s => parts.push(el('div', '', [el('div', (s.name || 'Student ' + s.id) + (s.number ? '  ' + s.number : ''), [], 'nm'),
          el('div', s.days + ' days \u00b7 on ' + s.seen_on + ' extension' + (s.seen_on === 1 ? '' : 's') + (s.plan ? ' \u00b7 support plan (marked by you)' : '') + (s.on && s.on.length ? ' (' + s.on.length + ' of the ' + s.of + ' in their courses: ' + s.on.join('; ') + ')' : '') + (s.enrolled_in ? ' \u00b7 enrolled in ' + s.enrolled_in : ' \u00b7 not in these courses') + (s.to_add ? ' \u00b7 ' + s.to_add + ' to add' : ''), [], 'sb')], s.on && s.on.length ? 'xr odd' : 'xr')));
      }
      if (r.ignored_n) {
        parts.push(section('Ignored: look like one-off extensions (' + r.ignored_n + ')'));
        parts.push(el('p', 'These students have an extension on a single assignment, set up for fewer than ' + r.min_override + ' people. Lighthouse treats that as a one-off, so they are not counted as entitled and nothing is added for them. Change the size in Settings.', [], 'hint'));
        r.ignored.forEach(s => parts.push(el('div', '', [el('div', (s.name || 'Student ' + s.id) + (s.number ? '  ' + s.number : ''), [], 'nm')], 'xr')));
      }
      const lg = await call('ext_log');
      if (lg && lg.entries && lg.entries.length) {
        parts.push(section('Changes made by Lighthouse (' + lg.entries.length + ')'), el('p', 'Everything Lighthouse has changed in Canvas, newest first. Undo reverses only that change (taking added students off again, or putting a removed student back) and checks Canvas matches how it was before.', [], 'hint'));
        const undoable = lg.entries.filter(e => (e.added || e.removed) && ['applied', 'mismatch', 'saved'].includes(e.status));
        if (r.can_write && undoable.length) {
          const uaMsg = el('p', '', [], 'hint');
          const uaAsk = sure('This changes Canvas (' + r.host + '). It goes through ' + undoable.length + ' applied entr' + (undoable.length === 1 ? 'y' : 'ies') + ', newest first, taking out the students each one added (and removing the overrides it created). Each is read back against the state recorded before it. It stops at the first one that does not match.', 'Yes, undo all', async () => {
            uaAsk.hide(); uaMsg.textContent = 'Undoing\u2026 keep this tab open.';
            const s = await call('ext_undo_all', {confirm: 'undo all'});
            if (!s || !s.ok) { uaMsg.textContent = (s && s.message) || 'Could not start.'; return; }
            watchJob(uaMsg);
          }, 'undo all');
          parts.push(el('p', '', [btn('Undo all\u2026 (' + undoable.length + ')', () => uaAsk.show(), 'btn small'), btn('Stop', () => call('stop'), 'lnk')], 'row'), uaMsg, uaAsk.box);
        }
        lg.entries.forEach(e => {
          const um = el('p', '', [], 'hint');
          const uask = sure('This changes Canvas (' + r.host + '). ' + (e.removed ? 'It puts the student this removal took off back onto the override' : 'It takes the ' + e.added + ' student(s) this apply added out of the override again') + ' and reads back that it matches the state before.', 'Yes, undo', async () => {
            uask.hide(); um.textContent = 'Undoing\u2026 this takes about a minute.';
            const s = await call('ext_undo', {entry: e.id, confirm: 'undo'});
            if (!s || !s.ok) { um.textContent = (s && s.message) || 'Could not start.'; return; }
            watchJob(um);
          }, 'undo');
          const acts = el('div', '', [], 'acts');
          if (r.can_write && (e.added || e.removed) && ['applied', 'mismatch', 'saved'].includes(e.status)) acts.append(btn('Undo\u2026', () => uask.show(), 'lnk'));
          parts.push(el('div', '', [el('div', e.title || ('Assignment ' + e.assignment), [], 'nm'),
            el('div', new Date(e.when * 1000).toLocaleString('en-GB') + ' \u00b7 ' + (e.removed ? e.removed + ' removed' : e.added + ' added') + ' \u00b7 ' + e.status, [], 'sb'), acts, um, uask.box], 'xr'));
        });
      }
      eBody.replaceChildren(...parts);
    }
    async function watchJob(msgEl) {                              // poll until the apply or undo has finished, then show its result
      for (let i = 0; i < 400; i++) {
        await new Promise(res => setTimeout(res, 1500));
        const s = await call('ext_log');
        if (s && !s.running && s.result) { msgEl.textContent = s.result.message; loadExt(); return; }
        if (s && s.running && s.progress) msgEl.textContent = 'Working ' + s.progress + '\u2026 keep this tab open.';
      }
      msgEl.textContent = 'Still running; check the Sync log.';
    }
    const navExt = btn('Extensions', () => { setView('extensions'); loadExt(); }, '');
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
    const nav = el('div', '', [navFind, navStudents, navAssign, navExt, navAdmin], 'nav');
    // year groups: one filter for Courses, Students, Assignments, submissions and Extensions (the year comes from the course code)
    const yearBtns = {};
    const yearBar = el('div', '', [['', 'All'], ['1', 'Year 1'], ['2', 'Year 2'], ['3', 'Year 3'], ['m', 'Masters']].map(([k, t]) => {
      const b = btn(t, () => setYear(k), '');
      b.setAttribute('aria-pressed', 'false'); yearBtns[k] = b; return b;
    }), 'years');
    yearBar.setAttribute('role', 'group'); yearBar.setAttribute('aria-label', 'Year group');
    const paintYear = () => Object.keys(yearBtns).forEach(k => { yearBtns[k].classList.toggle('on', k === curYear); yearBtns[k].setAttribute('aria-pressed', k === curYear ? 'true' : 'false'); });
    const setYear = async (k) => {
      const r = await call('view', {year: k});
      curYear = r ? r.year : k; paintYear();
      call('courses').then(applyCourses); searchStudents(); searchAssignments(); showSMeta();
      if (view === 'extensions') loadExt();
      if (cur) paintAssignment();
    };
    setTimeout(() => call('view').then(r => { if (r) { curYear = r.year; paintYear(); showSMeta(); } }), 0);

    const box = el('div', '', [bar, nav, yearBar, prog, landing, find, studentsView, assignView, adminView, settingsView, extView, work], 'box');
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
      settingsView.hidden = !(open && v === 'settings');
      extView.hidden = !(open && v === 'extensions');
      navExt.classList.toggle('on', v === 'extensions');
      gearB.classList.toggle('on', v === 'settings');
      studentsView.hidden = !(open && v === 'students');
      assignView.hidden = !(open && v === 'assignments');
      work.hidden = !(open && v === 'work');
      nav.hidden = !(open && v !== 'landing');
      yearBar.hidden = !(open && ['find', 'students', 'assignments', 'extensions'].includes(v));
      if (!open) prog.hidden = true;
      navAdmin.hidden = !accounts.length;
      navFind.classList.toggle('on', v === 'find');
      navAdmin.classList.toggle('on', v === 'admin');
      navStudents.classList.toggle('on', v === 'students');
      navAssign.classList.toggle('on', v === 'assignments');
      syncTab.classList.toggle('on', v === 'work');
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
    if (view === 'extensions') setTimeout(loadExt, 0);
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
      if (cur && (r.subv !== subv || r.subr !== subReading)) paintAssignment(null);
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
