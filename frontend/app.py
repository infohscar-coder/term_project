"""Streamlit UI. Talks to the FastAPI backend when BACKEND_URL is set and reachable (short timeouts),
otherwise transparently runs the same engine in-process, so Streamlit Cloud works without a separate server."""
import base64
import importlib.metadata
import importlib.util
import json
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # make `core/` importable from frontend/

import altair as alt
import matplotlib

matplotlib.use("Agg")
import pandas as pd
import requests
import streamlit as st

from core import autoreply, automl, benchmark, rag, recommender, summarizer, ticket, vision
from core.config import get_secret
from core.llm import llm_configured

BACKEND_URL = (get_secret("BACKEND_URL") or "").strip().rstrip("/")
CONNECT_TIMEOUT, READ_TIMEOUT = 3, 60

LOGO_PATH = Path(__file__).resolve().parents[1] / "assets" / "logo.png"
APP_URL = (get_secret("APP_URL") or "https://yakob-term-project.streamlit.app/").strip()


def _page_icon():
    try:
        from PIL import Image

        return Image.open(LOGO_PATH)
    except Exception:  # noqa: BLE001 - fall back to a built-in icon
        return ":material/hub:"


@st.cache_resource(show_spinner=False)
def logo_data_uri() -> str:
    try:
        return "data:image/png;base64," + base64.b64encode(LOGO_PATH.read_bytes()).decode()
    except OSError:
        return ""


st.set_page_config(page_title="AI & Data Analysis Integrated Web Service", page_icon=_page_icon(), layout="wide")


def _lock_light_theme():
    """Ask dark-mode extensions (Dark Reader etc.) to leave the page alone and declare a light colour scheme."""
    html = """<script>
        const d = window.parent.document;
        for (const [n, c] of [["darkreader-lock", ""], ["color-scheme", "light"], ["supported-color-schemes", "light"]]) {
          if (!d.head.querySelector('meta[name="' + n + '"]')) {
            const m = d.createElement("meta"); m.name = n; m.content = c; d.head.appendChild(m);
          }
        }
        d.documentElement.style.colorScheme = "light";
        </script>"""
    try:
        if hasattr(st, "iframe"):          # newer Streamlit: st.components.v1.html was removed/deprecated
            st.iframe(html, height=1)
        else:
            import streamlit.components.v1 as components
            components.html(html, height=0)
    except Exception:  # noqa: BLE001 - purely cosmetic, must never break the app
        pass


_lock_light_theme()

# ------------------------------------------------------------------ design system
ICONS = {  # original line icons (24x24, stroke = currentColor)
    "chat": '<path d="M4 5.5h16v10.5H10.5L6 19.5V16H4z"/><path d="M8 9.5h8M8 12.5h5"/>',
    "chart": '<path d="M3.5 20.5h17"/><rect x="5" y="11" width="3.2" height="9.5" rx=".8"/><rect x="10.4" y="5" width="3.2" height="15.5" rx=".8"/><rect x="15.8" y="8.5" width="3.2" height="12" rx=".8"/>',
    "image": '<rect x="3" y="4.5" width="18" height="15" rx="2.5"/><circle cx="9" cy="10" r="1.7"/><path d="M4 17.5l5-4.5 3.5 3 3-2.5 4.5 4"/>',
    "scan": '<path d="M4 8.5V6a2 2 0 0 1 2-2h2.5M15.5 4H18a2 2 0 0 1 2 2v2.5M20 15.5V18a2 2 0 0 1-2 2h-2.5M8.5 20H6a2 2 0 0 1-2-2v-2.5"/><rect x="8" y="8" width="8" height="8" rx="1.5"/>',
    "doc": '<path d="M6.5 3.5h7.2l4.3 4.3v12.7h-11.5z"/><path d="M13.5 3.5v4.5h4.5"/><circle cx="11.2" cy="14" r="2.6"/><path d="M13.2 16l2.6 2.6"/>',
    "rocket": '<path d="M14.5 4.5c3 0 5 2 5 5-2.8 3.2-5 4.6-8.2 4.9l-2.2-2.2c.3-3.2 1.7-5.4 4.9-7.7z"/><circle cx="14.6" cy="9.4" r="1.4"/><path d="M8.8 15.2L5 19M7.5 11.2l-3 .8M12.8 16.5l-.8 3"/>',
    "bulb": '<path d="M9 18h6M10 21h4M12 3a6 6 0 0 0-3.5 10.9c.6.5 1 1.2 1 2v.1h5v-.1c0-.8.4-1.5 1-2A6 6 0 0 0 12 3z"/>',
    "arrow": '<path d="M7 17L17 7M9 7h8v8"/>',
}
BADGES = [("#2F5BEA", "#5B8DEF"), ("#0EA5A4", "#34D399"), ("#7C3AED", "#A78BFA"), ("#E11D74", "#FB7185"),
          ("#F59E0B", "#FBBF24"), ("#0F766E", "#2DD4BF"), ("#1D4ED8", "#60A5FA"), ("#9333EA", "#C084FC")]

