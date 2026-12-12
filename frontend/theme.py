"""Look and feel: slate + cobalt university theme (campus photo hero, pill buttons), light motion, reusable HTML pieces."""
import base64
import functools
import html as _html
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

BRAND = "Bogazici University"
TAGLINE = "Smart Registration & Fee Portal"
ASSETS = Path(__file__).parent / "assets"

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Urbanist:wght@400;500;600;700;800&family=Gilda+Display&display=swap');
:root{--navy:#1e293b;--navy2:#334155;--gold:#2563eb;--cobalt:#1d4ed8;--bg:#f1f5f9;--ink:#0f172a;--muted:#64748b;
--ok:#15803d;--okbg:#dcfce7;--warn:#b45309;--warnbg:#fef3c7;--bad:#b91c1c;--badbg:#fee2e2;--info:#1d4ed8;--infobg:#dbeafe;
--ease:cubic-bezier(.16,1,.3,1)}
html,body,[class*="css"],.stApp{font-family:'Urbanist',-apple-system,BlinkMacSystemFont,sans-serif!important;color:var(--ink)}
.stApp{background:linear-gradient(180deg,#f1f5f9 0%,#f8fafc 45vh,#fff 100%)}
#MainMenu,footer,.stDeployButton,[data-testid="stToolbar"]{visibility:hidden;height:0}
header[data-testid="stHeader"]{background:transparent}
.block-container{padding-top:1rem;padding-bottom:3rem;max-width:1180px}
h1,h2,h3{font-family:'Gilda Display',Georgia,serif!important;color:var(--navy);letter-spacing:.2px}

/* ---------- sidebar ---------- */
[data-testid="stSidebar"]{background:#fff;border-right:1px solid rgba(51,65,85,.14)}
[data-testid="stSidebar"] .stButton>button{width:100%;justify-content:flex-start;background:transparent;border:0;border-radius:999px;
 padding:.5rem .95rem;font-weight:600;color:#334155;transition:background .25s,padding-left .25s var(--ease)}
[data-testid="stSidebar"] .stButton>button *{color:#334155}
[data-testid="stSidebar"] .stButton>button>div{width:100%;justify-content:flex-start!important}
[data-testid="stSidebar"] .stButton>button p{text-align:left}
[data-testid="stHeaderActionElements"],.stMarkdown a.anchor-link{display:none!important}
[data-testid="stSidebar"] .stButton>button:hover{background:#f1f5f9;padding-left:1.25rem;transform:none;box-shadow:none}
[data-testid="stSidebar"] .stButton>button[data-testid="stBaseButton-primary"]{background:#2563eb;box-shadow:0 8px 20px rgba(37,99,235,.28)}
[data-testid="stSidebar"] .stButton>button[data-testid="stBaseButton-primary"] *{color:#fff}
.brand{display:flex;gap:.6rem;align-items:center;margin:.2rem 0 1rem}
.brand b{font-family:'Gilda Display',serif;font-size:1.3rem;color:#1e293b;font-weight:400;line-height:1.1}
.brand span.logo{flex:0 0 38px;width:38px;height:38px;border-radius:50%;background:#2563eb;display:grid;place-items:center;color:#fff;font-family:'Gilda Display',serif;font-size:1.2rem}
.userchip{background:#f1f5f9;border:1px solid #e2e8f0;border-radius:16px;padding:.7rem .9rem;margin-bottom:.8rem;font-size:.9rem;color:#1e293b}
.userchip small{color:#475569}

/* ---------- top bar + footer ---------- */
.topbar{display:flex;align-items:center;justify-content:space-between;gap:1rem;padding:.65rem 1.3rem;margin:0 0 1.3rem;background:rgba(255,255,255,.94);
 backdrop-filter:blur(12px);border:1px solid rgba(51,65,85,.14);border-radius:999px;animation:rise .5s var(--ease) both}
.topbar .bn{font-family:'Gilda Display',Georgia,serif;font-size:1.4rem;color:#1e293b;white-space:nowrap}
.topbar nav{display:flex;gap:1.8rem}
.topbar nav a,.foot a{position:relative;color:#1e293b;font-weight:600;font-size:.92rem;text-decoration:none}
.topbar nav a::after{content:'';position:absolute;left:0;bottom:-4px;width:100%;height:1.5px;background:currentColor;transform:scaleX(0);transform-origin:right;transition:transform .35s cubic-bezier(.65,0,.35,1)}
.topbar nav a:hover::after{transform:scaleX(1);transform-origin:left}
.topbar .signin{background:#2563eb;color:#fff!important;padding:.45rem 1.2rem;border-radius:999px;font-weight:600;font-size:.9rem;text-decoration:none;transition:background .2s}
.topbar .signin:hover{background:#1d4ed8}
.rolepill{display:inline-flex;gap:.5rem;align-items:center;background:#f1f5f9;border:1px solid #cbd5e1;border-radius:999px;padding:.4rem .95rem;font-size:.84rem;font-weight:600;color:#1e293b;white-space:nowrap}
.rolepill i{opacity:.5;font-style:normal}.rolepill b{color:#1d4ed8}
.foot{display:flex;flex-wrap:wrap;justify-content:space-between;gap:.6rem;margin-top:3rem;padding-top:1.4rem;border-top:1px solid rgba(51,65,85,.18);color:#475569;font-size:.85rem}
.foot .fb{font-family:'Gilda Display',serif;font-size:1.2rem;color:#1e293b}

/* ---------- inputs ---------- */
.stTextInput input,.stNumberInput input,.stTextArea textarea{background:rgba(241,245,249,.75)!important;border-radius:12px!important}
[data-baseweb="input"],[data-baseweb="base-input"],[data-baseweb="select"]>div{border-radius:12px!important}
[data-testid="stForm"]{background:#fff;border:1px solid #e2e8f0;border-radius:22px;padding:1.4rem 1.5rem;box-shadow:0 18px 50px rgba(15,23,42,.08)}
.eyebrow{font-size:.74rem;font-weight:700;letter-spacing:.14em;text-transform:uppercase;color:#2563eb;margin:0}
.signin-h{font-family:'Gilda Display',Georgia,serif;font-size:2.1rem;line-height:1.1;color:#1e293b;margin:.25rem 0 .4rem}
.signin-p{color:#475569;font-size:.95rem;margin:0 0 1rem}

/* ---------- buttons ---------- */
.stButton>button,.stDownloadButton>button,.stFormSubmitButton>button{border-radius:999px;font-weight:600;border:1px solid #cbd5e1;color:#1e293b;transition:transform .2s var(--ease),box-shadow .2s,background .2s}
.stButton>button:hover,.stDownloadButton>button:hover,.stFormSubmitButton>button:hover{transform:translateY(-2px);box-shadow:0 10px 24px rgba(15,23,42,.14);border-color:#2563eb;color:#1d4ed8}
.stButton>button:active{transform:scale(.97)}
button[data-testid^="stBaseButton-primary"]{background:#2563eb!important;color:#fff!important;border-color:#2563eb!important}
button[data-testid^="stBaseButton-primary"] *{color:#fff!important}
button[data-testid^="stBaseButton-primary"]:hover{background:#1d4ed8!important;border-color:#1d4ed8!important}
:focus-visible{outline:3px solid #60a5fa!important;outline-offset:2px}

.material-symbols-rounded{font-family:'Material Symbols Rounded';font-weight:normal;font-style:normal;font-size:26px;line-height:1;letter-spacing:normal;text-transform:none;display:inline-block;white-space:nowrap;-webkit-font-smoothing:antialiased;font-feature-settings:'liga'}
/* ---------- page header ---------- */
.ph{display:flex;align-items:center;gap:.9rem;margin:.2rem 0 1.1rem;animation:rise .6s var(--ease) both}
.ph .ic{width:48px;height:48px;border-radius:50%;background:#2563eb;color:#fff;display:grid;place-items:center;box-shadow:0 10px 24px rgba(15,23,42,.25)}
.ph h1{margin:0;font-size:2rem;line-height:1.1}.ph p{margin:.1rem 0 0;color:var(--muted)}

/* ---------- cards ---------- */
.card{background:#fff;border:1px solid #e2e8f0;border-radius:22px;padding:1.1rem 1.2rem;box-shadow:0 2px 10px rgba(15,23,42,.05);animation:rise .55s var(--ease) both;transition:transform .3s var(--ease),box-shadow .3s}
.card:hover{transform:translateY(-3px);box-shadow:0 18px 44px rgba(15,23,42,.10)}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(165px,1fr));gap:.9rem;margin:.4rem 0 1.2rem}
.stat .lab{font-size:.82rem;color:var(--muted);font-weight:600}
.stat .val{font-family:'Gilda Display',serif;font-size:2.4rem;color:var(--navy);line-height:1.1}
.stat .sub{font-size:.8rem;color:var(--muted)}
.stat.t-ok{border-left:5px solid var(--ok)}.stat.t-warn{border-left:5px solid var(--gold)}.stat.t-bad{border-left:5px solid var(--bad)}.stat.t-info{border-left:5px solid var(--navy2)}
@property --n{syntax:'<integer>';initial-value:0;inherits:false}
.count{--n:var(--t);counter-reset:num var(--n);animation:countup 1.1s var(--ease) both}
.count::after{content:counter(num)}
@keyframes countup{from{--n:0}to{--n:var(--t)}}

/* ---------- messages ---------- */
.msg{display:flex;gap:.75rem;align-items:flex-start;border-radius:14px;padding:.85rem 1rem;margin:.5rem 0;font-weight:600;animation:slidein .45s var(--ease) both;border:1px solid transparent}
.msg .mi{flex:0 0 28px;height:28px;border-radius:50%;display:grid;place-items:center;font-weight:800;color:#fff;font-size:.95rem}
.msg small{display:block;font-weight:500;opacity:.9}
.msg.success{background:var(--okbg);color:#14532d;border-color:#86efac}.msg.success .mi{background:var(--ok);animation:pop .5s var(--ease) both}
.msg.error{background:var(--badbg);color:#7f1d1d;border-color:#fca5a5;animation:slidein .45s var(--ease) both,shake .5s .1s}.msg.error .mi{background:var(--bad)}
.msg.warn{background:var(--warnbg);color:#78350f;border-color:#fcd34d}.msg.warn .mi{background:var(--warn)}
.msg.info{background:var(--infobg);color:#1e3a8a;border-color:#93c5fd}.msg.info .mi{background:var(--info)}

/* ---------- pills + bars ---------- */
.pill{display:inline-block;padding:.2rem .7rem;border-radius:999px;font-size:.78rem;font-weight:700}
.pill.ok{background:var(--okbg);color:#166534}.pill.warn{background:var(--warnbg);color:#92400e}.pill.bad{background:var(--badbg);color:#991b1b}
.pill.info{background:var(--infobg);color:#1e40af}.pill.gray{background:#e2e8f0;color:#334155}
.live{display:inline-flex;align-items:center;gap:.4rem;font-size:.78rem;font-weight:700;color:var(--ok)}
.live i{width:9px;height:9px;border-radius:50%;background:var(--ok);animation:pulse 1.6s infinite}
.meter{height:10px;border-radius:99px;background:#e2e8f0;overflow:hidden;margin:.45rem 0 .2rem}
.meter b{display:block;height:100%;border-radius:99px;background:linear-gradient(90deg,#1d4ed8,#60a5fa);width:var(--w);animation:grow 1s var(--ease) both}
.meter.full b{background:linear-gradient(90deg,#dc2626,#f97316)}
.card.course{margin-bottom:.35rem}
.course h4{margin:.1rem 0 .1rem;font-size:1.05rem;color:var(--navy)}.course .meta{color:var(--muted);font-size:.85rem}

/* ---------- stepper ---------- */
.steps{display:flex;gap:.4rem;flex-wrap:wrap;margin:.3rem 0 1rem}
.step{flex:1;min-width:130px;background:#fff;border:1px solid #e2e8f0;border-radius:14px;padding:.7rem .8rem;position:relative;animation:rise .6s var(--ease) both}
.step .n{width:26px;height:26px;border-radius:50%;display:grid;place-items:center;background:#e2e8f0;font-weight:800;font-size:.8rem;margin-bottom:.3rem}
.step.done{border-color:#86efac;background:#f0fdf4}.step.done .n{background:var(--ok);color:#fff}
.step.now{border-color:var(--gold);box-shadow:0 0 0 3px rgba(37,99,235,.25);animation:rise .6s var(--ease) both,glow 2s infinite}.step.now .n{background:var(--gold);color:#1e293b}
.step small{color:var(--muted)}

/* ---------- login hero (campus photo slideshow) ---------- */
.hero{position:relative;overflow:hidden;border-radius:26px;color:#fff;min-height:620px;display:flex;align-items:flex-end;background:linear-gradient(135deg,#0f172a,#1e293b 55%,#1e3a8a)}
.hero .slide{position:absolute;inset:-3%;background-size:cover;background-position:center;opacity:0;animation:slideshow 18s infinite,kenburns 18s ease-in-out infinite}
.hero .s2{animation-delay:6s}.hero .s3{animation-delay:12s}
.hero::before{content:'';position:absolute;inset:0;z-index:2;background:linear-gradient(180deg,rgba(15,23,42,.45) 0%,rgba(15,23,42,.1) 40%,rgba(15,23,42,.55) 100%),linear-gradient(95deg,rgba(15,23,42,.72) 0%,rgba(30,58,138,.35) 46%,rgba(15,23,42,0) 80%)}
.hero .hin{position:relative;z-index:3;padding:2.4rem 2.2rem;width:100%}
.hero .eb{font-size:.75rem;font-weight:700;letter-spacing:.16em;text-transform:uppercase;color:#93c5fd;margin:0 0 .6rem}
.hero h1{color:#fff;font-size:clamp(2rem,3.4vw,3.1rem);line-height:1.08;margin:0 0 .8rem;text-shadow:0 4px 24px rgba(15,23,42,.5)}
.hero p.sub{color:rgba(255,255,255,.93);max-width:34rem;font-size:1.02rem;line-height:1.6;text-shadow:0 2px 12px rgba(15,23,42,.55)}
.scene{display:inline-block;margin-top:1rem;min-width:260px;border-radius:18px;padding:.8rem 1.1rem;background:rgba(15,23,42,.62);backdrop-filter:blur(10px);border:1px solid rgba(255,255,255,.25)}
.scene small{display:block;color:#93c5fd;font-size:.7rem;letter-spacing:.12em;text-transform:uppercase;font-weight:700}
.chips{display:flex;gap:.6rem;flex-wrap:wrap;margin-top:1.1rem}
.chip{background:rgba(15,23,42,.55);border:1px solid rgba(255,255,255,.28);padding:.45rem .95rem;border-radius:999px;font-weight:600;backdrop-filter:blur(8px);animation:rise .7s var(--ease) both}
.chip b{color:#93c5fd;font-size:1.1rem}
.rot{height:1.6rem;overflow:hidden;color:#fff;font-weight:700;font-size:1.05rem}
.rot span{display:block;height:1.6rem}
.rot div{animation:rotY 12s var(--ease) infinite}
@keyframes slideshow{0%{opacity:0}6%{opacity:1}33%{opacity:1}39%{opacity:0}100%{opacity:0}}
@keyframes kenburns{0%{transform:scale(1.03)}100%{transform:scale(1.13)}}

/* ---------- challan ---------- */
.challan{position:relative;background:#fff;border:2px dashed #cbd5e1;border-radius:20px;padding:1.4rem 1.5rem;animation:rise .6s var(--ease) both}
.challan .no{font-family:'Gilda Display',serif;font-size:1.6rem;color:var(--navy)}
.challan table{width:100%;border-collapse:collapse;margin-top:.5rem}.challan td{padding:.35rem 0;border-bottom:1px solid #eef1f6}.challan td:first-child{color:var(--muted);width:40%}
.stamp{position:absolute;right:1.2rem;top:1rem;border:4px solid var(--ok);color:var(--ok);padding:.2rem .9rem;border-radius:10px;font-weight:800;font-size:1.6rem;letter-spacing:3px;transform:rotate(-12deg);animation:stamp .6s .2s cubic-bezier(.2,1.6,.4,1) both}
.stamp.bad{border-color:var(--bad);color:var(--bad)}
.code{font-family:ui-monospace,Menlo,monospace;background:#1e293b;color:#93c5fd;padding:.25rem .6rem;border-radius:8px;letter-spacing:2px;font-weight:700}

/* ---------- verify result ---------- */
.vres{text-align:center;border-radius:22px;padding:1.6rem 1rem;margin-top:1rem;animation:rise .5s var(--ease) both}
.vres .big{width:74px;height:74px;border-radius:50%;margin:0 auto .6rem;display:grid;place-items:center;font-size:2.2rem;color:#fff;animation:pop .6s var(--ease) both}
.vres.paid{background:var(--okbg)}.vres.paid .big{background:var(--ok)}
.vres.unpaid{background:var(--warnbg)}.vres.unpaid .big{background:var(--warn)}
.vres.invalid,.vres.rejected,.vres.tampered{background:var(--badbg);animation:rise .5s var(--ease) both,shake .5s .2s}.vres.invalid .big,.vres.rejected .big,.vres.tampered .big{background:var(--bad)}

/* ---------- load test dots ---------- */
.dots{display:grid;grid-template-columns:repeat(10,1fr);gap:8px;max-width:520px}
.dot{aspect-ratio:1;border-radius:50%;display:grid;place-items:center;font-size:.62rem;font-weight:800;color:#fff;animation:pop .5s var(--ease) both}
.dot.ok{background:var(--ok)}.dot.wait{background:#94a3b8}.dot.err{background:var(--bad)}
.bigres{font-family:'Gilda Display',serif;font-size:4rem;color:var(--navy);line-height:1}

/* ---------- keyframes ---------- */
@keyframes rise{from{opacity:0;transform:translateY(14px)}to{opacity:1;transform:none}}
@keyframes slidein{from{opacity:0;transform:translateX(-18px)}to{opacity:1;transform:none}}
@keyframes pop{0%{transform:scale(0)}70%{transform:scale(1.18)}100%{transform:scale(1)}}
@keyframes shake{10%,90%{transform:translateX(-2px)}20%,80%{transform:translateX(4px)}30%,50%,70%{transform:translateX(-7px)}40%,60%{transform:translateX(7px)}}
@keyframes grow{from{width:0}to{width:var(--w)}}
@keyframes bob{0%,100%{transform:translateY(0)}50%{transform:translateY(-3px)}}
@keyframes float{0%,100%{transform:translateY(0)}50%{transform:translateY(-16px)}}
@keyframes pulse{0%{box-shadow:0 0 0 0 rgba(21,128,61,.6)}70%{box-shadow:0 0 0 9px rgba(21,128,61,0)}100%{box-shadow:0 0 0 0 rgba(21,128,61,0)}}
@keyframes glow{0%,100%{box-shadow:0 0 0 3px rgba(37,99,235,.25)}50%{box-shadow:0 0 0 7px rgba(37,99,235,.1)}}
@keyframes bg{0%{background-position:0% 50%}50%{background-position:100% 50%}100%{background-position:0% 50%}}
@keyframes stamp{from{opacity:0;transform:rotate(-12deg) scale(3)}to{opacity:1;transform:rotate(-12deg) scale(1)}}
@keyframes rotY{0%,30%{transform:translateY(0)}33%,63%{transform:translateY(-1.6rem)}66%,96%{transform:translateY(-3.2rem)}100%{transform:translateY(0)}}

@media (max-width:760px){.hero{min-height:440px}.hero .hin{padding:1.5rem 1.1rem}.topbar nav{display:none}.topbar{padding:.55rem .9rem}.topbar .bn{font-size:1.1rem}.signin-h{font-size:1.7rem}.ph h1{font-size:1.5rem}.stat .val{font-size:1.9rem}.block-container{padding:1rem .8rem 3rem}}
@media print{[data-testid="stSidebar"],header,.topbar,.foot,.stButton,.stDownloadButton{display:none!important}.card{box-shadow:none}}
@media (prefers-reduced-motion:reduce){*,*::before,*::after{animation:none!important;transition:none!important}}
</style>
"""


def inject():
    st.markdown(CSS, unsafe_allow_html=True)


def esc(x):
    return _html.escape(str(x if x is not None else ""))


def h(markup):
    """Render HTML. Lines are joined so Markdown never turns indented HTML into a code block."""
    st.markdown(" ".join(line.strip() for line in markup.splitlines()), unsafe_allow_html=True)


def page_header(title, sub="", icon="school"):
    h(f'<div class="ph"><div class="ic"><span class="material-symbols-rounded">{icon}</span></div>'
      f'<div><h1>{esc(title)}</h1><p>{esc(sub)}</p></div></div>')


def msg(kind, text, title=None):
    sym = {"success": "&#10003;", "error": "!", "warn": "!", "info": "i"}[kind]
    head = f"<b>{esc(title)}</b><br>" if title else ""
    h(f'<div class="msg {kind}" role="alert"><div class="mi">{sym}</div><div>{head}{esc(text)}</div></div>')


def pill(text, tone="gray"):
    return f'<span class="pill {tone}">{esc(text)}</span>'


STATUS_TONE = {"paid": "ok", "generated": "warn", "rejected": "bad", "registered": "ok", "waitlisted": "warn",
               "dropped": "gray", "Revised": "warn", "Scheduled": "info"}


def stat_cards(cards):
    """cards: list of (label, value, sub, tone). Integer values count up from 0."""
    out = []
    for i, (label, value, sub, tone) in enumerate(cards):
        v = (f'<span class="count" style="--t:{int(value)}"></span>' if isinstance(value, int) else esc(value))
        out.append(f'<div class="card stat t-{tone}" style="animation-delay:{i*70}ms"><div class="lab">{esc(label)}</div>'
                   f'<div class="val">{v}</div><div class="sub">{esc(sub)}</div></div>')
    h('<div class="grid">' + "".join(out) + "</div>")


def seat_meter(left, total):
    used = total - left
    pct = 0 if not total else round(used * 100 / total)
    cls = "full" if left == 0 else ""
    return (f'<div class="meter {cls}" style="--w:{pct}%" role="progressbar" aria-valuenow="{pct}" aria-valuemin="0" aria-valuemax="100"><b></b></div>'
            f'<small>{left} of {total} seats left</small>')


def stepper(steps):
    """steps: list of (title, hint, state) with state done / now / todo"""
    parts = []
    for i, (t, hint, state) in enumerate(steps, 1):
        mark = "&#10003;" if state == "done" else i
        parts.append(f'<div class="step {state}" style="animation-delay:{i*90}ms"><div class="n">{mark}</div><b>{esc(t)}</b><br><small>{esc(hint)}</small></div>')
    h('<div class="steps">' + "".join(parts) + "</div>")


def embed(markup, height):
    """Small HTML+JS widget in an iframe. Uses st.iframe on new Streamlit, the old component call on older ones."""
    if hasattr(st, "iframe"):
        st.iframe(markup.strip(), height=height)
    else:
        components.html(markup, height=height)


def countdown(seconds, label="Time left", total=None, big=False, height=96):
    """Client-side ring/clock. The server still owns the real deadline."""
    total = total or max(seconds, 1)
    size = 64 if big else 54
    embed(f"""
    <div style="font-family:Urbanist,Arial,sans-serif;display:flex;align-items:center;gap:14px">
      <svg width="{size+30}" height="{size+30}" viewBox="0 0 100 100"><circle cx="50" cy="50" r="44" fill="none" stroke="#e2e8f0" stroke-width="9"/>
      <circle id="r" cx="50" cy="50" r="44" fill="none" stroke="#2563eb" stroke-width="9" stroke-linecap="round" stroke-dasharray="276.5" transform="rotate(-90 50 50)"/></svg>
      <div><div style="color:#64748b;font-size:13px;font-weight:600">{esc(label)}</div>
      <div id="t" style="font-size:{34 if big else 26}px;font-weight:800;color:#1e293b;font-variant-numeric:tabular-nums">--:--</div></div></div>
    <script>
    let left={int(seconds)};const total={int(total)};const t=document.getElementById('t'),r=document.getElementById('r');
    function f(n){{const h=Math.floor(n/3600),m=Math.floor(n%3600/60),s=n%60;return (h?h+':':'')+String(m).padStart(2,'0')+':'+String(s).padStart(2,'0')}}
    function tick(){{t.textContent=f(Math.max(left,0));r.style.strokeDashoffset=276.5*(1-Math.max(left,0)/total);if(left<=60)t.style.color='#b91c1c';if(left>0){{left--;setTimeout(tick,1000)}}else{{t.textContent='00:00'}}}}
    tick();
    </script>""", height)


@functools.lru_cache(maxsize=None)
def _b64(name):
    return base64.b64encode((ASSETS / name).read_bytes()).decode()


def hero_style():
    rules = "".join(f".hero .s{i}{{background-image:url(data:image/jpeg;base64,{_b64(f'hero{i}.jpg')})}}" for i in (1, 2, 3))
    return f"<style>{rules}</style>"


def topbar(user=None):
    if user:
        label = user["roll_number"] or user["email"]
        role = {"admin": "Admin", "teacher": "Faculty", "student": "Student"}.get(user["role"], user["role"].title())
        nav = ""
        right = f'<span class="rolepill"><span style="font-variant-numeric:tabular-nums">{esc(label)}</span><i>&middot;</i><b>{role}</b></span>'
    else:
        nav = '<nav><a href="?page=login" target="_self">Portal Home</a><a href="?page=verify" target="_self">Verify Challan</a></nav>'
        right = '<a class="signin" href="?page=login" target="_self">Sign In</a>'
    h(f'<div class="topbar"><span class="bn">{esc(BRAND)}</span>{nav}{right}</div>')


def footer():
    h(f'<div class="foot"><div><span class="fb">{esc(BRAND)}</span> &middot; {esc(TAGLINE)}</div><div>Fall / Winter 2026</div></div>')