CSS = """
<style>
:root{--brand:#2F5BEA;--ink:#1B2430;--muted:#6B7685;--line:#E3E8F1;--surface:#fff;}
.block-container{padding-top:4.6rem;padding-bottom:3rem;max-width:1200px;}
footer{visibility:hidden;}
[data-testid="stHeaderActionElements"]{display:none;}
h1,h2,h3{letter-spacing:-.01em;color:var(--ink);}
[data-testid="stSidebar"]{border-right:1px solid var(--line);}
[data-testid="stSidebar"] .block-container{padding-top:1.5rem;}
div.brand{display:flex;align-items:center;gap:12px;margin-bottom:.2rem;}
div.brand img{height:54px;width:auto;transition:transform .15s;}
.st-key-brand{position:relative;}
.st-key-brand:hover img{transform:scale(1.06);}
.st-key-brand_btn{position:absolute!important;inset:0;margin:0!important;z-index:5;}
.st-key-brand_btn .stButton,.st-key-brand_btn button{width:100%;height:100%;opacity:0;cursor:pointer;}
.brand .logo{width:42px;height:42px;border-radius:10px;background:linear-gradient(135deg,#1E3A8A,#2F5BEA 60%,#5B8DEF);
  display:flex;align-items:center;justify-content:center;color:#fff;font-weight:800;font-size:.95rem;}
.brand b{font-size:1.05rem;color:var(--ink);} .brand b span{color:var(--brand);}
.brand-sub{color:var(--muted);font-size:.78rem;margin:0 0 1rem 56px;}
.hero{background:linear-gradient(135deg,#1E3A8A 0%,#2F5BEA 60%,#5B8DEF 100%);color:#fff;
  padding:26px 32px;border-radius:16px;margin-bottom:1.4rem;box-shadow:0 6px 18px rgba(47,91,234,.18);}
.hero h1{color:#fff;font-size:1.9rem;margin:0 0 .3rem 0;padding:0;}
.hero p{margin:0;opacity:.92;font-size:1rem;}
.sec{margin:2rem 0 .9rem 0;}
.sec h3{margin:0;font-size:1.35rem;} .sec p{margin:.15rem 0 0 0;color:var(--muted);font-size:.9rem;}
.ico{width:42px;height:42px;border-radius:12px;display:flex;align-items:center;justify-content:center;color:#fff;margin-bottom:.5rem;}
.card{background:var(--surface);border:1px solid var(--line);border-radius:14px;padding:18px 20px;min-height:235px;margin-bottom:10px;
  box-shadow:0 1px 2px rgba(16,24,40,.04);transition:box-shadow .15s,transform .15s;}
.card:hover{box-shadow:0 8px 20px rgba(16,24,40,.08);transform:translateY(-2px);}
.card h4{margin:.2rem 0 .35rem 0;font-size:1.02rem;color:var(--ink);}
.card p{margin:0;color:var(--muted);font-size:.88rem;line-height:1.45;}
.pill{display:inline-block;padding:2px 10px;border-radius:999px;font-size:.74rem;font-weight:600;margin-top:.6rem;}
.pill.ok{background:#E7F8EF;color:#0F7B43;} .pill.warn{background:#FFF4DB;color:#8A5A00;}
.techgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:12px;}
a.tech{display:flex;align-items:center;gap:12px;background:var(--surface);border:1px solid var(--line);border-radius:14px;
  padding:14px 16px;text-decoration:none!important;color:var(--ink)!important;box-shadow:0 1px 2px rgba(16,24,40,.04);
  transition:box-shadow .15s,transform .15s,border-color .15s;}
a.tech:hover{border-color:var(--brand);box-shadow:0 8px 20px rgba(47,91,234,.14);transform:translateY(-2px);}
a.tech .badge{flex:0 0 40px;height:40px;border-radius:11px;color:#fff;font-weight:800;font-size:.85rem;
  display:flex;align-items:center;justify-content:center;}
a.tech .txt{flex:1;min-width:0;} a.tech b{display:block;font-size:.97rem;}
a.tech small{color:var(--muted);font-size:.78rem;}
a.tech .go{color:var(--muted);display:flex;} a.tech:hover .go{color:var(--brand);}
a.tech.off{opacity:.55;}
[data-testid="stMetric"]{background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:14px 16px;
  box-shadow:0 1px 2px rgba(16,24,40,.04);}
[data-testid="stMetricLabel"]{color:var(--muted);}
[data-testid="stMetricValue"]{font-size:1.45rem;}
[data-testid="stMetricValue"] > div{white-space:normal;overflow:visible;text-overflow:clip;line-height:1.2;}
.stTabs [data-baseweb="tab"]{font-weight:600;}
.stButton>button,.stDownloadButton>button,[data-testid="stFormSubmitButton"]>button{border-radius:10px;font-weight:600;}
[data-testid="stDataFrame"]{border:1px solid var(--line);border-radius:10px;overflow:hidden;}
[data-testid="stForm"]{border:1px solid var(--line);border-radius:14px;background:var(--surface);padding:1.2rem 1.4rem;}
[data-testid="stFileUploader"] section{border-radius:12px;background:var(--surface);}
.crumb{color:var(--muted);font-size:.82rem;margin-bottom:.3rem;}
.app-footer{color:var(--muted);font-size:.8rem;text-align:center;margin-top:2.5rem;padding-top:1rem;border-top:1px solid var(--line);}

@keyframes fadeUp{from{opacity:0;transform:translateY(14px)}to{opacity:1;transform:none}}
@keyframes floaty{0%,100%{transform:translateY(0)}50%{transform:translateY(-5px)}}
@keyframes shimmer{0%{background-position:0% 50%}100%{background-position:100% 50%}}
@keyframes popIn{0%{opacity:0;transform:scale(.92)}60%{transform:scale(1.03)}100%{opacity:1;transform:none}}
.block-container{animation:fadeUp .45s ease-out both;}
.hero{background-size:200% 200%;animation:shimmer 9s ease-in-out infinite alternate,fadeUp .5s ease-out both;}
div.brand img{animation:floaty 4s ease-in-out infinite;}
.card,a.tech,[data-testid="stMetric"]{animation:popIn .5s ease-out both;}
[data-testid="stColumn"]:nth-child(2) .card,[data-testid="stColumn"]:nth-child(2) [data-testid="stMetric"]{animation-delay:.08s;}
[data-testid="stColumn"]:nth-child(3) .card,[data-testid="stColumn"]:nth-child(3) [data-testid="stMetric"]{animation-delay:.16s;}
[data-testid="stColumn"]:nth-child(4) [data-testid="stMetric"]{animation-delay:.24s;}
a.tech:nth-child(3n+2){animation-delay:.07s;} a.tech:nth-child(3n){animation-delay:.14s;}
.ico{transition:transform .25s;} .card:hover .ico{transform:rotate(-8deg) scale(1.08);}
.stButton>button,.stDownloadButton>button,[data-testid="stFormSubmitButton"]>button{transition:transform .12s,box-shadow .2s;}
.stButton>button:hover,.stDownloadButton>button:hover,[data-testid="stFormSubmitButton"]>button:hover{transform:translateY(-2px);box-shadow:0 6px 14px rgba(47,91,234,.2);}
.stButton>button:active{transform:scale(.97);}
[data-testid="stProgress"] [role="progressbar"]>div{transition:width .9s cubic-bezier(.2,.8,.2,1);}
[data-testid="stChatMessage"]{animation:fadeUp .35s ease-out both;}
.stTabs [data-baseweb="tab"]{transition:color .2s;}
.explain{display:flex;gap:10px;align-items:flex-start;background:rgba(47,91,234,.07);border-left:3px solid var(--brand);
  border-radius:8px;padding:10px 14px;margin:.3rem 0 1rem 0;font-size:.88rem;line-height:1.5;color:var(--ink);animation:fadeUp .35s ease-out both;}
.explain svg{flex:0 0 18px;color:var(--brand);margin-top:2px;}
[data-testid="stVegaLiteChart"]{animation:fadeUp .6s ease-out both;}
.flow{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin:.5rem 0 1.1rem 0;}
.flow .fnode{background:var(--surface);border:1.5px solid var(--line);border-radius:12px;padding:8px 14px;font-size:.85rem;font-weight:600;color:var(--ink);}
.flow .fnode small{display:block;font-weight:400;color:var(--muted);font-size:.72rem;}
.flow .fnode.on{border-color:var(--brand);box-shadow:0 0 0 3px rgba(47,91,234,.13);}
.flow .fnode.skip{opacity:.5;border-style:dashed;}
.flow .farr{color:var(--muted);font-weight:700;}
@media (prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important;}}
</style>
"""
DARK_CSS = """
<style>
:root{--ink:#E7ECF5;--muted:#9AA6B8;--line:#2B3548;--surface:#172033;}
.stApp,[data-testid="stAppViewContainer"],[data-testid="stHeader"]{background:#0E1420!important;color:#E7ECF5;}
[data-testid="stSidebar"],[data-testid="stSidebar"]>div{background:#111A2B!important;}
.stApp p,.stApp label,.stApp span,.stApp li,.stApp h1,.stApp h2,.stApp h3,.stApp h4,.stApp small,
[data-testid="stMarkdownContainer"],[data-testid="stCaptionContainer"],[data-testid="stMetricValue"],[data-testid="stMetricLabel"]{color:#E7ECF5;}
.hero h1,.hero p,.ico,a.tech .badge{color:#fff!important;}
.pill.ok{background:#12372A;color:#6EE7B7;} .pill.warn{background:#3A2E10;color:#FCD34D;}
input,textarea,[data-baseweb="select"]>div,[data-baseweb="input"],[data-baseweb="textarea"]{background:#1B263B!important;color:#E7ECF5!important;}
[data-testid="stExpander"],[data-testid="stChatMessage"]{background:#172033;border-color:#2B3548;}
.stTabs [data-baseweb="tab-list"]{border-bottom-color:#2B3548;}
.stButton>button,.stDownloadButton>button,[data-testid="stFormSubmitButton"]>button{background:#1B263B;color:#E7ECF5;border-color:#34425C;}
.stButton>button[kind="primary"],[data-testid="stFormSubmitButton"]>button[kind="primary"]{background:#2F5BEA;border-color:#2F5BEA;color:#fff;}
[data-testid="stDataFrame"]{filter:invert(.92) hue-rotate(180deg);}
[data-testid="stAlert"],[data-testid="stAlertContainer"]{background:#1B2B4A!important;color:#DCE6FA!important;}
[data-testid="stAlert"] *{color:#DCE6FA!important;}
[data-testid="stImage"] img.chart{filter:invert(.92) hue-rotate(180deg);}
.explain{background:rgba(91,141,239,.13);}
.explain,.explain b{color:#DCE6FA;}
/* radios and checkboxes: dark discs instead of white ones */
[data-baseweb="radio"]>div:first-child{background:#1B263B!important;border-color:#4A5A78!important;}
[data-baseweb="radio"] input:checked+div,[data-baseweb="radio"]>div:first-child:has(+input:checked){border-color:#2F5BEA!important;}
[data-baseweb="checkbox"]>span:first-child{border-color:#4A5A78!important;}
/* select / multiselect / number input shells */
[data-baseweb="select"]>div,[data-baseweb="select"] [data-baseweb="input"],[data-baseweb="base-input"],[data-testid="stNumberInputContainer"],[data-testid="stNumberInputContainer"]>div{background:#1B263B!important;border-color:#34425C!important;}
[data-baseweb="select"] input,[data-baseweb="base-input"] input,[data-testid="stNumberInputContainer"] input{background:transparent!important;color:#E7ECF5!important;}
[data-baseweb="select"] svg,[data-testid="stNumberInputContainer"] svg{fill:#9AA6B8!important;color:#9AA6B8!important;}
[data-testid="stNumberInputContainer"] button{background:#22304A!important;color:#E7ECF5!important;border-color:#34425C!important;}
/* dropdown menus render in a portal outside .stApp */
[data-baseweb="popover"],[data-baseweb="popover"]>div,[data-baseweb="menu"],ul[role="listbox"]{background:#172033!important;color:#E7ECF5!important;border-color:#2B3548!important;}
[data-baseweb="popover"] li,[data-baseweb="popover"] [role="option"]{background:#172033!important;color:#E7ECF5!important;}
[data-baseweb="popover"] li:hover,[data-baseweb="popover"] [role="option"]:hover,[data-baseweb="popover"] [aria-selected="true"]{background:#22304A!important;}
[data-baseweb="popover"] *{color:#E7ECF5;}
/* current Streamlit DOM: radio discs and select shells */
[data-testid="stRadioOption"]:not(:has(input:checked))>div>div:first-child{background:#1B263B!important;border:1.5px solid #4A5A78!important;}
[data-testid="stSelectbox"]>div>div,[data-testid="stMultiSelect"]>div>div,[data-testid="stSelectbox"] div:has(>input),[data-testid="stMultiSelect"] div:has(>[data-testid="stMultiSelectTagsContainer"]){background:#1B263B!important;border-color:#34425C!important;}
[data-testid="stSelectbox"] input,[data-testid="stMultiSelect"] input{background:transparent!important;}
[data-testid="stSelectbox"] button,[data-testid="stMultiSelect"] button,[data-testid="stSelectbox"] svg,[data-testid="stMultiSelect"] svg{color:#9AA6B8!important;fill:#9AA6B8!important;}
[data-testid$="VirtualDropdown"],[data-testid$="Dropdown"],[role="listbox"]{background:#172033!important;color:#E7ECF5!important;border:1px solid #2B3548;border-radius:10px;}
[role="listbox"] [role="option"],[data-testid$="VirtualDropdown"] li{background:transparent!important;color:#E7ECF5!important;}
[role="listbox"] [role="option"]:hover,[role="listbox"] [role="option"][aria-selected="true"]{background:#22304A!important;}
[role="listbox"] *{color:#E7ECF5;}
/* chat input bar pinned to the bottom */
[data-testid="stBottom"],[data-testid="stBottom"]>div,[data-testid="stBottomBlockContainer"],[data-testid="stChatInput"],[data-testid="stChatInput"]>div,[data-testid="stChatInput"] [data-baseweb]{background:#0E1420!important;}
[data-testid="stChatInput"]{border:1px solid #34425C!important;border-radius:14px;}
[data-testid="stChatInput"] textarea{background:transparent!important;color:#E7ECF5!important;}
[data-testid="stChatInput"] textarea::placeholder,input::placeholder,textarea::placeholder{color:#7F8CA3!important;opacity:1;}
[data-testid="stChatInput"] button{background:#22304A!important;color:#E7ECF5!important;}
[data-testid="stChatInput"] button svg{fill:#E7ECF5!important;}
/* uploader, camera, delta pills, hover toolbars */
[data-testid="stFileUploaderDropzone"]{background:#172033!important;border-color:#34425C!important;}
[data-testid="stFileUploaderDropzone"] button,[data-testid="stCameraInput"] button{background:#1B263B!important;color:#E7ECF5!important;border-color:#34425C!important;}
[data-testid="stFileUploaderDropzone"] *{color:#C9D3E3;}
[data-testid="stMetricDelta"]{background:#12372A!important;}
[data-testid="stMetricDelta"] *{color:#6EE7B7!important;}
[data-testid="stElementToolbarButtonContainer"]{background:#1B263B!important;}
[data-testid="stElementToolbarButtonContainer"] *{color:#C9D3E3!important;fill:#C9D3E3!important;}
[data-testid="stTooltipIcon"] svg,[data-testid="stTooltipHoverTarget"] svg{color:#9AA6B8!important;fill:#9AA6B8!important;}
[data-testid="stCameraInput"]>div{background:#172033;}
</style>
"""
st.markdown(CSS, unsafe_allow_html=True)
if st.session_state.get("dark"):
    st.markdown(DARK_CSS, unsafe_allow_html=True)

DIAGONAL_CSS = """
<style>
:root{--brand:#6D5BEF;}
[data-testid="stAppViewContainer"]{background-image:repeating-linear-gradient(135deg,rgba(109,91,239,.06) 0 2px,transparent 2px 24px)!important;}
.hero{background:linear-gradient(120deg,#312E81 0%,#6D5BEF 55%,#FB7185 120%)!important;clip-path:polygon(0 0,100% 0,100% 80%,0 100%);
  border-radius:0!important;padding:28px 36px 62px!important;margin-bottom:.2rem!important;}
[data-testid="stSidebar"]{clip-path:polygon(0 0,100% 0,calc(100% - 18px) 100%,0 100%);}
.card,a.tech{clip-path:polygon(0 0,calc(100% - 26px) 0,100% 26px,100% 100%,0 100%);border-radius:4px!important;border-left:4px solid #6D5BEF!important;}
[data-testid="stMetric"]{clip-path:polygon(14px 0,100% 0,calc(100% - 14px) 100%,0 100%);border-radius:0!important;padding:14px 30px!important;}
.stButton>button,.stDownloadButton>button,[data-testid="stFormSubmitButton"]>button{clip-path:polygon(9px 0,100% 0,calc(100% - 9px) 100%,0 100%);border-radius:0!important;padding-left:22px;padding-right:22px;}
.stButton>button[kind="primary"],[data-testid="stFormSubmitButton"]>button[kind="primary"]{background:linear-gradient(120deg,#6D5BEF,#FB7185)!important;border:none!important;}
.stTabs [data-baseweb="tab"]{clip-path:polygon(8px 0,100% 0,calc(100% - 8px) 100%,0 100%);}
.stTabs [aria-selected="true"]{background:rgba(109,91,239,.12);}
.stTabs [data-baseweb="tab-highlight"]{background:linear-gradient(90deg,#6D5BEF,#FB7185)!important;height:3px;}
.sec h3::after{content:"";display:block;width:84px;height:6px;margin-top:6px;transform:skewX(-35deg);background:linear-gradient(90deg,#6D5BEF,#FB7185);}
[data-testid="stForm"],[data-testid="stExpander"],[data-testid="stAlert"]{border-radius:4px!important;}
.explain{border-radius:0 12px 0 12px;border-left-color:#FB7185;}
</style>
"""
AURORA_LIGHT = """
<style>
@keyframes aurora{0%{background-position:0% 0%,100% 0%,50% 100%,0 0}100%{background-position:100% 30%,0% 40%,40% 70%,0 0}}
[data-testid="stAppViewContainer"]{background:radial-gradient(60% 50% at 15% 10%,rgba(91,141,239,.30),transparent 70%),
  radial-gradient(50% 45% at 85% 20%,rgba(167,139,250,.28),transparent 70%),radial-gradient(55% 50% at 60% 95%,rgba(45,212,191,.26),transparent 70%),#F6F8FC!important;
  background-size:150% 150%,150% 150%,150% 150%,auto!important;animation:aurora 18s ease-in-out infinite alternate;}
.card,a.tech,[data-testid="stMetric"],[data-testid="stForm"],[data-testid="stExpander"]{background:rgba(255,255,255,.58)!important;
  backdrop-filter:blur(14px);-webkit-backdrop-filter:blur(14px);border:1px solid rgba(255,255,255,.75)!important;box-shadow:0 8px 28px rgba(80,90,200,.10)!important;}
[data-testid="stSidebar"],[data-testid="stSidebar"]>div{background:rgba(255,255,255,.55)!important;backdrop-filter:blur(16px);}
</style>
"""
AURORA_COMMON = """
<style>
:root{--brand:#7C5CF0;}
.hero{background:linear-gradient(120deg,#0EA5A4 0%,#6366F1 55%,#A855F7 100%)!important;background-size:200% 200%;
  box-shadow:0 14px 34px rgba(99,102,241,.32)!important;}
.stButton>button[kind="primary"],[data-testid="stFormSubmitButton"]>button[kind="primary"]{background:linear-gradient(120deg,#2DD4BF,#7C5CF0)!important;border:none!important;
  box-shadow:0 6px 18px rgba(124,92,240,.35);}
.stTabs [data-baseweb="tab-highlight"]{background:linear-gradient(90deg,#2DD4BF,#7C5CF0)!important;}
.sec h3{background:linear-gradient(90deg,#0EA5A4,#7C5CF0);-webkit-background-clip:text;background-clip:text;color:transparent!important;display:inline-block;}
.explain{border-left-color:#2DD4BF;}
</style>
"""
AURORA_DARK = """
<style>
[data-testid="stAppViewContainer"]{background:radial-gradient(60% 50% at 15% 10%,rgba(45,212,191,.16),transparent 70%),
  radial-gradient(50% 45% at 85% 20%,rgba(139,92,246,.22),transparent 70%),radial-gradient(55% 50% at 60% 95%,rgba(59,130,246,.18),transparent 70%),#0A0F1C!important;
  background-size:150% 150%,150% 150%,150% 150%,auto!important;animation:aurora 18s ease-in-out infinite alternate;}
.card,a.tech,[data-testid="stMetric"],[data-testid="stForm"],[data-testid="stExpander"]{background:rgba(23,32,51,.58)!important;
  border:1px solid rgba(255,255,255,.09)!important;box-shadow:0 8px 28px rgba(0,0,0,.35)!important;}
[data-testid="stSidebar"],[data-testid="stSidebar"]>div{background:rgba(14,20,34,.62)!important;}
</style>
"""
STYLES = ["Classic", "Diagonal", "Aurora"]
st.session_state.setdefault("explain", True)
_style, _dark = st.session_state.get("style", "Classic"), bool(st.session_state.get("dark"))
if _style == "Diagonal":
    st.markdown(DIAGONAL_CSS, unsafe_allow_html=True)
elif _style == "Aurora":
    st.markdown(AURORA_LIGHT, unsafe_allow_html=True)
    if _dark:
        st.markdown(AURORA_DARK, unsafe_allow_html=True)
    st.markdown(AURORA_COMMON, unsafe_allow_html=True)


def svg(name: str, size: int = 22) -> str:
    return (f'<svg viewBox="0 0 24 24" width="{size}" height="{size}" fill="none" stroke="currentColor" stroke-width="1.8" '
            f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{ICONS[name]}</svg>')


def hero(title: str, subtitle: str):
    st.markdown(f'<div class="hero"><h1>{title}</h1><p>{subtitle}</p></div>', unsafe_allow_html=True)


def section(title: str, subtitle: str = ""):
    sub = f"<p>{subtitle}</p>" if subtitle else ""
    st.markdown(f'<div class="sec"><h3>{title}</h3>{sub}</div>', unsafe_allow_html=True)


def explain(text: str):
    """Plain-language note; hidden when 'Show explanations' is switched off."""
    if st.session_state.get("explain", True):
        st.markdown(f'<div class="explain">{svg("bulb", 18)}<div>{text}</div></div>', unsafe_allow_html=True)


_PALETTES = {"Classic": ("#7FA2F5", "#2F5BEA", ["#2F5BEA", "#10B981", "#F59E0B", "#8B5CF6"]),
             "Diagonal": ("#FB7185", "#6D5BEF", ["#6D5BEF", "#FB7185", "#F59E0B", "#14B8A6"]),
             "Aurora": ("#2DD4BF", "#7C5CF0", ["#2DD4BF", "#7C5CF0", "#60A5FA", "#F472B6"])}


def _theme(chart: alt.Chart) -> alt.Chart:
    dark = bool(st.session_state.get("dark"))
    txt, grid = ("#E7ECF5", "#2B3548") if dark else ("#1B2430", "#E3E8F1")
    return (chart.configure(background="transparent").configure_view(stroke=None)
            .configure_axis(labelColor=txt, titleColor=txt, gridColor=grid, domainColor=grid, tickColor=grid, labelFontSize=12, labelLimit=240)
            .configure_legend(labelColor=txt, titleColor=txt, orient="top", title=None))


def nice_bar(series: pd.Series, *, fmt: str = ".2f", horizontal: bool = False, domain=None, height: int | None = None):
    """Rounded gradient bars with value labels and tooltips (replaces the flat st.bar_chart)."""
    top, bottom, _ = _PALETTES[st.session_state.get("style", "Classic")]
    dark = bool(st.session_state.get("dark"))
    d = pd.DataFrame({"label": series.index.astype(str), "value": series.values})
    scale = alt.Scale(domain=domain, nice=True) if domain else alt.Scale(zero=True, nice=True)
    tip = [alt.Tooltip("label:N", title="Item"), alt.Tooltip("value:Q", title="Value", format=fmt)]
    lab_color = "#E7ECF5" if dark else "#1B2430"
    if horizontal:
        grad = alt.Gradient(gradient="linear", stops=[alt.GradientStop(color=top, offset=0), alt.GradientStop(color=bottom, offset=1)], x1=0, y1=1, x2=1, y2=1)
        base = alt.Chart(d).encode(y=alt.Y("label:N", sort=alt.EncodingSortField("value", order="descending"), title=None),
                                   x=alt.X("value:Q", title=None, scale=scale, axis=alt.Axis(format=fmt, grid=True)), tooltip=tip)
        bars = base.mark_bar(cornerRadiusTopRight=8, cornerRadiusBottomRight=8, size=18, color=grad)
        text = base.mark_text(align="left", dx=6, color=lab_color, fontSize=12).encode(text=alt.Text("value:Q", format=fmt))
        h = height or max(160, 34 * len(d) + 30)
    else:
        grad = alt.Gradient(gradient="linear", stops=[alt.GradientStop(color=top, offset=0), alt.GradientStop(color=bottom, offset=1)], x1=1, y1=0, x2=1, y2=1)
        base = alt.Chart(d).encode(x=alt.X("label:N", sort=None, title=None, axis=alt.Axis(labelAngle=0 if len(d) <= 6 else -35)),
                                   y=alt.Y("value:Q", title=None, scale=scale, axis=alt.Axis(format=fmt, grid=True)), tooltip=tip)
        bars = base.mark_bar(cornerRadiusTopLeft=9, cornerRadiusTopRight=9, color=grad)
        text = base.mark_text(dy=-8, color=lab_color, fontSize=12).encode(text=alt.Text("value:Q", format=fmt))
        h = height or 320
    st.altair_chart(_theme((bars + text).properties(height=h)), width="stretch", theme=None)


def nice_grouped(frame: pd.DataFrame, *, fmt: str = ".3f"):
    """Grouped bars: one cluster per row (model), one bar per column (metric)."""
    palette = _PALETTES[st.session_state.get("style", "Classic")][2]
    long = frame.rename_axis("model").reset_index().melt("model", var_name="metric", value_name="score")
    chart = alt.Chart(long).mark_bar(cornerRadiusTopLeft=6, cornerRadiusTopRight=6).encode(
        x=alt.X("model:N", sort=None, title=None, axis=alt.Axis(labelAngle=-20)),
        xOffset=alt.XOffset("metric:N"),
        y=alt.Y("score:Q", title=None, scale=alt.Scale(domain=[0, 1])),
        color=alt.Color("metric:N", scale=alt.Scale(domain=list(frame.columns), range=palette[: len(frame.columns)] * 2)),
        tooltip=["model:N", "metric:N", alt.Tooltip("score:Q", format=fmt)]).properties(height=360)
    st.altair_chart(_theme(chart), width="stretch", theme=None)


def card(icon: str, title: str, text: str, pill: str = "", ok: bool = True, tone: int = 0):
    c1, c2 = BADGES[tone % len(BADGES)]
    badge = f'<span class="pill {"ok" if ok else "warn"}">{pill}</span>' if pill else ""
    st.markdown(f'<div class="card"><div class="ico" style="background:linear-gradient(135deg,{c1},{c2})">{svg(icon)}</div>'
                f'<h4>{title}</h4><p>{text}</p>{badge}</div>', unsafe_allow_html=True)


def page_header(material_icon: str, title: str):
    st.markdown(f'<div class="crumb">AI & Data Analysis Integrated Web Service</div>', unsafe_allow_html=True)
    st.header(f":material/{material_icon}: {title}")


def has_pkg(name: str) -> bool:
    return importlib.util.find_spec(name) is not None


def pkg_version(dist: str):
    try:
        return importlib.metadata.version(dist)
    except Exception:  # noqa: BLE001
        return None


def csv_button(label: str, frame: pd.DataFrame, filename: str, key: str):
    st.download_button(label, frame.to_csv(index=False).encode("utf-8-sig"), filename, "text/csv", key=key,
                       icon=":material/download:")


DEMO_DIR = Path(__file__).resolve().parents[1] / "demo_results"


def load_demo(name: str):
    """Results computed in advance (tools/make_demo_results.py), so a demo never waits for training."""
    try:
        return json.loads((DEMO_DIR / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        st.warning("The saved demo results are not available in this deployment.")
        return None


def demo_note(flag: str):
    if st.session_state.get(flag):
        st.caption(":material/inventory_2: Showing saved demo results, computed in advance with the default settings. "
                   "Press the run button to train live.")


def json_button(label: str, obj, filename: str, key: str):
    st.download_button(label, json.dumps(obj, indent=2, ensure_ascii=False).encode("utf-8"), filename, "application/json", key=key,
                       icon=":material/data_object:")


class ApiError(Exception):
    def __init__(self, message, kind="error"):
        super().__init__(message)
        self.kind = kind  # "error" | "warning"


@st.cache_data(ttl=20, show_spinner=False)
def backend_online(url: str) -> bool:
    if not url:
        return False
    try:
        return requests.get(f"{url}/health", timeout=(2, 4)).ok
    except requests.RequestException:
        return False


def call(method, path, local, **kw):
    """Try the backend (short connect timeout); on connection problems fall back to the local engine.
    `local` is a zero-arg callable returning the same JSON-shaped dict the API would."""
    if backend_online(BACKEND_URL):
        try:
            r = requests.request(method, f"{BACKEND_URL}{path}", timeout=(CONNECT_TIMEOUT, READ_TIMEOUT), **kw)
        except requests.RequestException:
            backend_online.clear()  # mark offline, use local engine below
        else:
            if r.ok:
                return r.json()
            try:
                detail = r.json().get("detail", r.text)
            except ValueError:
                detail = r.text[:300]
            if isinstance(detail, list):  # FastAPI validation errors
                detail = "; ".join(f"{'.'.join(map(str, d.get('loc', [])[1:]))}: {d.get('msg')}" for d in detail)
            raise ApiError(detail, "warning" if r.status_code == 503 else "error")
    try:
        return local()
    except (ValueError, KeyError) as e:
        raise ApiError(str(e))
    except (vision.VisionUnavailable, benchmark.DatasetUnavailable) as e:
        raise ApiError(str(e), "warning")


def show_error(e: ApiError):
    (st.warning if e.kind == "warning" else st.error)(str(e))


def df(records) -> pd.DataFrame:
    return pd.DataFrame(records)


# ------------------------------------------------------------------ sidebar
OVERVIEW = "Overview"
MODULES = [
    "1. Gemini Auto-Reply Webhook",
    "2. Titanic ML Benchmark & EDA",
    "3. ResNet-18 Image Classification",
    "4. YOLOv8 Object Detection",
    "5. RAG Document Q&A",
    "6. Movie Recommender",
    "7. CSV AutoML Lab",
    "8. File Summarizer (n8n)",
]
def go_to(target: str):
    st.session_state["nav"] = target


with st.sidebar:
    _logo = logo_data_uri()
    _mark = f'<img src="{_logo}" alt="Logo">' if _logo else '<div class="logo">AI</div>'
    with st.container(key="brand"):   # logo + title; an invisible button on top sends people back to the Overview
        st.markdown(f'<div class="brand">{_mark}<b>AI & Data <span>Analysis</span></b></div>'
                    '<div class="brand-sub">Integrated web service</div>', unsafe_allow_html=True)
        st.button("Back to Overview", key="brand_btn", on_click=go_to, args=(OVERVIEW,), help="Back to the Overview")
    module = st.radio("Select AI Module", [OVERVIEW, *MODULES], key="nav")
    st.divider()
    st.toggle("Dark mode", key="dark", help="Switch the whole app between light and dark.")
    st.toggle("Show explanations", key="explain", help="Short plain-language notes that explain what each module and result means.")
    st.selectbox("Visual style", STYLES, key="style", help="Classic is clean and flat. Diagonal uses slanted shapes. Aurora uses soft moving colour and glass cards.")
    if BACKEND_URL and backend_online(BACKEND_URL):
        st.success("Backend: online")
    elif BACKEND_URL:
        st.warning("Backend unreachable — using the built-in local engine.")
    else:
        st.info("Backend: not configured (BACKEND_URL). Using the built-in local engine.")
    st.caption(":material/check_circle: Gemini key configured" if llm_configured()
               else ":material/error: Gemini key not set — template/extractive fallbacks are used")




# ------------------------------------------------------------------ Overview
TECH = [
    ("Streamlit", "streamlit", "Web interface", "https://streamlit.io"),
    ("FastAPI", "fastapi", "REST API & webhook", "https://fastapi.tiangolo.com"),
    ("pandas", "pandas", "Data wrangling", "https://pandas.pydata.org"),
    ("scikit-learn", "scikit-learn", "Classic ML models", "https://scikit-learn.org"),
    ("XGBoost", "xgboost", "Gradient boosting", "https://xgboost.readthedocs.io"),
    ("PyTorch", "torch", "ResNet-18 inference", "https://pytorch.org"),
    ("Ultralytics", "ultralytics", "YOLOv8 detection", "https://docs.ultralytics.com"),
    ("Google Gemini", "google-genai", "LLM replies & RAG", "https://ai.google.dev"),
    ("Matplotlib", "matplotlib", "Charts", "https://matplotlib.org"),
    ("Pydantic", "pydantic", "Input validation", "https://docs.pydantic.dev"),
]


ABBR = {"Streamlit": "St", "FastAPI": "Fa", "pandas": "Pd", "scikit-learn": "Sk", "XGBoost": "Xg", "PyTorch": "Pt",
        "Ultralytics": "Ul", "Google Gemini": "Gm", "Matplotlib": "Mp", "Pydantic": "Py"}


def tech_grid():
    items = []
    for i, (name, dist, role, url) in enumerate(TECH):
        ver = pkg_version(dist)
        c1, c2 = BADGES[i % len(BADGES)]
        initials = ABBR.get(name, name[:2].title())
        meta = f"{role} · v{ver}" if ver else f"{role} · not installed here"
        items.append(
            f'<a class="tech{"" if ver else " off"}" href="{url}" target="_blank" rel="noopener noreferrer">'
            f'<span class="badge" style="background:linear-gradient(135deg,{c1},{c2})">{initials}</span>'
            f'<span class="txt"><b>{name}</b><small>{meta}</small></span><span class="go">{svg("arrow", 18)}</span></a>')
    st.markdown(f'<div class="techgrid">{"".join(items)}</div>', unsafe_allow_html=True)


def page_overview():
    hero("AI & Data Analysis Integrated Web Service",
         "Auto-reply webhook · ML benchmark & EDA · image classification · object detection · document Q&A")
    engine = "FastAPI" if (BACKEND_URL and backend_online(BACKEND_URL)) else "Built-in"
    comments = autoreply.STORE.all()
    c = st.columns(4)
    c[0].metric("Engine", engine)
    c[1].metric("Gemini", "Connected" if llm_configured() else "Fallback")
    c[2].metric("Comments handled", len(comments))
    c[3].metric("Failed", sum(r["status"] == "failed" for r in comments))

    section("Modules", "Open any module to try it with your own input.")
    vision_ok = has_pkg("torch") and has_pkg("torchvision")
    yolo_ok = has_pkg("ultralytics")
    cards = [
        ("chat", "Gemini Auto-Reply Webhook", "Validated webhook with duplicate protection, status tracking, settings and error log.", "Ready", True),
        ("chart", "Titanic Benchmark & EDA", "Compare six models, explore the data with filters, predict a passenger, and browse MovieLens.", "Ready", True),
        ("image", "ResNet-18 Classification", "Cat vs. dog prediction with confidence bars and top-5 classes.", "Ready" if vision_ok else "Needs PyTorch", vision_ok),
        ("scan", "YOLOv8 Detection", "Bounding boxes, class counts and a detections table on your own images.", "Ready" if yolo_ok else "Needs ultralytics", yolo_ok),
        ("doc", "RAG Document Q&A", "Upload a TXT/PDF and get answers grounded in the document, or a clear 'not found'.", "Ready", True),
        ("rocket", "Movie Recommender", "Rate movies you know and get personalised picks from 1M real MovieLens ratings, with an offline accuracy test.", "Ready", True),
        ("chart", "CSV AutoML Lab", "Upload any CSV, choose a target, and let five models compete. See the leaderboard and what mattered.", "Ready", True),
        ("bulb", "File Summarizer (n8n)", "Upload a CSV, JSON or TXT file and get a written summary. The same pipeline is available as an n8n workflow.", "Ready", True),
    ]
    cols = st.columns(3)
    for i, (ic, t, d, pill, ok) in enumerate(cards):
        with cols[i % 3]:
            card(ic, t, d, pill, ok, tone=i)
            st.button("Open module", key=f"open{i}", on_click=go_to, args=(MODULES[i],), width="stretch")
            st.write("")
    with cols[len(cards) % 3]:
        card("rocket", "Quick start", "Pick a module here or in the sidebar. Every page waits for your input — nothing runs until you press its button.", "Tip", True, tone=5)

    section("Technology stack", "Everything this service is built with — click a card to open its documentation.")
    tech_grid()


# ------------------------------------------------------------------ Module 1
def _local_submit(payload):
    rec, created = autoreply.process_comment(payload)
    return {"accepted": True, "duplicate": not created, **rec}


def page_autoreply():
    page_header("forum", "Gemini Auto-Reply Webhook")
    explain('A blog comment arrives at the <b>webhook</b>. The service rejects duplicates, asks Gemini to write a friendly reply (or uses a built-in template when no key is set) and keeps every comment and its status in the queue.')
    t_submit, t_queue, t_settings, t_errors = st.tabs(["Submit comment", "Queue & history", "Settings", "Errors"])

    with t_submit:
        if "cid" not in st.session_state:
            st.session_state["cid"] = f"c-{uuid.uuid4().hex[:8]}"
        if st.button("Generate a new comment_id", icon=":material/autorenew:"):
            st.session_state["cid"] = f"c-{uuid.uuid4().hex[:8]}"
        with st.form("comment_form"):
            c1, c2, c3 = st.columns(3)
            comment_id = c1.text_input("comment_id", key="cid")
            post_id = c2.text_input("post_id", value="post-1")
            author = c3.text_input("author")
            content = st.text_area("content", height=120)
            go = st.form_submit_button("Send to webhook", type="primary", icon=":material/send:")
        if go:
            payload = dict(comment_id=comment_id, post_id=post_id, author=author, content=content)
            try:
                res = call("POST", "/webhook/comment", lambda: _local_submit(payload), json=payload)
                if res.get("duplicate"):
                    st.info(f"comment_id '{res['comment_id']}' was already received — not processed again.")
                else:
                    st.success("Accepted.")
                st.json({k: res.get(k) for k in ("comment_id", "status", "reply_source", "error")})
                if res.get("ai_reply"):
                    st.markdown("**AI reply**")
                    st.write(res["ai_reply"])
                elif res.get("status") in ("pending", "processing"):
                    st.caption("Still processing — open **Queue & history** and refresh.")
            except ApiError as e:
                show_error(e)

    with t_queue:
        status = st.selectbox("Filter by status", ["all", *autoreply.STATUSES])
        st.button("Refresh", icon=":material/refresh:")
        try:
            rows = call("GET", "/comments", lambda: autoreply.STORE.all(),
                        params={"status": status} if status != "all" else None)
            if status != "all":
                rows = [r for r in rows if r["status"] == status]
            if rows:
                d = df(rows)[["comment_id", "post_id", "author", "content", "status", "reply_source", "ai_reply", "error"]]
                st.dataframe(d, width="stretch", hide_index=True)
                csv_button("Export comments (CSV)", d, "comments.csv", "dl_comments")
                c = d["status"].value_counts()
                cols = st.columns(4)
                for col, s in zip(cols, autoreply.STATUSES):
                    col.metric(s, int(c.get(s, 0)))
                failed = [r["comment_id"] for r in rows if r["status"] == "failed"]
                if failed:
                    pick = st.selectbox("Retry a failed comment", failed)
                    if st.button("Retry"):
                        call("POST", f"/comments/{pick}/retry", lambda: autoreply.retry_comment(pick))
                        st.rerun()
            else:
                st.info("No comments yet.")
        except ApiError as e:
            show_error(e)

    with t_settings:
        try:
            cur = call("GET", "/settings", lambda: dict(autoreply.STORE.settings))
            with st.form("settings_form"):
                enabled = st.checkbox("Auto-reply enabled", value=cur["auto_reply_enabled"])
                tone = st.selectbox("Tone", autoreply.TONES, index=autoreply.TONES.index(cur["tone"]))
                lang = st.selectbox("Reply language", autoreply.LANGUAGES, index=autoreply.LANGUAGES.index(cur["language"]))
                max_chars = st.number_input("Max characters", 50, 2000, int(cur["max_chars"]), step=50)
                sig = st.text_input("Signature (optional)", value=cur["signature"])
                if st.form_submit_button("Save settings", type="primary"):
                    new = dict(auto_reply_enabled=enabled, tone=tone, language=lang, max_chars=int(max_chars), signature=sig)
                    call("PUT", "/settings", lambda: autoreply.STORE.set_settings(new), json=new)
                    st.success("Settings saved.")
        except ApiError as e:
            show_error(e)

    with t_errors:
        try:
            errs = call("GET", "/errors", lambda: list(autoreply.STORE.errors))
            st.dataframe(df(errs), width="stretch", hide_index=True) if errs else st.success("No errors recorded.")
        except ApiError as e:
            show_error(e)


# ------------------------------------------------------------------ Module 2
AGE_BINS = [0, 12, 18, 30, 50, 120]
AGE_LABELS = ["Child (0-12)", "Teen (13-18)", "Young adult (19-30)", "Adult (31-50)", "Senior (51+)"]


def tab_titanic_benchmark():
    explain("Six different models learn from the same Titanic passengers and are tested on a hidden part of the data. The <b>test size</b> is how much is hidden; the <b>seed</b> fixes the random split so results can be repeated.")
    st.markdown("Pick the models and split settings, then run. Metrics: **Recall, F1-Score, AUROC, PRAUC** "
                "(stratified split, preprocessing fit on the training part only).")
    c1, c2, c3 = st.columns([3, 1, 1])
    chosen = c1.multiselect("Models", benchmark.MODEL_NAMES, default=benchmark.MODEL_NAMES)
    test_size = c2.slider("Test size", 0.1, 0.5, 0.2, 0.05)
    seed = c3.number_input("Random seed", 0, 9999, 42)
    shown = st.multiselect("Metrics to show", benchmark.METRICS, default=benchmark.METRICS)
    bc1, bc2, _ = st.columns([2, 2, 3])
    run_bench = bc1.button("Run Benchmark & Evaluate Models", type="primary", icon=":material/play_arrow:")
    if bc2.button("Load saved demo results", icon=":material/inventory_2:", key="bench_demo_btn",
                  help="Instantly show results computed in advance (all six models, 20% test, seed 42)."):
        d = load_demo("titanic_benchmark.json")
        if d:
            st.session_state["bench"] = (pd.DataFrame(d["results"]).T[benchmark.METRICS], d["test_size"], d["seed"])
            st.session_state["bench_demo"] = True
    if run_bench:
        if not chosen:
            st.warning("Select at least one model.")
        else:
            try:
                with st.spinner("Training models..."):
                    res = call("GET", "/api/titanic/benchmark", lambda: benchmark.run_titanic_benchmark(chosen, test_size, int(seed)),
                               params={"models": chosen, "test_size": test_size, "seed": int(seed)})
                st.session_state["bench"] = (pd.DataFrame(res).T[benchmark.METRICS], test_size, int(seed))
                st.session_state["bench_demo"] = False
            except ApiError as e:
                show_error(e)
    if "bench" in st.session_state:
        m_all, ts, sd = st.session_state["bench"]
        if not shown:
            st.info("Choose at least one metric to display.")
            return
        m = m_all[shown]
        st.success("Benchmark completed.")
        demo_note("bench_demo")
        st.caption(f"Test size {ts:.0%} · seed {sd} · {len(m)} model(s)")
        best = st.columns(len(shown))
        for col, metric in zip(best, shown):
            col.metric(f"Best {metric}", m[metric].idxmax(), f"{m[metric].max():.4f}")
        st.dataframe(m.style.highlight_max(axis=0, color="#CDEFD9").format("{:.4f}"), width="stretch")
        nice_grouped(m)
        explain("<b>Recall</b>: of the people who really survived, how many the model found. <b>F1</b>: balance between catching survivors and avoiding false alarms. "
                "<b>AUROC</b> and <b>PRAUC</b>: how well the model ranks survivors above non-survivors, whatever cut-off is used (closer to 1 is better). Green cells mark the best score per metric.")
        d1, d2, _ = st.columns([2, 2, 3])
        with d1:
            csv_button("Download results (CSV)", m.reset_index(names="Model"), "titanic_benchmark.csv", "dl_bench")
        with d2:
            json_button("Download results (JSON)", m.to_dict(orient="index"), "titanic_benchmark.json", "dl_bench_json")


def tab_titanic_eda():
    try:
        d = df(call("GET", "/api/titanic/data", lambda: {"rows": benchmark.titanic_records()})["rows"])
    except ApiError as e:
        show_error(e)
        return
    d["Embarked"] = d["Embarked"].fillna("Unknown")
    d["Age group"] = pd.cut(d["Age"], AGE_BINS, labels=AGE_LABELS)
    st.markdown("Filter the passengers, choose how to group them, and inspect the rows.")
    f1, f2, f3 = st.columns(3)
    sex = f1.multiselect("Sex", sorted(d["Sex"].unique()), default=sorted(d["Sex"].unique()))
    pcl = f2.multiselect("Passenger class", sorted(d["Pclass"].unique()), default=sorted(d["Pclass"].unique()))
    emb = f3.multiselect("Port of embarkation", sorted(d["Embarked"].unique()), default=sorted(d["Embarked"].unique()))
    g1, g2, g3 = st.columns([2, 2, 1])
    age_lo, age_hi = g1.slider("Age range", 0, 80, (0, 80))
    fare_max = int(-(-d["Fare"].max() // 1))  # round up so the top fare is included
    fare_lo, fare_hi = g2.slider("Fare range", 0, fare_max, (0, fare_max))
    unk = g3.checkbox("Include unknown age", value=True)
    age_ok = d["Age"].between(age_lo, age_hi) | (d["Age"].isna() & unk)
    f = d[d["Sex"].isin(sex) & d["Pclass"].isin(pcl) & d["Embarked"].isin(emb) & age_ok & d["Fare"].between(fare_lo, fare_hi)]
    if f.empty:
        st.info("No passengers match these filters.")
        return
    m = st.columns(4)
    m[0].metric("Passengers", len(f))
    m[1].metric("Survival rate", f"{f['Survived'].mean():.1%}")
    m[2].metric("Average age", f"{f['Age'].mean():.1f}")
    m[3].metric("Average fare", f"{f['Fare'].mean():.1f}")

    section("Build a chart")
    b1, b2 = st.columns(2)
    group = b1.selectbox("Group by", ["Sex", "Pclass", "Embarked", "Age group", "SibSp", "Parch"])
    measure = b2.selectbox("Measure", ["Survival rate", "Passenger count", "Average age", "Average fare"])
    gb = f.groupby(group, observed=True)
    series = {"Survival rate": gb["Survived"].mean(), "Passenger count": gb.size(), "Average age": gb["Age"].mean(),
              "Average fare": gb["Fare"].mean()}[measure]
    chart = series.rename(measure).to_frame()
    chart.index = chart.index.astype(str)
    nice_bar(chart[measure], fmt={"Survival rate": ".0%", "Passenger count": ",.0f"}.get(measure, ",.1f"), domain=[0, 1] if measure == "Survival rate" else None)
    explain("Pick how to group the passengers and what to measure. For example, grouping by <b>Sex</b> and measuring <b>Survival rate</b> shows the share who survived in each group.")

    section("Browse the data")
    q = st.text_input("Search passenger name")
    cols = st.multiselect("Columns", list(d.columns), default=["Name", "Survived", "Pclass", "Sex", "Age", "Fare", "Embarked"])
    view = f[f["Name"].str.contains(q, case=False, na=False)] if q else f
    st.caption(f"{len(view)} row(s)")
    st.dataframe(view[cols] if cols else view, width="stretch", hide_index=True)
    csv_button("Download filtered data (CSV)", view[cols] if cols else view, "titanic_filtered.csv", "dl_titanic")
    miss = d.drop(columns=["Age group"]).replace("Unknown", pd.NA).isna().sum()
    with st.expander("Missing values per column"):
        st.dataframe(miss[miss > 0].rename("missing").reset_index().rename(columns={"index": "column"}), hide_index=True)


def tab_titanic_predict():
    st.markdown("Board the Titanic. Fill in your details and a model estimates whether you would have survived, "
                "then compares you with real passengers.")
    with st.form("predict_form"):
        n1, n2 = st.columns([2, 1])
        name = n1.text_input("Your name (printed on the ticket)", placeholder="e.g. Jack Dawson")
        model = n2.selectbox("Model", benchmark.MODEL_NAMES, index=1)
        c2, c3 = st.columns(2)
        pclass = c2.radio("Passenger class", [1, 2, 3], index=2, horizontal=True)
        sex = c3.radio("Sex", ["female", "male"], horizontal=True)
        d1, d2, d3, d4 = st.columns(4)
        age = d1.number_input("Age", 0.0, 100.0, 30.0, 1.0)
        sibsp = d2.number_input("Siblings / spouses aboard", 0, 10, 0)
        parch = d3.number_input("Parents / children aboard", 0, 10, 0)
        fare = d4.number_input("Fare", 0.0, 1000.0, 15.0, 1.0)
        embarked = st.selectbox("Port of embarkation", ["S", "C", "Q"], format_func=lambda x: {"S": "Southampton (S)", "C": "Cherbourg (C)", "Q": "Queenstown (Q)"}[x])
        go = st.form_submit_button("Get my boarding pass", type="primary", icon=":material/confirmation_number:")
    if go:
        body = dict(model=model, pclass=int(pclass), sex=sex, age=float(age), sibsp=int(sibsp), parch=int(parch),
                    fare=float(fare), embarked=embarked)
        try:
            res = call("POST", "/api/titanic/predict", lambda: benchmark.predict_titanic(**body), json=body)
            rows = call("GET", "/api/titanic/data", lambda: {"rows": benchmark.titanic_records()})["rows"]
            sim = ticket.similar_passengers(rows, body["pclass"], sex, body["age"])
            st.session_state["pass"] = dict(res=res, sim=sim, name=name.strip(), body=body)
            if res["survival_probability"] >= 0.5:
                st.balloons()
            else:
                st.toast("The odds were against this passenger... try another class or fare!", icon=":material/sailing:")
        except ApiError as e:
            show_error(e)
    saved = st.session_state.get("pass")
    if not saved:
        return
    res, sim, body = saved["res"], saved["sim"], saved["body"]
    p = res["survival_probability"]
    ok = p >= 0.5
    tone = "#1F9D6B" if ok else "#D64545"
    who = saved["name"] or "Passenger"
    st.markdown(
        f"<div class='card' style='min-height:0;border-left:6px solid {tone}'>"
        f"<h4>{who} &middot; class {body['pclass']} &middot; {body['sex']} &middot; age {body['age']:g}</h4>"
        f"<p style='font-size:1.7rem;font-weight:700;color:{tone};margin:.2rem 0'>{p:.0%} &nbsp; {res['prediction']}</p>"
        f"<p>Estimate from {res['model']} trained on all 891 passengers.</p></div>", unsafe_allow_html=True)
    st.progress(p)
    m1, m2, m3 = st.columns(3)
    if sim["n"]:
        m1.metric("Passengers like you", sim["n"], help=f"Same class and sex, age within ±{sim['window']:g} years")
        m2.metric("Of them survived", f"{sim['survived']} ({sim['rate']:.0%})")
    else:
        m1.metric("Passengers like you", 0)
    m3.metric("Overall survival rate", f"{sum(int(r['Survived']) for r in rows) / len(rows):.0%}")
    png = ticket.render_ticket(who, body["pclass"], body["sex"], body["age"], body["embarked"], p, res["prediction"], sim, res["model"])
    st.image(png, caption="Your boarding pass", width="stretch")
    st.download_button("Download boarding pass (PNG)", png, "titanic_boarding_pass.png", "image/png",
                       key="dl_pass", icon=":material/download:")
    with st.expander("What if...? Compare all six models on this passenger"):
        if st.button("Run all models", key="whatif"):
            out = []
            for m in benchmark.MODEL_NAMES:
                try:
                    r = call("POST", "/api/titanic/predict", lambda m=m: benchmark.predict_titanic(**{**body, "model": m}), json={**body, "model": m})
                    out.append({"model": m, "survival_probability": r["survival_probability"], "prediction": r["prediction"]})
                except ApiError as e:
                    show_error(e)
                    break
            if out:
                t = pd.DataFrame(out)
                nice_bar(t.set_index("model")["survival_probability"], fmt=".0%", domain=[0, 1])
                explain("Each bar is one model's estimate of your chance of survival. When the models disagree, the answer is uncertain. It is an estimate from 891 passengers, not a promise.")
                st.dataframe(t, hide_index=True, width="stretch")


def tab_movielens():
    st.markdown("MovieLens 1M from `wesm/pydata-book` (3rd-edition/datasets/movielens). The first load downloads about 24 MB.")
    if st.button("Load MovieLens dataset", type="primary", icon=":material/cloud_download:"):
        try:
            with st.spinner("Loading dataset..."):
                st.session_state["ml"] = call("GET", "/api/movielens/eda", benchmark.movielens_eda)
        except ApiError as e:
            show_error(e)
    d = st.session_state.get("ml")
    if not d:
        return
    c = st.columns(4)
    for col, (k, v) in zip(c, d["sizes"].items()):
        col.metric(k.title(), f"{v:,}")
    c[3].metric("Mean rating", d["overall_mean_rating"])

    section("Explore the movies")
    movies = df(d["movies"])
    genres = [g["genre"] for g in d["all_genres"]]
    e1, e2 = st.columns([2, 2])
    q = e1.text_input("Search title")
    pick = e2.multiselect("Genres (movie must match all)", genres)
    e3, e4, e5 = st.columns(3)
    min_n = e3.slider("Minimum number of ratings", 1, 1000, 100)
    sort_by = e4.selectbox("Sort by", ["mean_rating", "n", "year", "title"], format_func=lambda x: {"mean_rating": "Average rating", "n": "Number of ratings", "year": "Release year", "title": "Title"}[x])
    top_n = e5.slider("Rows to show", 5, 50, 15)
    f = movies[movies["n"] >= min_n]
    if q:
        f = f[f["title"].str.contains(q, case=False, na=False)]
    for g in pick:
        f = f[f["genres"].str.contains(g, regex=False)]
    f = f.sort_values(sort_by, ascending=(sort_by == "title")).head(top_n)
    if f.empty:
        st.info("No movies match these filters.")
    else:
        st.dataframe(f[["title", "genres", "year", "mean_rating", "n", "mean_male", "mean_female"]], width="stretch", hide_index=True)
        csv_button("Download this list (CSV)", f, "movielens_selection.csv", "dl_ml")
        nice_bar(f.set_index("title")["mean_rating"].head(25), fmt=".2f", horizontal=True, domain=[0, 5])

    section("Breakdowns")
    view = st.radio("Show", ["Rating distribution", "By age group", "By gender", "Genres"], horizontal=True)
    if view == "Rating distribution":
        nice_bar(df(d["rating_dist"]).set_index("rating")["count"], fmt=",.0f")
    elif view == "By age group":
        nice_bar(df(d["mean_by_age"]).set_index("age_group")["mean_rating"], fmt=".2f", domain=[0, 5])
    elif view == "By gender":
        st.dataframe(df(d["mean_by_gender"]), hide_index=True, width="stretch")
    else:
        st.dataframe(df(d["all_genres"]), hide_index=True, width="stretch")


def page_titanic():
    page_header("monitoring", "ML Benchmark & EDA")
    t1, t2, t3, t4 = st.tabs(["Titanic benchmark", "Titanic EDA", "Survival predictor", "2nd dataset: MovieLens (pydata-book)"])
    with t1:
        tab_titanic_benchmark()
    with t2:
        tab_titanic_eda()
    with t3:
        tab_titanic_predict()
    with t4:
        tab_movielens()


# ------------------------------------------------------------------ Modules 3 & 4
def _upload(label, key):
    """Upload a file or take a photo with the webcam / phone camera."""
    t_up, t_cam = st.tabs(["Upload image", "Take a photo"])
    f = t_up.file_uploader(label, type=["jpg", "jpeg", "png"], key=f"up_{key}")
    shot = None
    with t_cam:
        if st.toggle("Turn on camera", key=f"camtoggle_{key}"):
            shot = st.camera_input("Point the camera at a cat, a dog or any objects", key=f"cam_{key}")
    if f:
        return f.name, f.getvalue(), f.type or "image/jpeg"
    if shot:
        return "camera.jpg", shot.getvalue(), "image/jpeg"
    return None


def page_classify():
    page_header("image", "ResNet-18 Image Classification (Cat vs. Dog)")
    explain('ResNet-18 is a neural network trained on ImageNet. The app reads its scores for the dog and cat classes and turns them into one cat-or-dog answer with a confidence percentage.')
    up = _upload("Upload an image (cat or dog)...", "cls")
    if not up:
        return
    left, right = st.columns(2)
    left.image(up[1], caption="Uploaded image", width="stretch")
    if right.button("Classify Image", type="primary", icon=":material/play_arrow:"):
        try:
            with st.spinner("Classifying..."):
                res = call("POST", "/api/classify", lambda: vision.classify_image(up[1]), files={"file": up})
            right.metric("Prediction", res["label"], f"{res['confidence']:.1%} confidence")
            right.progress(res["cat_probability"], text=f"Cat {res['cat_probability']:.1%}")
            right.progress(res["dog_probability"], text=f"Dog {res['dog_probability']:.1%}")
            right.caption(f"Model: {res['model']}")
            right.subheader("Top-5 classes")
            right.dataframe(df(res["top5"]).assign(probability=lambda x: (x["probability"] * 100).round(2).astype(str) + " %"),
                            hide_index=True, width="stretch")
        except ApiError as e:
            show_error(e)


def page_yolo():
    page_header("frame_inspect", "YOLOv8 Object Detection")
    explain('YOLOv8 looks at the whole image once and draws a box around every object it recognises. The <b>confidence threshold</b> hides boxes the model is less sure about.')
    up = _upload("Upload an image with objects...", "yolo")
    if not up:
        return
    conf = st.slider("Confidence threshold", 0.05, 0.95, 0.25, 0.05)
    if st.button("Run Object Detection", type="primary", icon=":material/play_arrow:"):
        try:
            with st.spinner("Running YOLOv8..."):
                res = call("POST", "/api/yolo", lambda: vision.detect_objects(up[1], conf), files={"file": up})
            res["detections"] = [d for d in res["detections"] if d["confidence"] >= conf]
            res["count"] = len(res["detections"])
            summary = {}
            for d in res["detections"]:
                summary[d["class"]] = summary.get(d["class"], 0) + 1
            a, b = st.columns(2)
            a.image(up[1], caption="Original", width="stretch")
            if res.get("annotated_png_b64"):
                b.image(base64.b64decode(res["annotated_png_b64"]), caption="Detections", width="stretch")
            else:
                b.info("Annotated image not available — see the table below.")
            m = st.columns(3)
            m[0].metric("Objects found", res["count"]); m[1].metric("Distinct classes", len(summary))
            m[2].metric("Model", res["model"])
            if res["detections"]:
                s1, s2 = st.columns([1, 2])
                s1.subheader("Counts"); s1.dataframe(pd.Series(summary, name="count").rename_axis("class").reset_index(), hide_index=True)
                s2.subheader("Detections"); s2.dataframe(df(res["detections"]), hide_index=True, width="stretch")
                csv_button("Download detections (CSV)", df(res["detections"]), "detections.csv", "dl_det")
            else:
                st.info("No objects detected at this threshold. Try lowering it.")
        except ApiError as e:
            show_error(e)


# ------------------------------------------------------------------ Module 5
def _render_turn(t):
    with st.chat_message("user"):
        st.write(t["q"])
    with st.chat_message("assistant"):
        if t.get("error"):
            st.error(t["error"])
            return
        (st.write if t["grounded"] else st.warning)(t["a"])
        st.caption(f"{'Grounded in the document' if t['grounded'] else 'Not found in the document'} · mode: {t['mode']} · "
                   f"chunks searched: {t['n_chunks']}")
        if t["sources"]:
            with st.expander(f"Retrieved context ({len(t['sources'])})"):
                for i, src in enumerate(t["sources"], 1):
                    st.markdown(f"**[{i}]** relevance {src['score']}")
                    st.text(src["text"])


def page_rag():
    page_header("menu_book", "RAG Document Q&A")
    explain('<b>RAG</b> means retrieve, then answer: the app finds the passages of your document that best match the question and answers only from them. If the document does not contain the answer, it tells you.')
    doc = st.file_uploader("Upload reference document (TXT/PDF)", type=["txt", "pdf"])
    if doc and st.session_state.get("rag_doc") != doc.name:   # new document -> fresh conversation
        st.session_state["rag_doc"], st.session_state["rag_chat"] = doc.name, []
    chat = st.session_state.setdefault("rag_chat", [])
    if not doc:
        st.info("Upload a document, then chat with it. Answers come only from the document; "
                "if the information is missing you will be told.")
    for t in chat:
        _render_turn(t)
    q = st.chat_input("Ask a question about the document", disabled=not doc)
    if doc and q and q.strip():
        data = doc.getvalue()
        try:
            with st.spinner("Retrieving context and answering..."):
                res = call("POST", "/api/rag", lambda: rag.answer_question(doc.name, data, q),
                           files={"file": (doc.name, data, doc.type or "text/plain")}, data={"question": q})
            turn = dict(q=q, a=res["answer"], grounded=res["grounded"], mode=res["mode"], n_chunks=res["n_chunks"], sources=res["sources"])
        except ApiError as e:
            turn = dict(q=q, error=str(e))
        chat.append(turn)
        _render_turn(turn)
    if chat:
        c1, c2 = st.columns([1, 1])
        text = "\n\n".join(f"Q: {t['q']}\nA: {t.get('a') or t.get('error')}" for t in chat)
        c1.download_button("Download conversation (TXT)", text.encode("utf-8"), "conversation.txt", key="dl_rag", icon=":material/download:")
        if c2.button("Clear conversation", icon=":material/delete:"):
            st.session_state["rag_chat"] = []
            st.rerun()


# ------------------------------------------------------------------ Module 6
def _rec_card(r, rank):
    st.markdown(
        f"<div class='card' style='min-height:0'><h4>#{rank} {r['title']}</h4>"
        f"<p>{r['genres'].replace('|', ' · ')}</p>"
        f"<span class='pill ok'>match {r['match']:.0f}%</span> "
        f"<span class='pill warn'>avg {r['avg_rating']:.2f} ({r['n_ratings']:,} ratings)</span>"
        f"<p style='margin-top:.5rem'>Because you rated <b>{r['because_you_liked']}</b></p></div>", unsafe_allow_html=True)


def page_recommender():
    page_header("movie", "Movie Recommender")
    explain('This uses <b>collaborative filtering</b>: people who rated the same movies like you also rated others, and those are suggested. Rate a few movies you know, then check the <b>How good is it?</b> tab for an honest test against simply recommending popular movies.')
    st.markdown("Item-based collaborative filtering on **MovieLens 1M** (`wesm/pydata-book`). Tell it which movies you know and how "
                "you rated them; it finds movies that people with a similar taste rated alike. The first start downloads about 24 MB.")
    if st.button("Start the recommender", type="primary", icon=":material/play_arrow:") or "rec_cat" in st.session_state:
        if "rec_cat" not in st.session_state:
            try:
                with st.spinner("Loading ratings and building the similarity model..."):
                    st.session_state["rec_cat"] = call("GET", "/api/recommender/catalog", lambda: {"movies": recommender.catalog()})["movies"]
            except ApiError as e:
                show_error(e)
                return
    else:
        return
    cat = pd.DataFrame(st.session_state["rec_cat"])
    t_rec, t_eval = st.tabs(["Get recommendations", "How good is it?"])
    with t_rec:
        titles = cat["title"].tolist()
        picked = st.multiselect("Movies you have seen (type to search)", titles, max_selections=15,
                                help=f"{len(titles):,} movies with at least {recommender.MIN_RATINGS} ratings")
        ratings = {}
        if picked:
            st.caption("How did you like them? 5 = loved it, 1 = hated it. Ratings of 3 are neutral and do not influence the result.")
            cols = st.columns(3)
            for i, t in enumerate(picked):
                ratings[t] = cols[i % 3].select_slider(t, options=[1, 2, 3, 4, 5], value=5, key=f"rate_{t}")
        genres_all = sorted({g for gs in cat["genres"] for g in gs.split("|")})
        f1, f2 = st.columns(2)
        genres = f1.multiselect("Only these genres (movie must match all)", genres_all)
        yr = f2.slider("Release year", 1919, 2000, (1919, 2000))
        f3, f4 = st.columns(2)
        n = f3.slider("How many recommendations", 3, 30, 9)
        min_n = f4.slider("Minimum number of ratings", recommender.MIN_RATINGS, 1500, recommender.MIN_RATINGS, 50,
                          help="Higher = only well-known movies")
        if st.button("Recommend", type="primary", icon=":material/auto_awesome:", disabled=not picked):
            body = dict(liked=[{"title": t, "rating": float(r)} for t, r in ratings.items()], n=n, genres=genres or None,
                        min_ratings=min_n, year_from=yr[0], year_to=yr[1])
            try:
                with st.spinner("Finding movies you may like..."):
                    st.session_state["rec_res"] = call("POST", "/api/recommender/recommend", lambda: recommender.recommend(**body), json=body)
            except ApiError as e:
                st.session_state.pop("rec_res", None)
                show_error(e)
        if not picked:
            st.info("Pick at least one movie to get started.")
        res = st.session_state.get("rec_res")
        if res:
            if not res["recommendations"]:
                st.warning(res["note"])
            else:
                st.success(f"{len(res['recommendations'])} recommendations from {res['candidates']:,} candidate movies, based on {res['n_seeds']} rated movie(s).")
                rc = st.columns(3)
                for i, r in enumerate(res["recommendations"]):
                    with rc[i % 3]:
                        _rec_card(r, i + 1)
                table = pd.DataFrame(res["recommendations"])
                nice_bar(table.set_index("title")["match"], fmt=".0f", horizontal=True)
                explain("<b>Match</b> compares each suggestion with the best one (100). Higher means more people who liked your movies also rated it highly.")
                csv_button("Download recommendations (CSV)", table, "recommendations.csv", "dl_rec")
    with t_eval:
        st.markdown("A fair test: for random real users, **hide one movie they liked** (rated 4-5), recommend from their other likes, "
                    "and check whether the hidden movie shows up in the top *k*. Compared against just recommending the most popular movies.")
        e1, e2 = st.columns(2)
        nu = e1.slider("Users to test", 50, 1000, 300, 50)
        k = e2.slider("Top k", 5, 30, 10)
        ec1, ec2, _ = st.columns([2, 2, 3])
        run_eval = ec1.button("Run offline evaluation", icon=":material/fact_check:")
        if ec2.button("Load saved demo results", icon=":material/inventory_2:", key="rec_demo_btn",
                      help="Instantly show an evaluation computed in advance (300 users, top 10)."):
            d = load_demo("recommender_eval.json")
            if d:
                st.session_state["rec_eval"], st.session_state["rec_demo"] = d["result"], True
        if run_eval:
            try:
                with st.spinner("Evaluating..."):
                    st.session_state["rec_eval"] = call("GET", "/api/recommender/evaluate", lambda: recommender.evaluate(nu, k, 42),
                                                        params={"n_users": nu, "k": k})
                    st.session_state["rec_demo"] = False
            except ApiError as e:
                show_error(e)
        ev = st.session_state.get("rec_eval")
        if ev:
            demo_note("rec_demo")
            m = st.columns(3)
            m[0].metric("Recommender hit rate", f"{ev['hit_rate']:.1%}")
            m[1].metric("Popularity baseline", f"{ev['popularity_baseline_hit_rate']:.1%}")
            m[2].metric("Improvement", f"{ev['lift']}x")
            nice_bar(pd.Series([ev["hit_rate"], ev["popularity_baseline_hit_rate"]], index=["Recommender", "Popular movies"]), fmt=".1%")
            st.caption(ev["explanation"])
            json_button("Download evaluation (JSON)", ev, "recommender_evaluation.json", "dl_rec_eval")


# ------------------------------------------------------------------ Module 7
def page_automl():
    page_header("model_training", "CSV AutoML Lab")
    explain('The app reads your CSV, decides whether the target is a category (classification) or a number (regression), trains several models and ranks them on rows they did not see. It also shows which columns mattered most.')
    st.markdown("Upload **your own CSV** (up to 10 MB), choose the column to predict, and five models are trained and compared on a "
                "hold-out split. The task (classification or regression) is detected automatically.")
    up = st.file_uploader("Upload a CSV file", type=["csv"], key="automl_up")
    ab1, ab2, _ = st.columns([2, 2, 3])
    if ab1.button("No file handy? Use the Titanic CSV", icon=":material/dataset:"):
        try:
            st.session_state["automl_sample"] = benchmark._ensure(*benchmark.TITANIC).read_bytes()
        except benchmark.DatasetUnavailable as e:
            st.warning(str(e))
    if ab2.button("Load saved demo results", icon=":material/inventory_2:", key="automl_demo_btn",
                  help="Use the Titanic CSV and instantly show a comparison computed in advance (target Survived)."):
        d = load_demo("automl_titanic.json")
        if d:
            try:
                st.session_state["automl_sample"] = benchmark._ensure(*benchmark.TITANIC).read_bytes()
                st.session_state["automl_res"], st.session_state["automl_demo"] = d["result"], True
            except benchmark.DatasetUnavailable as e:
                st.warning(str(e))
    if up:
        name, data = up.name, up.getvalue()
        st.session_state.pop("automl_sample", None)
    elif "automl_sample" in st.session_state:
        name, data = "titanic.csv", st.session_state["automl_sample"]
    else:
        st.info("Upload a CSV to begin. Nothing is trained until you press the button.")
        return
    if len(data) > 10 * 1024 * 1024:
        st.error("File is too large (max 10 MB).")
        return
    files = {"file": (name, data, "text/csv")}
    try:
        prof = call("POST", "/api/automl/profile", lambda: automl.profile(automl.read_csv(data)), files=files)
    except ApiError as e:
        show_error(e)
        return
    m = st.columns(3)
    m[0].metric("Rows", f"{prof['rows']:,}"); m[1].metric("Columns", prof["columns"]); m[2].metric("Missing cells", f"{prof['missing_cells']:,}")
    with st.expander("Column overview", expanded=False):
        st.dataframe(df(prof["schema"]).drop(columns=["task_if_target"]), hide_index=True, width="stretch")
    cols = [c["column"] for c in prof["schema"]]
    tasks = {c["column"]: c["task_if_target"] for c in prof["schema"]}
    s1, s2, s3 = st.columns([2, 1, 1])
    target = s1.selectbox("Column to predict (target)", cols, index=cols.index("Survived") if name == "titanic.csv" and "Survived" in cols else len(cols) - 1)
    test_size = s2.slider("Test share", 0.1, 0.5, 0.2, 0.05)
    seed = s3.number_input("Random seed", 0, 9999, 42)
    st.caption(f"Detected task: **{tasks[target]}**" + (" (few distinct values / text)" if tasks[target] == "classification" else " (continuous numbers)"))
    if st.button("Train and compare models", type="primary", icon=":material/rocket_launch:"):
        form = {"target": target, "test_size": str(test_size), "seed": str(int(seed))}
        try:
            with st.spinner("Training five models..."):
                st.session_state["automl_res"] = call("POST", "/api/automl/run",
                                                     lambda: automl.run_automl(automl.read_csv(data), target, test_size, int(seed)),
                                                     files=files, data=form)
            st.session_state["automl_demo"] = False
        except ApiError as e:
            st.session_state.pop("automl_res", None)
            show_error(e)
    res = st.session_state.get("automl_res")
    if not res or res["target"] not in cols:
        return
    board = df(res["leaderboard"])
    pm = res["primary_metric"]
    good = board[board["model"] == res["best_model"]].iloc[0]
    st.success(automl.summarize(res))
    demo_note("automl_demo")
    k1, k2, k3 = st.columns(3)
    k1.metric("Best model", res["best_model"])
    k2.metric(pm, f"{good[pm]:.3f}")
    k3.metric("Test rows", f"{res['split']['test']:,}")
    section("Leaderboard")
    st.dataframe(board, hide_index=True, width="stretch")
    nice_bar(board.dropna(subset=[pm]).set_index("model")[pm], fmt=".3f")
    explain("Every model is trained on the same rows and scored on rows it has never seen. The tallest bar is the best model for your data.")
    a1, a2, _ = st.columns([2, 2, 3])
    with a1:
        csv_button("Download leaderboard (CSV)", board, "automl_leaderboard.csv", "dl_automl")
    with a2:
        json_button("Download full result (JSON)", res, "automl_result.json", "dl_automl_json")
    section("What mattered most", "Permutation importance on the test rows for the best model: how much the score drops when a column is shuffled.")
    imp = df(res["importance"])
    nice_bar(imp.set_index("feature")["importance"], fmt=".3f", horizontal=True)
    if res["dropped_columns"]:
        with st.expander(f"Ignored columns ({len(res['dropped_columns'])})"):
            st.dataframe(df(res["dropped_columns"]), hide_index=True, width="stretch")


# ------------------------------------------------------------------ Module 8
SAMPLE_DIR = Path(__file__).resolve().parents[1] / "n8n"
SAMPLE_FILES = [("Titanic CSV", "samples/titanic.csv"), ("Results JSON", "samples/automl-results.json"), ("Project notes TXT", "samples/project-notes.txt")]


def _escape_md(text: str) -> str:
    for ch in "\\*_#`$<>~":
        text = text.replace(ch, "\\" + ch)
    return text


def _pipeline(res: dict | None = None):
    """The n8n workflow as a diagram. After a run, the steps that were used are highlighted."""
    def st_(used):
        return "" if res is None else (" on" if used else " skip")
    ml = bool(res and res.get("ml"))
    gem = bool(res and res.get("written_by") == "Gemini")
    steps = [("Upload form", "file + language", True), ("Profile data", "rows, columns, gaps, stats", True),
             ("Train models?", "optional: AutoML engine", ml), ("Use Gemini?", "optional: natural wording", gem),
             ("Pick summary", "Gemini or built-in", True), ("Show result", "summary + downloads", True)]
    html = '<div class="flow">' + '<span class="farr">&rarr;</span>'.join(
        f'<div class="fnode{st_(u)}">{n}<small>{d}</small></div>' for n, d, u in steps) + "</div>"
    st.markdown(html, unsafe_allow_html=True)


def page_summarizer():
    page_header("insights", "File Summarizer (n8n workflow)")
    explain("Drop in a <b>CSV, JSON or TXT</b> file and get a short written summary: size, empty cells, duplicates and the most notable values. "
            "For tables you can also train models on one column. The steps are the same as in the n8n workflow shown at the bottom of this page.")
    up = st.file_uploader("Upload a CSV, JSON or TXT file (up to 10 MB)", type=["csv", "json", "txt"], key="sum_up")
    sc = st.columns([1, 1, 1, 2])
    for i, (label, rel) in enumerate(SAMPLE_FILES):
        if sc[i].button(f"Try: {label}", key=f"sum_s{i}", icon=":material/description:"):
            try:
                st.session_state["sum_sample"] = (Path(rel).name, (SAMPLE_DIR / rel).read_bytes())
            except OSError:
                st.warning("The sample files are not available in this deployment.")
    if up:
        name, data = up.name, up.getvalue()
    elif "sum_sample" in st.session_state:
        name, data = st.session_state["sum_sample"]
    else:
        st.info("Upload a file or try one of the samples. Nothing is analysed until you press Summarize.")
        _summarizer_about(None)
        return
    if len(data) > 10 * 1024 * 1024:
        st.error("File is too large (max 10 MB).")
        return
    lang = st.radio("Summary language", ["English", "한국어"], horizontal=True, key="sum_lang")
    key = (name, len(data), lang)

    def run(target: str = ""):
        try:
            with st.spinner("Reading the file..." if not target else "Training models..."):
                st.session_state["sum_res"] = call("POST", "/api/summarize",
                                                   lambda: summarizer.summarize_file(data, name, lang, target or None),
                                                   files={"file": (name, data)}, data={"language": lang, "target": target})
            st.session_state["sum_key"] = key
        except ApiError as e:
            st.session_state.pop("sum_res", None)
            show_error(e)

    if st.button("Summarize", type="primary", icon=":material/summarize:"):
        run()
    res = st.session_state.get("sum_res") if st.session_state.get("sum_key") == key else None
    if res:
        with st.container(border=True):
            st.markdown("\n\n".join(_escape_md(x) for x in res["summary"].split("\n") if x.strip()))
        st.caption(f"Written by: {res['written_by']}")
        p = res["profile"]
        if res["kind"] == "txt":
            m = st.columns(4)
            m[0].metric("Words", f"{p['words']:,}"); m[1].metric("Lines", f"{p['lines']:,}")
            m[2].metric("Sentences", f"{p['sentences']:,}"); m[3].metric("Characters", f"{p['characters']:,}")
            if p["top_words"]:
                section("Most frequent words")
                nice_bar(pd.Series({w["word"]: w["count"] for w in p["top_words"]}), fmt=",.0f", horizontal=True)
        else:
            m = st.columns(4)
            m[0].metric("Rows", f"{p['rows']:,}"); m[1].metric("Columns", len(p["columns"]))
            m[2].metric("Empty cells", f"{p['empty_cells']:,}"); m[3].metric("Duplicate rows", f"{p['duplicate_rows']:,}")
            section("Column overview")
            rows = [{"column": c["column"], "type": c["type"], "empty": c["missing"], "unique": c["unique"],
                     "min": c.get("min"), "median": c.get("median"), "mean": None if "mean" not in c else round(c["mean"], 3), "max": c.get("max"),
                     "most common": ", ".join(f"{t['value']} ({t['count']})" for t in c.get("top", []))} for c in p["columns"]]
            st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
            if res.get("ml"):
                section("Model comparison", f"Predicting “{res['ml']['target']}” with five models on a hold-out split.")
                board = df(res["ml"]["leaderboard"])
                pm = res["ml"]["primary_metric"]
                nice_bar(board.dropna(subset=[pm]).set_index("model")[pm], fmt=".3f")
            else:
                section("Add model training", "Pick a column to predict and the five AutoML models will be trained and compared.")
                t1, t2 = st.columns([2, 1])
                target = t1.selectbox("Column to predict", ["(none)", *res["column_names"]], key="sum_target")
                if t2.button("Train models on this column", icon=":material/rocket_launch:", disabled=target == "(none)"):
                    run(target)
                    st.rerun()
        d1, d2, _ = st.columns([2, 2, 3])
        with d1:
            st.download_button("Download summary (TXT)", res["summary"].encode("utf-8"), "summary.txt", "text/plain", key="dl_sum_txt",
                               icon=":material/download:")
        with d2:
            json_button("Download full result (JSON)", res, "summary_result.json", "dl_sum_json")
    _summarizer_about(res)


def _summarizer_about(res: dict | None):
    section("How it is built", "Built on an n8n workflow")
    explain("This module follows the structure of an <b>n8n</b> workflow: upload form &rarr; profile the data &rarr; optional model training "
            "&rarr; optional Gemini wording &rarr; summary. The website runs the same steps in Python, so it works without n8n; "
            "the workflow file lets anyone run the identical pipeline as an automation in their own n8n.")
    _pipeline(res)
    wf = SAMPLE_DIR / "summarize-data-file.json"
    try:
        st.download_button("Download the n8n workflow (JSON)", wf.read_bytes(), "summarize-data-file.json", "application/json",
                           key="dl_n8n_wf", icon=":material/account_tree:")
    except OSError:
        st.caption("The workflow file is not part of this deployment.")
    with st.expander("How to run the n8n workflow"):
        st.markdown("1. Install and start n8n: `npm install -g n8n`, then `n8n start`.\n"
                    "2. Open http://localhost:5678 → Workflows → **Import from file** → choose the downloaded JSON.\n"
                    "3. Click **Publish**, open the **Upload form** node and copy its *Production URL*.\n"
                    "4. Open that link, upload a CSV, JSON or TXT file and press **Summarize**.\n\n"
                    "Optional form fields: a target column plus this project's backend URL (to train models) and a Gemini key (for natural wording).")


{OVERVIEW: page_overview, "1. Gemini Auto-Reply Webhook": page_autoreply, "2. Titanic ML Benchmark & EDA": page_titanic,
 "3. ResNet-18 Image Classification": page_classify, "4. YOLOv8 Object Detection": page_yolo,
 "5. RAG Document Q&A": page_rag, "6. Movie Recommender": page_recommender, "7. CSV AutoML Lab": page_automl,
 "8. File Summarizer (n8n)": page_summarizer}[module]()

st.markdown('<div class="app-footer">Big Data Term Project · Streamlit · FastAPI · scikit-learn · PyTorch · Gemini</div>',
            unsafe_allow_html=True)
