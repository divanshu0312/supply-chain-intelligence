"""
MSIL Supply Chain Intelligence — Executive Dashboard
Streamlit ≥ 1.28 required (uses st.container(border=True))

Design: light professional theme, MSIL navy #002060 + red #E31837
Audience: MSIL senior management — no data-science knowledge assumed
"""

import streamlit as st
import streamlit.components.v1 as components
import pandas as pd
import plotly.graph_objects as go
import json, os, glob, sys, re, html, time
from datetime import datetime, timedelta
from urllib.parse import quote

ROOT = os.environ.get(
    "MSIL_ROOT",
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)
sys.path.insert(0, f"{ROOT}/04_Scripts/scripts")
from env_loader import load_project_env
load_project_env(ROOT)
from live_data_manager import (
    cache_is_fresh,
    get_live_bundle,
    refresh_live_data,
    selected_event_to_form,
    today_display,
    today_key,
)
from update_job_manager import (
    latest_report,
    latest_report_is_current,
    log_tail,
    read_update_status,
    seconds_label,
    start_update_job,
)

# ─── MUST be first Streamlit call ────────────────────────────────────────────
st.set_page_config(
    page_title="Supply Chain Intelligence · Maruti Suzuki",
    page_icon="🏭",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ═══════════════════════════════════════════════════════════════════════════
# LIGHT PROFESSIONAL THEME  (MSIL navy + red)
# ═══════════════════════════════════════════════════════════════════════════
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700;800;900&family=IBM+Plex+Mono:wght@400;600&display=swap');

:root {
  color-scheme: light;
  --navy:   #001A40;
  --navy2:  #002060;
  --blue:   #0057A8;
  --blue2:  #1D6FC4;
  --red:    #E31837;
  --red2:   #C0122D;
  --bg:     #F0F3F8;
  --panel:  #FFFFFF;
  --txt:    #0A1628;
  --muted:  #5A6A7E;
  --dim:    #607085;
  --bdr:    #D8E2EE;
  --bdr2:   #B8C8DC;
  --green:  #0F7F3B;
  --green2: #198F47;
  --orange: #C05000;
  --yellow: #946500;
  --amber:  #E08000;
  --shadow: 0 1px 6px rgba(0,26,64,0.10), 0 4px 16px rgba(0,26,64,0.06);
  --shadow2:0 2px 12px rgba(0,26,64,0.14);
}

/* ── Main layout ── */
html, body,
[data-testid="stAppViewContainer"],
[data-testid="stMain"] {
  color-scheme: light !important;
  background: var(--bg) !important;
  font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif !important;
  color: var(--txt) !important;
}
.main .block-container {
  padding-top: 0 !important;
  max-width: 1400px !important;
  padding-bottom: 2rem !important;
  padding-left: 1.5rem !important;
  padding-right: 1.5rem !important;
}
[data-testid="stMainBlockContainer"] {
  padding-top: 0.75rem !important;
}
[data-testid="stElementContainer"]:has(iframe[height="0"]) {
  display: none !important;
}

/* ── Sidebar: deep navy ── */
[data-testid="stSidebar"] {
  background: var(--navy) !important;
  border-right: 3px solid #E31837 !important;
}
[data-testid="stSidebar"] * { color: rgba(255,255,255,0.92) !important; }

/* ── Sidebar radio nav — modern Streamlit selectors ── */
/* Hide the radio circles (we want pill-style nav, not radio dots) */
[data-testid="stSidebar"] [data-testid="stRadio"] [data-baseweb="radio"] > div:first-child,
[data-testid="stSidebar"] .stRadio [data-baseweb="radio"] > div:first-child {
  display: none !important;
}
/* Nav item label — shared base style */
[data-testid="stSidebar"] [data-testid="stRadio"] label,
[data-testid="stSidebar"] .stRadio label {
  display: flex !important;
  align-items: center !important;
  color: rgba(255,255,255,0.76) !important;
  font-size: 0.84rem !important;
  font-weight: 600 !important;
  padding: 8px 12px !important;
  border-radius: 6px !important;
  letter-spacing: 0.2px !important;
  cursor: pointer !important;
  margin-bottom: 2px !important;
  transition: background 0.15s, color 0.15s !important;
}
[data-testid="stSidebar"] [data-testid="stRadio"] label p,
[data-testid="stSidebar"] .stRadio label p,
[data-testid="stSidebar"] [data-testid="stRadio"] label span,
[data-testid="stSidebar"] .stRadio label span {
  color: inherit !important;
  font-size: inherit !important;
  font-weight: inherit !important;
}
/* Hover */
[data-testid="stSidebar"] [data-testid="stRadio"] label:hover,
[data-testid="stSidebar"] .stRadio label:hover {
  color: #FFFFFF !important;
  background: rgba(255,255,255,0.10) !important;
}
/* Selected item */
[data-testid="stSidebar"] [data-testid="stRadio"] [aria-checked="true"] label,
[data-testid="stSidebar"] .stRadio [aria-checked="true"] label,
[data-testid="stSidebar"] [data-testid="stRadio"] label[data-checked="true"],
[data-testid="stSidebar"] [data-baseweb="radio"][aria-checked="true"] label {
  color: #FFFFFF !important;
  background: rgba(0,87,168,0.45) !important;
  border-left: 3px solid #E31837 !important;
  padding-left: 9px !important;
}
[data-testid="stSidebar"] hr { border-color: rgba(255,255,255,0.14) !important; }
[data-testid="stSidebar"] [data-testid="stCaptionContainer"] p {
  color: rgba(255,255,255,0.62) !important;
}

/* ── Keep the native sidebar controls usable. Streamlit remembers collapsed
   state, so the reopen control must stay visible. ── */
[data-testid="stSidebarCollapseButton"],
[data-testid="stSidebar"] button[kind="header"],
button[aria-label="Close sidebar"],
button[title="Close sidebar"] {
  display: flex !important;
  visibility: visible !important;
}
[data-testid="stSidebarCollapsedControl"],
[data-testid="collapsedControl"] {
  display: flex !important;
  visibility: visible !important;
  position: fixed !important;
  top: 74px !important;
  left: 10px !important;
  z-index: 999999 !important;
  background: #FFFFFF !important;
  border: 1px solid var(--red) !important;
  border-radius: 6px !important;
  box-shadow: 0 6px 18px rgba(0,0,0,0.25) !important;
}
[data-testid="stSidebarCollapsedControl"] *,
[data-testid="collapsedControl"] * {
  color: var(--navy) !important;
}

/* ── Containers → Bloomberg-style white panels ── */
[data-testid="stVerticalBlockBorderWrapper"] {
  background: var(--panel) !important;
  border: 1px solid var(--bdr) !important;
  border-radius: 6px !important;
  box-shadow: var(--shadow) !important;
  padding: 0 !important;
}

/* ── Typography ── */
h1 { color: var(--navy) !important; font-weight: 900 !important; font-size: 1.6rem !important;
     letter-spacing: 0 !important; margin-bottom: 0.15rem !important; }
h2, h3 { color: var(--navy) !important; font-weight: 800 !important; }
p, span, div { color: var(--txt) !important; }
.msil-topbar, .msil-topbar div, .msil-topbar span {
  color: #FFFFFF !important;
}
.msil-topbar-sub {
  color: rgba(255,255,255,0.84) !important;
}
.stCaption, [data-testid="stCaptionContainer"] p {
  color: var(--dim) !important; font-size: 0.79rem !important;
}

/* ── Inputs: tight, professional ── */
[data-testid="stTextArea"] textarea,
[data-testid="stTextInput"] input {
  background: #F8FAFD !important;
  border: 1px solid var(--bdr2) !important;
  color: var(--txt) !important;
  border-radius: 5px !important;
  font-size: 0.90rem !important;
  transition: border-color 0.15s !important;
}
[data-testid="stTextArea"] textarea:focus,
[data-testid="stTextInput"] input:focus {
  border-color: var(--blue) !important;
  background: #FFFFFF !important;
  box-shadow: 0 0 0 2px rgba(0,87,168,0.15) !important;
}
[data-testid="stSelectbox"] > div > div {
  background: #F8FAFD !important;
  border: 1px solid var(--bdr2) !important;
  border-radius: 5px !important;
  color: var(--txt) !important;
}
[data-testid="stSidebar"] [data-testid="stSelectbox"] > div > div,
[data-testid="stSidebar"] [data-testid="stSelectbox"] [data-baseweb="select"] {
  background: #FFFFFF !important;
  border: 1px solid rgba(216,226,238,0.95) !important;
  color: var(--txt) !important;
}
[data-testid="stSidebar"] [data-testid="stSelectbox"] *,
[data-testid="stSidebar"] [data-testid="stSelectbox"] p,
[data-testid="stSidebar"] [data-testid="stSelectbox"] span {
  color: var(--txt) !important;
}
[data-testid="stSidebar"] [data-testid="stSelectbox"] svg {
  fill: var(--txt) !important;
}

/* ── Selectbox dropdown popovers.
   BaseWeb renders option menus in a portal outside the selectbox itself, so
   we style listbox/menu surfaces globally to avoid dark text on dark panels. ── */
[data-baseweb="popover"] [role="listbox"],
[data-baseweb="popover"] [role="menu"],
[data-baseweb="menu"],
ul[role="listbox"] {
  background: #FFFFFF !important;
  border: 1px solid var(--bdr2) !important;
  box-shadow: var(--shadow2) !important;
}
[data-baseweb="popover"] [role="option"],
[data-baseweb="popover"] [role="menuitem"],
[data-baseweb="menu"] li,
ul[role="listbox"] li {
  background: #FFFFFF !important;
  color: var(--txt) !important;
}
[data-baseweb="popover"] [role="option"] *,
[data-baseweb="popover"] [role="menuitem"] *,
[data-baseweb="menu"] li *,
ul[role="listbox"] li * {
  color: var(--txt) !important;
}
[data-baseweb="popover"] [role="option"]:hover,
[data-baseweb="popover"] [role="option"][aria-selected="true"],
[data-baseweb="popover"] [role="menuitem"]:hover,
[data-baseweb="menu"] li:hover,
ul[role="listbox"] li:hover {
  background: #EBF3FF !important;
}
label, [data-testid="stWidgetLabel"] p {
  color: var(--muted) !important;
  font-size: 0.69rem !important;
  font-weight: 700 !important;
  text-transform: uppercase !important;
  letter-spacing: 0.8px !important;
}

/* ── Dataframe/table fallback light styling ── */
[data-testid="stDataFrame"],
[data-testid="stDataFrame"] div,
[data-testid="stTable"],
[data-testid="stTable"] * {
  color-scheme: light !important;
}
[data-testid="stDataFrame"] {
  background: #FFFFFF !important;
  border: 1px solid var(--bdr) !important;
  border-radius: 6px !important;
}
.wrapped-table {
  width: 100%;
  border-collapse: collapse;
  table-layout: fixed;
  background: #FFFFFF;
  border: 1px solid var(--bdr);
  border-radius: 6px;
  overflow: hidden;
  box-shadow: var(--shadow);
  margin: 0.5rem 0 1rem;
}
.wrapped-table th {
  background: #EDF3FA;
  color: var(--navy) !important;
  border: 1px solid var(--bdr);
  padding: 10px 12px;
  text-align: left;
  font-size: 0.78rem;
  font-weight: 800;
  vertical-align: top;
}
.wrapped-table td {
  background: #FFFFFF;
  color: var(--txt) !important;
  border: 1px solid var(--bdr);
  padding: 10px 12px;
  text-align: left;
  font-size: 0.80rem;
  line-height: 1.45;
  vertical-align: top;
  white-space: normal;
  overflow-wrap: anywhere;
  word-break: normal;
}
.wrapped-table tr:nth-child(even) td {
  background: #F8FAFD;
}
.msil-topbar,
.msil-topbar *,
.msil-topbar div,
.msil-topbar span {
  color: #FFFFFF !important;
}
.msil-topbar .msil-topbar-sub {
  color: rgba(255,255,255,0.82) !important;
}

/* ── Slider: MSIL red ── */
[data-testid="stSlider"] > div > div > div { background: var(--red) !important; }
[data-testid="stSlider"] > div > div > div > div { background: var(--red) !important; }

/* ── Buttons: force light theme even when OS/browser is dark ── */
/* Keep text readable for every Streamlit button. */
[data-testid="stButton"] button,
.stButton button,
button[data-testid^="stBaseButton"],
button[kind="primary"],
button[kind="secondary"],
button[kind="tertiary"],
[data-testid="stDownloadButton"] button,
[data-testid="stLinkButton"] a {
  background: #FFFFFF !important;
  border: 1px solid var(--bdr2) !important;
  border-bottom: 2px solid var(--red) !important;
  color: var(--navy) !important;
  font-weight: 800 !important;
  font-size: 0.88rem !important;
  border-radius: 5px !important;
  padding: 0.65rem 2rem !important;
  transition: all 0.18s !important;
  letter-spacing: 0.6px !important;
  text-transform: uppercase !important;
  box-shadow: var(--shadow) !important;
}
[data-testid="stButton"] button *,
.stButton button *,
button[data-testid^="stBaseButton"] *,
button[kind="primary"] *,
button[kind="secondary"] *,
button[kind="tertiary"] *,
[data-testid="stDownloadButton"] button *,
[data-testid="stLinkButton"] a *,
[data-testid="stButton"] button p,
.stButton button p,
[data-testid="stDownloadButton"] button p,
[data-testid="stPopover"] button p,
button[data-testid^="stBaseButton"] p,
button[kind="primary"] p,
button[kind="secondary"] p,
button[kind="tertiary"] p {
  color: var(--navy) !important;
  opacity: 1 !important;
}
[data-testid="stButton"] button:hover,
.stButton button:hover,
button[data-testid^="stBaseButton"]:hover,
button[kind="primary"]:hover,
button[kind="secondary"]:hover,
button[kind="tertiary"]:hover,
[data-testid="stDownloadButton"] button:hover,
[data-testid="stPopover"] button:hover,
[data-testid="stLinkButton"] a:hover {
  background: #EBF3FF !important;
  border-bottom-color: #FF2050 !important;
  box-shadow: var(--shadow2) !important;
  transform: translateY(-1px) !important;
  color: var(--navy) !important;
}
[data-testid="stButton"] button:disabled,
.stButton button:disabled,
button[data-testid^="stBaseButton"]:disabled,
button[kind="primary"]:disabled,
button[kind="secondary"]:disabled,
button[kind="tertiary"]:disabled,
[data-testid="stDownloadButton"] button:disabled {
  background: #E8EEF6 !important;
  border-color: #C8D6E6 !important;
  color: #40516A !important;
  opacity: 1 !important;
  cursor: not-allowed !important;
}
[data-testid="stButton"] button:disabled *,
.stButton button:disabled *,
button[data-testid^="stBaseButton"]:disabled *,
button[kind="primary"]:disabled *,
button[kind="secondary"]:disabled *,
button[kind="tertiary"]:disabled *,
[data-testid="stDownloadButton"] button:disabled * {
  color: #40516A !important;
  opacity: 1 !important;
}
/* Compact helper buttons like '?' need enough contrast even when Streamlit marks them secondary. */
[data-testid="stButton"] button[title],
.stButton button[title],
button[data-testid^="stBaseButton"][title],
button[kind][title] {
  min-width: 34px !important;
  min-height: 34px !important;
  padding: 0.45rem 0.7rem !important;
  background: #FFFFFF !important;
  color: var(--navy) !important;
}
[data-testid="stPopover"] button {
  width: 38px !important;
  height: 38px !important;
  min-width: 38px !important;
  padding: 0 !important;
  border: 1px solid var(--bdr2) !important;
  border-bottom: 2px solid var(--red) !important;
  border-radius: 999px !important;
  background: #FFFFFF !important;
  color: var(--navy) !important;
  box-shadow: var(--shadow) !important;
  font-weight: 900 !important;
  font-size: 1.05rem !important;
  line-height: 1 !important;
  letter-spacing: 0 !important;
  text-transform: none !important;
}
[data-testid="stPopover"] button * {
  color: var(--navy) !important;
  opacity: 1 !important;
  letter-spacing: 0 !important;
  text-transform: none !important;
}
[data-testid="stPopover"] button svg {
  display: none !important;
}
div[data-baseweb="popover"],
div[data-baseweb="popover"] > div,
div[data-testid="stPopoverContent"],
div[data-testid="stPopoverBody"],
div[role="dialog"] {
  background: #FFFFFF !important;
  color: var(--ink) !important;
  border: 1px solid var(--bdr2) !important;
  border-radius: 8px !important;
  box-shadow: var(--shadow2) !important;
  max-width: min(560px, 92vw) !important;
  min-width: 260px !important;
  width: auto !important;
  overflow-wrap: anywhere !important;
  word-break: normal !important;
  white-space: normal !important;
}
div[data-baseweb="popover"] *,
div[data-testid="stPopoverContent"] *,
div[data-testid="stPopoverBody"] *,
div[role="dialog"] * {
  color: var(--ink) !important;
  background-color: transparent !important;
  opacity: 1 !important;
  white-space: normal !important;
}
div[data-baseweb="popover"] [data-testid="stMarkdownContainer"],
div[data-testid="stPopoverContent"] [data-testid="stMarkdownContainer"],
div[data-testid="stPopoverBody"] [data-testid="stMarkdownContainer"] {
  background: #FFFFFF !important;
  color: var(--ink) !important;
  padding: 0.25rem 0.35rem !important;
}
.msil-info-dot {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  margin-top: 4px;
  border: 1px solid var(--bdr2);
  border-bottom: 2px solid var(--red);
  border-radius: 999px;
  background: #FFFFFF;
  color: var(--navy) !important;
  box-shadow: var(--shadow);
  font-size: 0.92rem;
  font-weight: 900;
  font-family: Georgia, serif;
  cursor: help;
  user-select: none;
}
.msil-info-dot:hover {
  background: #EBF3FF;
  border-bottom-color: #FF2050;
  box-shadow: var(--shadow2);
}

/* ── Streamlit/BaseWeb overlays: force light theme for hover help, menus, popovers ── */
[data-baseweb="tooltip"],
[data-baseweb="tooltip"] *,
[role="tooltip"],
[role="tooltip"] *,
div[data-testid="stTooltipHoverTarget"] + div,
div[data-testid="stTooltipHoverTarget"] + div *,
div[data-baseweb="popover"],
div[data-baseweb="popover"] *,
div[data-baseweb="menu"],
div[data-baseweb="menu"] *,
ul[role="listbox"],
ul[role="listbox"] *,
div[role="listbox"],
div[role="listbox"] * {
  color-scheme: light !important;
}
[data-baseweb="tooltip"],
[role="tooltip"],
div[data-testid="stTooltipHoverTarget"] + div {
  background: #FFFFFF !important;
  color: var(--txt) !important;
  border: 1px solid var(--bdr2) !important;
  border-radius: 6px !important;
  box-shadow: 0 8px 24px rgba(0,26,64,0.18) !important;
}
[data-baseweb="tooltip"] *,
[role="tooltip"] *,
div[data-testid="stTooltipHoverTarget"] + div * {
  background: transparent !important;
  color: var(--txt) !important;
  opacity: 1 !important;
}
div[data-baseweb="popover"],
div[data-baseweb="menu"],
ul[role="listbox"],
div[role="listbox"] {
  background: #FFFFFF !important;
  color: var(--txt) !important;
  border: 1px solid var(--bdr2) !important;
  box-shadow: 0 10px 28px rgba(0,26,64,0.16) !important;
}
div[data-baseweb="popover"] *,
div[data-baseweb="menu"] *,
ul[role="listbox"] *,
div[role="listbox"] * {
  color: var(--txt) !important;
  opacity: 1 !important;
}

/* ── Metrics ── */
[data-testid="stMetric"] {
  background: var(--panel) !important;
  border: 1px solid var(--bdr) !important;
  border-radius: 6px !important;
  padding: 0.9rem 1rem !important;
  box-shadow: var(--shadow) !important;
}
[data-testid="stMetricValue"]  { color: var(--txt) !important; font-size: 1.35rem !important; font-weight: 800 !important; font-family: 'IBM Plex Mono', monospace !important; }
[data-testid="stMetricLabel"]  { color: var(--muted) !important; font-size: 0.70rem !important; text-transform: uppercase !important; font-weight: 700 !important; }

/* ── Dataframes ── */
[data-testid="stDataFrame"] {
  background: var(--panel) !important;
  border: 1px solid var(--bdr) !important;
  border-radius: 5px !important;
}

/* ── Alert boxes ── */
[data-testid="stInfo"]    { background: #EBF3FF !important; border-left: 4px solid var(--blue) !important; color: #0A1E3C !important; border-radius: 0 5px 5px 0 !important; }
[data-testid="stSuccess"] { background: #E8F7EF !important; border-left: 4px solid var(--green) !important; color: #072B17 !important; border-radius: 0 5px 5px 0 !important; }
[data-testid="stWarning"] { background: #FFF3E0 !important; border-left: 4px solid var(--amber) !important; color: #5C2C00 !important; border-radius: 0 5px 5px 0 !important; }
[data-testid="stError"]   { background: #FFF0F2 !important; border-left: 4px solid var(--red) !important; border-radius: 0 5px 5px 0 !important; }
[data-testid="stInfo"] *,[data-testid="stSuccess"] *,[data-testid="stWarning"] * { color: inherit !important; }

/* ── Tabs ── */
[data-testid="stTabs"] [data-baseweb="tab-list"] {
  background: var(--bg) !important; border-radius: 5px !important;
  border: 1px solid var(--bdr) !important; padding: 2px !important;
}
[data-testid="stTabs"] [data-baseweb="tab"] {
  background: transparent !important; color: var(--muted) !important;
  border-radius: 4px !important; font-weight: 700 !important; font-size: 0.82rem !important;
}
[data-testid="stTabs"] [aria-selected="true"] {
  background: #EBF3FF !important; color: var(--navy) !important;
}

/* ── Expander ── */
[data-testid="stExpander"] {
  background: var(--panel) !important;
  border: 1px solid var(--bdr) !important;
  border-radius: 5px !important;
}
[data-testid="stExpander"] summary,
[data-testid="stExpander"] summary *,
[data-testid="stExpander"] summary p,
[data-testid="stExpander"] summary span {
  background: #FFFFFF !important;
  color: var(--navy) !important;
  font-weight: 700 !important;
  font-size: 0.84rem !important;
}

/* ── Plotly ── */
[data-testid="stPlotlyChart"] {
  background: var(--panel) !important;
  border: 1px solid var(--bdr) !important;
  border-radius: 6px !important;
  box-shadow: var(--shadow) !important;
}

/* ── Scrollbar ── */
::-webkit-scrollbar { width:4px; height:4px; }
::-webkit-scrollbar-track { background: var(--bg); }
::-webkit-scrollbar-thumb { background: var(--bdr2); border-radius: 2px; }

/* ── Hide Streamlit chrome ── */
#MainMenu, footer, header { visibility: hidden; }
hr { border-color: var(--bdr) !important; }

/* ── Light-only custom sections ── */
.sec-label, .sec-label * {
  color: var(--navy) !important;
}
.risk-card {
  color: var(--txt) !important;
}
.rc-crit  { color: #991B1B !important; }
.rc-high  { color: #9A3412 !important; }
.rc-med   { color: #713F12 !important; }
.rc-low2  { color: #14532D !important; }
.rc-opp2  { color: #1E3A8A !important; }
.rc-sub   { color: var(--muted) !important; }

/* ────────────────────────────────────────────────────
   BLOOMBERG-STYLE CUSTOM COMPONENTS
   ──────────────────────────────────────────────────── */

/* Page header */
.page-title {
  font-size: 1.45rem; font-weight: 900; color: var(--navy);
  letter-spacing: 0;
  border-left: 4px solid var(--red); padding-left: 14px;
  margin-bottom: 2px; line-height: 1.2;
}
.page-sub {
  font-size: 0.79rem; color: var(--dim); margin-left: 18px; margin-bottom: 1rem;
}

/* ── Section header — Bloomberg ticker-bar style ── */
.sec-label {
  display: flex; align-items: center; gap: 10px;
  margin: 1.6rem 0 0.75rem; padding: 6px 12px;
  background: #FFFFFF; border: 1px solid var(--bdr); border-radius: 4px;
  font-size: 0.68rem; font-weight: 800; text-transform: uppercase;
  letter-spacing: 1.4px; color: var(--navy);
}
.sec-label::before {
  content: ''; display: block; width: 3px; height: 14px;
  background: var(--red); border-radius: 2px; flex-shrink: 0;
}

/* ── Risk / verdict card — full-width statement bar ── */
.risk-card {
  border-radius: 5px; padding: 1rem 1.5rem;
  margin: 0.5rem 0 0.8rem;
  display: flex; align-items: center; gap: 16px;
  border-left-width: 6px !important; border-left-style: solid !important;
}
.rc-critical { background: #FFF0F2; border-color: #E31837 !important; }
.rc-high     { background: #FFF3E0; border-color: #C05000 !important; }
.rc-medium   { background: #FEF9C3; border-color: #946500 !important; }
.rc-low      { background: #E8F7EF; border-color: #0F7F3B !important; }
.rc-opp      { background: #EBF3FF; border-color: #0057A8 !important; }
.rc-icon { font-size: 1.8rem; flex-shrink: 0; }
.rc-title {
  font-size: 1.0rem; font-weight: 800; margin-bottom: 2px;
  letter-spacing: 0.2px;
}
.rc-crit  { color: #991B1B !important; }
.rc-high  { color: #9A3412 !important; }
.rc-med   { color: #713F12 !important; }
.rc-low2  { color: #14532D !important; }
.rc-opp2  { color: #1E3A8A !important; }
.rc-sub   { font-size: 0.80rem; color: var(--muted) !important; }

/* ── KPI cards — Bloomberg data tile ── */
.kpi-card {
  background: var(--panel); border: 1px solid var(--bdr);
  border-radius: 5px; padding: 0.85rem 1rem;
  box-shadow: var(--shadow); position: relative; overflow: hidden;
}
.kpi-top {
  height: 3px; width: 100%;
  position: absolute; top: 0; left: 0;
}
.kpi-label {
  font-size: 0.64rem; font-weight: 800; text-transform: uppercase;
  letter-spacing: 0.9px; color: var(--muted); margin: 5px 0 5px;
}
.kpi-value {
  font-size: 1.24rem; font-weight: 800; color: var(--navy);
  line-height: 1.25; font-family: 'IBM Plex Mono', monospace;
  letter-spacing: 0;
  white-space: normal;
  overflow-wrap: anywhere;
  word-break: normal;
}
.kpi-sub   { font-size: 0.69rem; color: var(--dim); margin-top: 3px; }
.kpi-red    { background: var(--red); }
.kpi-blue   { background: var(--blue); }
.kpi-orange { background: var(--orange); }
.kpi-green  { background: var(--green); }

/* ── Tags / pills ── */
.tag-pill {
  display: inline-block; padding: 2px 9px; border-radius: 3px;
  font-size: 0.68rem; font-weight: 800; letter-spacing: 0.4px;
}
.tp-crit { background: #FEE2E2; color: #991B1B; border: 1px solid #FCA5A5; }
.tp-high { background: #FFEDD5; color: #9A3412; border: 1px solid #FED7AA; }
.tp-med  { background: #FEF9C3; color: #713F12; border: 1px solid #FDE68A; }
.tp-low  { background: #DCFCE7; color: #14532D; border: 1px solid #86EFAC; }
.tp-opp  { background: #DBEAFE; color: #1E3A8A; border: 1px solid #93C5FD; }
.tp-info { background: #F1F5F9; color: #475569; border: 1px solid #CBD5E1; }

.daily-news-card {
  border: 1px solid var(--bdr);
  border-left: 6px solid var(--bdr2);
  border-radius: 6px;
  padding: 12px 14px;
  margin-bottom: 8px;
  box-shadow: 0 1px 6px rgba(0,26,64,0.06);
}
.daily-news-risk {
  background: #FFF0F2;
  border-left-color: #E31837;
}
.daily-news-opportunity {
  background: #E8F7EF;
  border-left-color: #0F7F3B;
}
.daily-news-watchlist {
  background: #F7FAFE;
  border-left-color: #5A6A7E;
}
.daily-news-title {
  color: var(--txt) !important;
  font-size: 1.0rem;
  font-weight: 850;
  line-height: 1.32;
}
.daily-news-meta {
  color: #4A5B70 !important;
  font-size: 0.80rem;
  font-weight: 650;
  line-height: 1.45;
  margin-top: 8px;
}
.daily-news-why {
  color: #5A6A7E !important;
  font-size: 0.80rem;
  line-height: 1.45;
  margin-top: 8px;
}
.daily-signal-risk { color: #991B1B !important; font-weight: 850; }
.daily-signal-opportunity { color: #14532D !important; font-weight: 850; }
.daily-signal-watchlist { color: #334155 !important; font-weight: 850; }

.msil-help-title {
  color: var(--navy) !important;
  font-size: 1rem;
  font-weight: 900;
  margin-bottom: 8px;
}
.msil-help-body {
  color: #334155 !important;
  font-size: 0.88rem;
  line-height: 1.55;
}
.msil-help-hint {
  color: #64748B !important;
  font-size: 0.72rem;
  font-weight: 700;
  margin-top: 12px;
  border-top: 1px solid var(--bdr);
  padding-top: 8px;
}
.msil-help-inline {
  background: #FFFFFF;
  color: var(--txt) !important;
  border: 1px solid var(--bdr2);
  border-left: 5px solid var(--blue);
  border-radius: 8px;
  box-shadow: 0 6px 18px rgba(0,26,64,0.10);
  padding: 14px 16px;
  margin: 8px 0 12px;
  text-align: left;
  white-space: normal;
  word-break: normal;
  overflow-wrap: break-word;
}
.msil-help-inline * {
  color: inherit !important;
  white-space: normal !important;
  word-break: normal !important;
  overflow-wrap: break-word !important;
}

.det-tag {
  display: inline-block; padding: 2px 9px; border-radius: 3px;
  font-size: 0.68rem; font-weight: 700; background: #EFF6FF;
  color: var(--blue); border: 1px solid #BFDBFE; margin-top: 4px;
}

/* ── Propagation graph container ── */
.graph-legend {
  background: var(--panel); border: 1px solid var(--bdr);
  border-radius: 0 0 6px 6px; padding: 8px 14px;
  font-size: 0.73rem; color: var(--muted); display: flex;
  align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 6px;
  border-top: none;
}
.gl-item { display: flex; align-items: center; gap: 5px; }
.gl-dot  { width: 8px; height: 8px; border-radius: 50%; flex-shrink: 0; }

.supplier-note {
  background: #F8FAFC; border: 1px solid var(--bdr);
  padding: 7px 12px; font-size: 0.73rem; color: var(--muted);
  border-top: none; border-radius: 0 0 5px 5px;
}

/* ── Empty state ── */
.no-results-state {
  text-align: center; padding: 2.5rem 2rem; color: var(--muted);
  border-radius: 6px;
}
.nrs-icon { font-size: 3rem; margin-bottom: 10px; }
.nrs-title { font-size: 1.0rem; font-weight: 800; color: var(--navy); margin-bottom: 4px; }
.nrs-sub { font-size: 0.83rem; }

/* ── Input panel wrapper ── */
.input-panel {
  background: #FFFFFF; border-radius: 6px; padding: 1rem 1.4rem 0.8rem;
  margin-bottom: 1rem; border-bottom: 3px solid var(--red);
  border: 1px solid var(--bdr);
}
.input-panel-label {
  font-size: 0.62rem; font-weight: 800; color: var(--muted);
  text-transform: uppercase; letter-spacing: 1.5px; margin-bottom: 6px;
}

/* ── Checkbox ── */
[data-testid="stCheckbox"] label { color: var(--muted) !important; font-size: 0.82rem !important; text-transform: none !important; letter-spacing: 0 !important; }
</style>
""", unsafe_allow_html=True)

# ═══════════════════════════════════════════════════════════════════════════
# CONSTANTS
# ═══════════════════════════════════════════════════════════════════════════
RISK_META = {
    "CRITICAL": ("🔴","Severe Risk",   "Escalate to leadership immediately","critical","rc-crit","tp-crit"),
    "HIGH":     ("🟠","High Risk",     "Action needed within 48 hours",     "high",    "rc-high","tp-high"),
    "MEDIUM":   ("🟡","Moderate Risk", "Review in weekly meeting",          "medium",  "rc-med", "tp-med"),
    "LOW":      ("🟢","Low Risk",      "Log and monitor",                   "low",     "rc-low2","tp-low"),
}
RISK_COLOR   = {"LOW":"green","MEDIUM":"orange","HIGH":"red","CRITICAL":"darkred"}
RISK_ACTION  = {k: f"{v[0]} {v[1]} — {v[2]}" for k,v in RISK_META.items()}
RISK_COLOR_HEX = {"CRITICAL":"#E31837","HIGH":"#EA580C","MEDIUM":"#CA8A04","LOW":"#16A34A"}

# ── Friendly event type labels for management ──────────────────────────────
EVENT_TYPE_OPTIONS = {
    "Armed Conflict / War":              "armed_conflict",
    "Commodity Price Shock":             "commodity_price_shock",
    "Sanctions / Export Controls":       "sanctions_export_control",
    "Logistics / Shipping Disruption":   "logistics_disruption",
    "Natural Disaster":                  "natural_disaster",
    "Government Policy Change":          "government_policy_domestic",
    "Labour Strike / Dispute":           "labor_disruption",
    "Technology / Chip Shortage":        "technology_shortage",
    "Currency / Exchange Rate Shock":    "currency_macro_shock",
    "Demand Slowdown":                   "demand_shock",
    "Credit / Financing Crisis":         "financial_credit_shock",
    "MSIL Plant Event":                  "company_specific_event",
    "Competitor Event (Recall / Launch)":"competitor_market_event",
    "Infrastructure Failure":            "infrastructure_failure",
    "Monsoon / Agricultural Shock":      "agricultural_weather_domestic",
    "Cyber Attack":                      "cyber_data_event",
    "Brand / Reputation Event":          "social_reputational",
    "Epidemic / Health Emergency":       "epidemic_health_domestic",
    "Regulatory / Tax Change":           "regulatory_tax_change",
}
EVENT_LABELS_INV = {v: k for k, v in EVENT_TYPE_OPTIONS.items()}

# Severity: friendly labels → internal
SEV_OPTIONS = {
    "Minor — likely limited impact":         "LOW",
    "Moderate — worth monitoring":           "MEDIUM",
    "Serious — requires management attention":"HIGH",
    "Critical — immediate escalation needed":"CRITICAL",
}
SEV_INV = {v: k for k, v in SEV_OPTIONS.items()}

PLOTLY_LIGHT = dict(
    paper_bgcolor="#FFFFFF", plot_bgcolor="#F8FAFD",
    font=dict(family="Inter,sans-serif", color="#5A6A7E", size=11),
    title_font=dict(color="#001A40", size=12, family="Inter,sans-serif", weight=800),
    xaxis=dict(gridcolor="#ECF1F8", linecolor="#D8E2EE", tickfont=dict(color="#8FA0B4", size=10)),
    yaxis=dict(gridcolor="#ECF1F8", linecolor="#D8E2EE", tickfont=dict(color="#8FA0B4", size=10)),
    legend=dict(bgcolor="rgba(0,0,0,0)", font=dict(color="#5A6A7E", size=10)),
    margin=dict(l=44, r=20, t=46, b=36),
)


# ═══════════════════════════════════════════════════════════════════════════
# HELPERS
# ═══════════════════════════════════════════════════════════════════════════
def kpi(label, value, sub="", accent="blue"):
    return f"""<div class="kpi-card">
  <div class="kpi-top kpi-{accent}"></div>
  <div class="kpi-label">{label}</div>
  <div class="kpi-value">{value}</div>
  {"<div class='kpi-sub'>"+sub+"</div>" if sub else ""}
</div>"""


def wrapped_table(rows, columns=None, widths=None):
    """Render long management tables as light, wrapped HTML instead of clipped dataframes."""
    if isinstance(rows, pd.DataFrame):
        if rows.empty:
            return ""
        rows = rows.to_dict("records")
    if not rows:
        return ""
    columns = columns or list(rows[0].keys())
    widths = widths or {}
    colgroup = "".join(
        f'<col style="width:{html.escape(str(widths.get(col, "")))}">'
        for col in columns
    )
    head = "".join(f"<th>{html.escape(str(col))}</th>" for col in columns)
    body_rows = []
    for row in rows:
        cells = "".join(
            f"<td>{html.escape(str(row.get(col, '') if row.get(col, '') is not None else ''))}</td>"
            for col in columns
        )
        body_rows.append(f"<tr>{cells}</tr>")
    return f"""
<table class="wrapped-table">
  <colgroup>{colgroup}</colgroup>
  <thead><tr>{head}</tr></thead>
  <tbody>{''.join(body_rows)}</tbody>
</table>
"""


def risk_card(rating, custom_title=None, custom_sub=None):
    icon, title, action, cls, c_cls, _ = RISK_META.get(rating, ("⚪","Unknown","","low","rc-low2",""))
    t = custom_title or title
    s = custom_sub   or action
    # Bloomberg dark-banner style
    return f"""<div class="risk-card rc-{cls}">
  <div class="rc-icon">{icon}</div>
  <div style="flex:1">
    <div class="rc-title {c_cls}">{rating} — {t}</div>
    <div class="rc-sub">{s}</div>
  </div>
</div>"""


def opportunity_card(uplift_r: float, uplift_u: int, note: str = "") -> str:
    """Green opportunity banner — shown for positive demand events."""
    sub = note or "Estimated demand uplift from this policy or market event"
    return f"""<div class="risk-card rc-low">
  <div class="rc-icon">📈</div>
  <div style="flex:1">
    <div class="rc-title rc-low2">DEMAND OPPORTUNITY — ₹{uplift_r:,.1f} Cr upside · ~{uplift_u:,} additional vehicles</div>
    <div class="rc-sub">{sub}</div>
  </div>
</div>"""


def sec(text):
    """Bloomberg-style dark section header bar."""
    return f'<div class="sec-label">{text}</div>'


def tag(text, cls="tp-info"):
    return f'<span class="tag-pill {cls}">{text}</span>'


def display_date(value: str | int | None) -> str:
    """Format cache/event date keys for humans, e.g. 20260627 -> 27 Jun 2026."""
    raw = str(value or "").strip()
    try:
        if re.fullmatch(r"\d{8}", raw):
            return datetime.strptime(raw, "%Y%m%d").strftime("%d %b %Y")
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
            return datetime.strptime(raw, "%Y-%m-%d").strftime("%d %b %Y")
        if "T" in raw:
            return datetime.fromisoformat(raw.replace("Z", "+00:00")).strftime("%d %b %Y")
    except Exception:
        pass
    return raw or "Unknown"


def forecast_summary(cdf: pd.DataFrame) -> dict:
    """Summarise a commodity forecast for management."""
    if cdf is None or cdf.empty or "price_p50" not in cdf.columns:
        return {}
    cdf = cdf.sort_values("forecast_date").copy()
    start = float(cdf["price_p50"].iloc[0])
    end = float(cdf["price_p50"].iloc[-1])
    change_pct = ((end / start) - 1.0) * 100 if start else 0.0
    p10_end = float(cdf["price_p10"].iloc[-1]) if "price_p10" in cdf.columns else end
    p90_end = float(cdf["price_p90"].iloc[-1]) if "price_p90" in cdf.columns else end
    band_pct = ((p90_end - p10_end) / end) * 100 if end else 0.0
    if change_pct >= 8:
        direction = "Rising cost pressure"
        action = "procurement should validate cover, alternate suppliers, and forward-buy economics."
        tone = "risk"
    elif change_pct <= -8:
        direction = "Falling / easing input cost"
        action = "procurement can look for lock-in opportunities, but should avoid overbuying if the downtrend is still volatile."
        tone = "opportunity"
    else:
        direction = "Broadly stable"
        action = "keep monitoring; no immediate pricing action unless the event scorer flags this input."
        tone = "watchlist"
    return {
        "start": start,
        "end": end,
        "change_pct": change_pct,
        "p10_end": p10_end,
        "p90_end": p90_end,
        "band_pct": band_pct,
        "direction": direction,
        "action": action,
        "tone": tone,
        "start_date": display_date(cdf["forecast_date"].iloc[0]),
        "end_date": display_date(cdf["forecast_date"].iloc[-1]),
    }


def render_forecast_insight(commodity: str, cdf: pd.DataFrame, horizon: str) -> None:
    """Show the plain-English management read below a forecast chart."""
    s = forecast_summary(cdf)
    if not s:
        return
    accent = {
        "risk": ("#FFF0F2", "#9B1C1C", "Cost risk"),
        "opportunity": ("#E8F7EF", "#14532D", "Buying opportunity"),
        "watchlist": ("#F8FAFD", "#334155", "Watchlist"),
    }.get(s["tone"], ("#F8FAFD", "#334155", "Watchlist"))
    with st.container(border=True):
        c1, c2, c3, c4 = st.columns(4)
        with c1:
            st.metric("Base movement", f"{s['change_pct']:+.1f}%")
        with c2:
            st.metric("From", f"{s['start']:,.1f}", s["start_date"])
        with c3:
            st.metric("To", f"{s['end']:,.1f}", s["end_date"])
        with c4:
            st.metric("Uncertainty band", f"{s['band_pct']:.0f}%")
        st.markdown(
            f"""
            <div style="background:{accent[0]};border-left:4px solid {accent[1]};
                        padding:12px 14px;border-radius:6px;color:#0A1628;">
              <strong>{accent[2]}:</strong> {html.escape(commodity)} is showing
              <strong>{html.escape(s['direction'].lower())}</strong> over the {html.escape(horizon)} forecast.
              The model's end-period range is {s['p10_end']:,.1f} to {s['p90_end']:,.1f}.
              Management read: {html.escape(s['action'])}
            </div>
            """,
            unsafe_allow_html=True,
        )


def daily_signal_style(ev: dict) -> tuple[str, str, str]:
    p50 = float(ev.get("p50_revenue_impact_inr_cr", 0) or 0)
    opportunity = float(ev.get("opportunity_revenue_inr_cr", 0) or 0)
    if opportunity > max(p50, 0):
        return "daily-news-opportunity", "Positive / opportunity", "daily-signal-opportunity"
    if p50 > 0 or ev.get("system_selected"):
        return "daily-news-risk", "Adverse risk", "daily-signal-risk"
    return "daily-news-watchlist", "Watchlist / human review", "daily-signal-watchlist"


def section_help_button(key: str, title: str, body: str) -> None:
    """Compact clickable helper placed beside non-obvious sections."""
    with st.popover(
        "i",
        type="secondary",
        help=f"About {title}",
        use_container_width=False,
        width="content",
    ):
        st.markdown(f"**{title}**")
        st.write(body)


def page_slug(page_name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", page_name.lower()).strip("-")


def event_label_from_code(event_type: str) -> str:
    """Human label for an internal event type code."""
    if not event_type:
        return ""
    return EVENT_LABELS_INV.get(event_type, str(event_type).replace("_", " ").title())


def llm_input_suggestions(llm_cls: dict, current_type: str, current_geo: str, current_com: str) -> list[dict]:
    """Compare Gemini validation with visible inputs and return explicit corrections."""
    suggestions = []
    llm_type = str(llm_cls.get("event_type", "") or "").strip()
    llm_geo = str(llm_cls.get("geography", "") or "").strip()
    llm_com = str(llm_cls.get("commodity", "") or "").strip()
    current_com = str(current_com or "").strip()

    if llm_type and llm_type != current_type:
        suggestions.append({
            "field": "Event category",
            "current": event_label_from_code(current_type),
            "suggested": event_label_from_code(llm_type),
            "apply_key": "event_category_label",
            "apply_value": event_label_from_code(llm_type),
        })
    if llm_geo and llm_geo.lower() != str(current_geo or "").strip().lower():
        suggestions.append({
            "field": "Geography",
            "current": current_geo or "Not specified",
            "suggested": llm_geo,
            "apply_key": "event_geography_input",
            "apply_value": llm_geo,
        })
    if llm_com and llm_com.lower() != current_com.lower():
        suggestions.append({
            "field": "Raw material",
            "current": current_com or "Not specified",
            "suggested": llm_com,
            "apply_key": "event_commodity_input",
            "apply_value": llm_com,
        })
    return suggestions


def pending_gemini_apply_payload(description: str, suggestions: list[dict]) -> dict:
    """Payload applied before widgets are instantiated on the next rerun."""
    payload = {"sig": normalize_event_text(description)}
    for s in suggestions:
        key = s.get("apply_key")
        value = s.get("apply_value")
        if key and value:
            payload[key] = value
    return payload


def ensure_live_bundle(panel_name: str, force: bool = False) -> dict:
    """Load today's public-data bundle, showing progress only when refresh is needed."""
    if force or not cache_is_fresh(today_key()):
        with st.status(f"Updating public-data intelligence for {today_display()}...", expanded=True) as status:
            def _progress(message: str) -> None:
                status.write(message)
            bundle = refresh_live_data(force=force, progress=_progress)
            status.update(label=f"{panel_name} live data is ready", state="complete", expanded=False)
            return bundle
    return get_live_bundle()


def install_midnight_refresh_timer() -> None:
    """Reload after local midnight so a kept-open dashboard stops showing yesterday's cache."""
    components.html("""
    <script>
    (function(){
      if (window.parent.__msilMidnightTimerInstalled) return;
      window.parent.__msilMidnightTimerInstalled = true;
      var now = new Date();
      var next = new Date(now);
      next.setDate(now.getDate() + 1);
      next.setHours(0, 2, 0, 0);
      var delay = Math.max(60000, next.getTime() - now.getTime());
      window.parent.setTimeout(function(){ window.parent.location.reload(); }, delay);
    })();
    </script>
    """, height=0)


def render_public_data_update_control() -> dict:
    """Dashboard control for the smart background public-data updater."""
    status = read_update_status()
    running = status.get("status") == "running"
    current = latest_report_is_current()

    with st.container(border=True):
        top1, top2, top3 = st.columns([0.46, 0.24, 0.30])
        with top1:
            st.markdown("##### Public data update")
            st.caption(
                "Smart refresh checks freshness first, reuses same-day cache, and updates only stale public feeds."
            )
        with top2:
            st.metric("Database status", "Current" if current else "Check needed")
        with top3:
            st.metric("Refresh job", status.get("status", "idle").replace("_", " ").title())

        c1, c2 = st.columns([0.74, 0.26])
        with c1:
            clicked = st.button(
                "Update public data",
                type="primary",
                disabled=running,
                use_container_width=True,
            )
        with c2:
            with st.expander("Advanced"):
                force_clicked = st.button(
                    "Force full refresh",
                    disabled=running,
                    use_container_width=True,
                )

        if clicked:
            status = start_update_job(force=False, validate=True)
            running = status.get("status") == "running"
            if running:
                st.rerun()
        elif force_clicked:
            status = start_update_job(force=True, validate=True)
            running = status.get("status") == "running"
            if running:
                st.rerun()

        status_label = status.get("status", "idle")
        if status_label == "running":
            pct = int(status.get("percent") or 0)
            st.progress(min(100, max(0, pct)) / 100.0, text=f"{pct}% complete")
            s1, s2, s3 = st.columns(3)
            with s1:
                st.metric("Current step", status.get("current_step", "running"))
            with s2:
                st.metric("Elapsed", seconds_label(status.get("elapsed_seconds")))
            with s3:
                st.metric("ETA", seconds_label(status.get("eta_seconds")))
            st.info(status.get("message", "Update is running. You can close this browser tab; the background process will continue while the Streamlit server is running."))
            r1, r2 = st.columns([0.32, 0.68])
            with r1:
                if st.button("Refresh status", use_container_width=True):
                    st.rerun()
            with r2:
                auto_refresh = st.checkbox(
                    "Auto-refresh update status every 8 seconds",
                    value=False,
                    key="public_update_auto_refresh",
                    help="Optional. Uses a Streamlit rerun, not a full browser reload.",
                )
            if auto_refresh:
                time.sleep(8)
                st.rerun()
        elif status_label == "complete":
            st.success(status.get("message", "Public data is current."))
        elif status_label in {"failed", "interrupted"}:
            st.warning(status.get("message", "Previous update did not complete. Run the smart update again."))
        else:
            st.caption(status.get("message", "No update is currently running."))

        tail = log_tail(50)
        if tail:
            with st.expander("Update log"):
                st.code(tail, language="text")

    return status


def _latest_file(pattern: str) -> str:
    files = sorted(glob.glob(pattern))
    return files[-1] if files else ""


def _file_stamp(path: str) -> str:
    if not path or not os.path.exists(path):
        return "Not found"
    return datetime.fromtimestamp(os.path.getmtime(path)).strftime("%d %b %Y %H:%M")


def render_cxo_preflight_panel() -> None:
    """Compact readiness panel for management demos and handoff reviews."""
    reports_dir = f"{ROOT}/05_Knowledge_Graph/processed/reports"
    health_path = _latest_file(f"{reports_dir}/system_health_*.json")
    stress_path = _latest_file(f"{reports_dir}/stress_test_*.json")
    extended_path = _latest_file(f"{reports_dir}/extended_validation_*.csv")
    live_fresh = cache_is_fresh(today_key())
    update_current = latest_report_is_current()
    api_ready = bool(os.environ.get("GOOGLE_API_KEY"))
    update_report = latest_report()

    health_label = "Not run"
    if health_path:
        try:
            with open(health_path, encoding="utf-8") as f:
                health = json.load(f)
            health_label = health.get("overall_status", "UNKNOWN")
        except Exception:
            health_label = "Unreadable"

    stress_label = "Not run"
    if stress_path:
        try:
            with open(stress_path, encoding="utf-8") as f:
                stress = json.load(f)
            summary = stress.get("summary", {})
            total = summary.get("total_cases") or len(stress.get("results", []))
            pass_rate = summary.get("case_pass_rate_pct")
            stress_label = f"{total} cases" + (f" · {pass_rate:.0f}%" if isinstance(pass_rate, (int, float)) else "")
        except Exception:
            stress_label = "Unreadable"

    extended_label = "Not run"
    if extended_path:
        try:
            ext = pd.read_csv(extended_path, usecols=["review_flag"], low_memory=False)
            ok = int((ext["review_flag"] == "OK").sum())
            extended_label = f"{ok}/{len(ext)} OK"
        except Exception:
            extended_label = "Unreadable"

    status_rows = [
        {
            "Question": "Is today's live event/forecast cache ready?",
            "Answer": "Yes" if live_fresh else "Needs refresh",
            "Evidence": f"Cache key {today_key()}",
        },
        {
            "Question": "Are public source datasets refreshed?",
            "Answer": "Current" if update_current else "Check update",
            "Evidence": update_report.get("generated_at", "No latest refresh report"),
        },
        {
            "Question": "Did the model health check pass?",
            "Answer": health_label,
            "Evidence": _file_stamp(health_path),
        },
        {
            "Question": "Has scenario logic been tested?",
            "Answer": stress_label,
            "Evidence": _file_stamp(stress_path),
        },
        {
            "Question": "Are management answers complete?",
            "Answer": extended_label,
            "Evidence": _file_stamp(extended_path),
        },
        {
            "Question": "Is Gemini available for validation/narrative?",
            "Answer": "Configured" if api_ready else "Template fallback",
            "Evidence": "Local model still scores if API is unavailable",
        },
    ]

    ready = (
        live_fresh
        and health_label == "PASS"
        and extended_label.endswith("OK")
        and "Not run" not in stress_label
    )
    with st.expander("CXO demo readiness — data, API, and validation status", expanded=not ready):
        if ready:
            st.success("Demo-ready: live cache, health check, stress tests, and extended validation are available.")
        else:
            st.warning("Preflight needs attention before a CXO demo. Review the rows below and run the relevant refresh/test if needed.")
        st.markdown(
            wrapped_table(
                status_rows,
                columns=["Question", "Answer", "Evidence"],
                widths={"Question": "36%", "Answer": "18%", "Evidence": "46%"},
            ),
            unsafe_allow_html=True,
        )


def engine_badge(engine_name: str) -> str:
    lower = (engine_name or "").lower()
    is_llm = "google ai studio" in lower and "fallback" not in lower
    cls = "tp-opp" if is_llm else "tp-info"
    label = "LLM active" if is_llm else "Template mode"
    return f'{tag(label, cls)} <span style="font-size:0.75rem;color:var(--muted);margin-left:6px">{engine_name}</span>'

def api_status_payload(engine_name: str = "") -> dict:
    """Small UI payload explaining whether Gemini is configured and how to plan load."""
    has_key = bool(os.environ.get("GOOGLE_API_KEY"))
    model = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash-lite")
    planning_rpm = int(os.environ.get("GEMINI_PLANNING_RPM", "10"))
    planning_rpd = int(os.environ.get("GEMINI_PLANNING_RPD", "1000"))
    calls_per_assessment = 2 if has_key else 0
    practical_daily = planning_rpd // max(calls_per_assessment, 1) if has_key else 0
    status = "Gemini API configured" if has_key else "Template mode - GOOGLE_API_KEY not configured"
    lower = (engine_name or "").lower()
    active = "google ai studio" in lower and "fallback" not in lower
    if has_key and not active:
        status = "Gemini key present, but this run used template fallback"
    return {
        "status": status,
        "model": model,
        "planning_rpm": planning_rpm,
        "planning_rpd": planning_rpd,
        "calls_per_assessment": calls_per_assessment,
        "practical_daily": practical_daily,
        "official_url": "https://ai.google.dev/gemini-api/docs/rate-limits",
    }


def consequence_ribbon_figure(ribbon: dict) -> go.Figure:
    """Create a compact weighted consequence ribbon from narrative data."""
    nodes = ribbon.get("nodes", []) or []
    links = ribbon.get("links", []) or []
    node_index = {n["id"]: i for i, n in enumerate(nodes)}
    stage_x = {
        "Event": 0.03,
        "Material / input": 0.23,
        "Named supplier / gap": 0.48,
        "Plant / output": 0.73,
        "Demand channel": 0.28,
        "Action channel": 0.50,
        "Model families": 0.72,
        "Financial impact": 0.92,
    }
    stage_groups = {}
    for node in nodes:
        stage_groups.setdefault(node.get("stage", ""), []).append(node)

    x_vals, y_vals = [], []
    for node in nodes:
        stage = node.get("stage", "")
        group = stage_groups.get(stage, [node])
        pos = group.index(node)
        if len(group) == 1:
            y = 0.50
        else:
            pad = 0.08
            y = pad + pos * ((1 - 2 * pad) / max(len(group) - 1, 1))
        x_vals.append(stage_x.get(stage, 0.50))
        y_vals.append(y)

    valid_links = [
        link for link in links
        if link.get("source") in node_index and link.get("target") in node_index
    ]

    def _wrap_node_label(label: str, max_chars: int = 18) -> str:
        label = html.escape(str(label or ""))
        words = label.split()
        if not words:
            return ""
        lines, line = [], ""
        for word in words:
            candidate = f"{line} {word}".strip()
            if len(candidate) > max_chars and line:
                lines.append(line)
                line = word
            else:
                line = candidate
        if line:
            lines.append(line)
        return "<br>".join(lines[:3])

    annotations = []
    for idx, node in enumerate(nodes):
        x = x_vals[idx]
        y = 1 - y_vals[idx]
        label = _wrap_node_label(node.get("label", ""))
        if not label:
            continue
        if x >= 0.90:
            xanchor, ax = "right", -8
        elif x <= 0.05:
            xanchor, ax = "left", 3
        else:
            xanchor, ax = "left", 5
        annotations.append(dict(
            x=x,
            y=y,
            xref="paper",
            yref="paper",
            text=label,
            showarrow=False,
            xanchor=xanchor,
            yanchor="middle",
            align="left",
            xshift=ax,
            font=dict(size=10, color="#001A40", family="Inter"),
            bgcolor="rgba(255,255,255,0.92)",
            bordercolor="rgba(0,26,64,0.18)",
            borderwidth=1,
            borderpad=3,
        ))

    fig = go.Figure(go.Sankey(
        arrangement="fixed",
        node=dict(
            pad=14,
            thickness=16,
            line=dict(color="#0B2545", width=0.8),
            label=["" for _ in nodes],
            customdata=[n.get("label", "") for n in nodes],
            color=[n.get("color", "#003087") for n in nodes],
            x=x_vals,
            y=y_vals,
            hovertemplate="<b>%{customdata}</b><extra></extra>",
        ),
        link=dict(
            source=[node_index[l["source"]] for l in valid_links],
            target=[node_index[l["target"]] for l in valid_links],
            value=[max(float(l.get("value", 0) or 0), 0.1) for l in valid_links],
            color=[l.get("color", "rgba(0,48,135,0.22)") for l in valid_links],
            customdata=[
                f"{l.get('detail', '')}<br><b>Estimated value:</b> Rs.{float(l.get('value', 0) or 0):,.0f} Cr"
                for l in valid_links
            ],
            hovertemplate="%{customdata}<extra></extra>",
        ),
    ))
    fig.update_layout(
        title=dict(text=""),
        height=520,
        margin=dict(l=30, r=80, t=24, b=28),
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        font=dict(size=11, color="#001A40", family="Inter"),
        annotations=annotations,
    )
    return fig


def consequence_ribbon_summary_rows(ribbon: dict, limit: int = 5) -> list[dict]:
    """Small management-readable table for the heaviest ribbon paths."""
    nodes = ribbon.get("nodes", []) or []
    links = ribbon.get("links", []) or []
    by_id = {node.get("id"): node for node in nodes}
    rows = []
    for link in sorted(links, key=lambda item: float(item.get("value", 0) or 0), reverse=True):
        src = by_id.get(link.get("source"), {})
        dst = by_id.get(link.get("target"), {})
        dst_stage = dst.get("stage", "")
        if dst_stage not in {"Plant / output", "Financial impact", "Model families"}:
            continue
        value = float(link.get("value", 0) or 0)
        rows.append({
            "concentration path": f"{src.get('label', link.get('source', ''))} -> {dst.get('label', link.get('target', ''))}",
            "estimated value": f"Rs.{value:,.0f} Cr",
            "read-out": str(link.get("detail", "This path carries a visible share of modelled consequence.")),
        })
        if len(rows) >= limit:
            break
    return rows


def render_flow_sankey(reasoning: dict):
    """Reliable Plotly flow view for how an event moves through MSIL impact layers."""
    nodes_by_id = {}
    for key in ["event_node", "impact_node"]:
        node = reasoning.get(key, {})
        if node:
            nodes_by_id[node["id"]] = node
    for key in ["material_nodes", "supplier_nodes", "plant_nodes", "model_nodes"]:
        for node in reasoning.get(key, []):
            nodes_by_id[node["id"]] = node

    edge_groups = reasoning.get("edges", {})
    all_edges = []
    for key in ["event_to_material", "event_to_supplier", "material_to_supplier", "supplier_to_plant", "plant_to_model", "supplier_to_model", "supplier_to_impact", "model_to_impact", "plant_to_impact"]:
        all_edges.extend(edge_groups.get(key, []))

    # Demand-led events may not have a material path; connect demand network directly.
    if not all_edges:
        all_edges = [{"from": "event", "to": "impact", "color": "blue", "reason": "Direct commercial impact"}]
    for node in reasoning.get("supplier_nodes", []):
        if node.get("id") == "sup_demand":
            all_edges.append({"from": "event", "to": "sup_demand", "color": "green", "reason": node.get("detail", "")[:120]})
            all_edges.append({"from": "sup_demand", "to": "impact", "color": "green", "reason": "Demand change flows directly into revenue impact."})
            nodes_by_id[node["id"]] = node

    valid_edges = [e for e in all_edges if e.get("from") in nodes_by_id and e.get("to") in nodes_by_id]
    if not valid_edges:
        valid_edges = [{"from": "event", "to": "impact", "color": "blue", "reason": "Direct impact path"}]

    ordered_ids = []
    for e in valid_edges:
        for node_id in [e["from"], e["to"]]:
            if node_id not in ordered_ids:
                ordered_ids.append(node_id)

    color_map = {
        "red": "rgba(227,24,55,0.45)", "orange": "rgba(249,115,22,0.45)",
        "yellow": "rgba(234,179,8,0.45)", "green": "rgba(34,197,94,0.45)",
        "blue": "rgba(0,87,168,0.45)",
    }
    node_colors = []
    for node_id in ordered_ids:
        ntype = nodes_by_id[node_id].get("type", "")
        node_colors.append({
            "event": "#0057A8", "impact": "#16A34A", "supplier": "#6366F1",
            "plant": "#0284C7", "HIGH": "#E31837", "MEDIUM": "#F97316",
            "LOW": "#EAB308", "saving": "#22C55E",
        }.get(ntype, "#64748B"))

    fig = go.Figure(data=[go.Sankey(
        arrangement="snap",
        node=dict(
            pad=18,
            thickness=18,
            line=dict(color="#CBD5E1", width=0.6),
            label=[nodes_by_id[i].get("label", i) for i in ordered_ids],
            color=node_colors,
        ),
        link=dict(
            source=[ordered_ids.index(e["from"]) for e in valid_edges],
            target=[ordered_ids.index(e["to"]) for e in valid_edges],
            value=[1 for _ in valid_edges],
            color=[color_map.get(e.get("color"), "rgba(100,116,139,0.35)") for e in valid_edges],
            customdata=[e.get("reason", "") for e in valid_edges],
            hovertemplate="%{source.label} → %{target.label}<br>%{customdata}<extra></extra>",
        )
    )])
    fig.update_layout(**{**PLOTLY_LIGHT, "height": 430, "title": "Event → Driver → MSIL Impact Flow"})
    return fig, [
        {
            "Node": n.get("label", ""),
            "Type": n.get("type", "").replace("_", " ").title(),
            "Explanation": n.get("detail", "")[:260],
        }
        for n in nodes_by_id.values()
    ]


def normalize_event_text(description: str) -> str:
    """Normalize common wording variants before keyword classification."""
    d = (description or "").lower()
    replacements = {
        "₹": " rupees ",
        " rs.": " rupees ",
        " rs ": " rupees ",
        " inr ": " rupees ",
        " rupee ": " rupees ",
        " रुपये ": " rupees ",
        " ruppees ": " rupees ",
        "diesel price": "price of diesel",
        "petrol price": "price of petrol",
        "fuel price": "price of fuel",
    }
    d = f" {d} "
    for src, dst in replacements.items():
        d = d.replace(src, dst)
    d = re.sub(r"\brs(?=\d)", " rupees ", d)
    d = re.sub(r"\b(\d+(?:\.\d+)?)\s*(rs|rupee|rupees|inr)\b", r"\1 rupees", d)
    d = re.sub(r"\s+", " ", d).strip()
    return d

def has_event_keyword(text: str, keyword: str) -> bool:
    """Match whole words/phrases so 'port' does not match 'imported'."""
    kw = re.escape(keyword.strip().lower())
    if not kw:
        return False
    return re.search(rf"(?<![a-z0-9]){kw}(?![a-z0-9])", text) is not None

def has_any_event_keyword(text: str, keywords: list[str]) -> bool:
    return any(has_event_keyword(text, kw) for kw in keywords)

def auto_detect_type(description: str) -> str:
    """Keyword-based event type classifier for management convenience."""
    d = normalize_event_text(description)

    if has_any_event_keyword(d, ["e20", "ethanol", "ethanol blending", "ethanol-blended", "blended petrol", "biofuel"]):
        return "government_policy_domestic"

    if has_any_event_keyword(d, ["el nino", "el niño", "enso"]):
        return "agricultural_weather_domestic"

    # Fuel/energy commodity price — checked first (very specific pattern)
    fuel_price_pattern = re.search(
        r"(price of )?(diesel|petrol|fuel|crude|oil).{0,30}(up|rise|rises|rose|increase|increased|hike|went up|higher|cut|reduced|down|fall|fell|drop)",
        d,
    ) or re.search(
        r"(up|rise|rises|rose|increase|increased|hike|went up|higher|cut|reduced|down|fall|fell|drop).{0,30}(diesel|petrol|fuel|crude|oil)",
        d,
    )
    if fuel_price_pattern:
        return "commodity_price_shock"

    # Non-fuel commodity price — catches "rubber prices surge", "steel prices crash" etc.
    # before more generic rules (like natural_disaster) can steal the match
    commodity_price_pattern = re.search(
        r"(rubber|steel|aluminium|aluminum|copper|palladium|nickel|zinc|lithium|cobalt|tyre|tire).{0,25}(price|prices|cost|costs|surge|surged|spike|spiked|crash|crashed|fall|fell|drop|dropped|rise|rose|higher|lower|up|down)",
        d,
    ) or re.search(
        r"(price|prices|surge|spike|crash|fall|drop).{0,25}(rubber|steel|aluminium|aluminum|copper|palladium|nickel|zinc|lithium|cobalt)",
        d,
    )
    if commodity_price_pattern:
        return "commodity_price_shock"

    rules = [
        # Bug fix 1: added tensions/escalating/standoff for "India Pakistan border tensions escalating"
        (["attack","attacks","attacked","war","warfare","conflict","military","shoot","bomb","bombed","bombing",
          "missile","missiles","troops","invaded","invades","invasion","airstrike","airstrikes",
          "shelling","shelled","hostilities","escalation","escalating","tension","tensions",
          "standoff","ceasefire","skirmish"],"armed_conflict"),
        (["gst","income tax","tax reduce","tax reduced","tax cut","tax exemption","tax slab",
          "salary tax","excise duty","cess","road tax","registration tax"],"regulatory_tax_change"),
        (["subsidy","rebate","policy","government announc","scheme","incentive","scrappage"],"government_policy_domestic"),
        (["price spike","price crash","oil price","aluminium price","steel price","commodity",
          "price of diesel","price of petrol","price of fuel","diesel went up","petrol went up",
          "fuel went up","diesel increased","petrol increased","fuel increased"],"commodity_price_shock"),
        # Bug fix 6: added bans/banned, import ban, trade ban; removed generic "blocked" (too greedy)
        (["sanctions","ban","bans","banned","banning","export control","export controls",
          "export ban","import ban","trade ban","trade restriction","embargo"],"sanctions_export_control"),
        # Bug fix 4: "blocked" kept here for road/route/highway context; "blocked" removed from sanctions
        (["port","shipping","freight","logistics","road block","blocked","container",
          "jnpt","nhava","highway","national highway","route blocked","farmer protest",
          "farmer protests","agitation","jam","congestion"],"logistics_disruption"),
        (["flood","flooded","flooding","earthquake","cyclone","typhoon","disaster","storm","drought"],"natural_disaster"),
        (["strike","strikes","striking","workers","union","labour","labor dispute","walkout","walked out"],"labor_disruption"),
        (["chip","semiconductor","adas","electronic","microchip","shortage of"],"technology_shortage"),
        (["currency","exchange rate","depreciation","depreciates","depreciated","weakens",
          "usd","dollar strengthens","rupee depreciates","rupees depreciate","rupees depreciates"],"currency_macro_shock"),
        # Bug fix 2: added repo rate, rbi, rate cut/hike, bps for "RBI cuts repo rate by 50 bps"
        (["nbfc","credit","loan","financing","interest rate hike","bank npa",
          "repo rate","rbi","rate cut","rate hike","basis points","bps","monetary policy"],"financial_credit_shock"),
        (["monsoon","kharif","rabi","rain","agriculture","crop","drought"],"agricultural_weather_domestic"),
        (["hyundai","tata motors","honda","toyota","mahindra","kia","recall","competitor"],"competitor_market_event"),
        # Bug fix 5: epidemic moved BEFORE company_specific so "pandemic causes factory shutdown"
        # classifies as epidemic, not company_specific
        (["covid","epidemic","pandemic","virus","health emergency","lockdown"],"epidemic_health_domestic"),
        (["manesar","kharkhoda","gurugram","hansalpur","plant fire","plant shut","factory"],"company_specific_event"),
        (["cyber","hack","hacked","hacking","ransomware","data breach","it attack","cyber attack"],"cyber_data_event"),
        (["award","reputation","brand","praise","quality award","protest","boycott"],"social_reputational"),
        (["demand drop","slowdown","sales fall","demand weak"],"demand_shock"),
        (["power","infrastructure","electricity","grid","blackout"],"infrastructure_failure"),
        (["regulation","compliance","norm","standard","mandatory rule"],"regulatory_tax_change"),
    ]
    for keywords, etype in rules:
        if has_any_event_keyword(d, keywords):
            return etype
    return "commodity_price_shock"


def auto_estimate_severity(description: str, event_type: str) -> str:
    """Estimate event seriousness so business users do not need to guess upfront."""
    d = normalize_event_text(description)
    if has_any_event_keyword(d, ["war", "attack", "shutdown", "plant shut", "ban", "blocked", "critical", "collapse"]):
        return "HIGH"
    if has_any_event_keyword(d, ["zero", "less than 12", "12 lakh", "12 lac", "major", "nationwide", "all india"]):
        return "HIGH" if event_type == "government_policy_domestic" else "MEDIUM"
    if has_any_event_keyword(d, ["reduced", "reduction", "cut", "subsidy", "rebate", "monsoon", "repo rate"]):
        return "MEDIUM"
    return "MEDIUM"


def auto_detect_commodity(description: str) -> str:
    """Return an affected commodity only when the event text clearly mentions one."""
    d = normalize_event_text(description)
    rules = [
        (["crude", "oil", "petrol", "diesel", "fuel", "hormuz", "opec"], "crude_oil"),
        (["steel", "iron ore"], "steel"),
        (["aluminium", "aluminum"], "aluminium"),
        (["copper"], "copper"),
        (["rubber", "tyre", "tire"], "rubber"),
        (["semiconductor", "chip", "microchip"], "semiconductor"),
        (["palladium"], "palladium"),
        (["platinum"], "platinum"),
        (["lithium"], "lithium"),
        (["cobalt"], "cobalt"),
        (["zinc"], "zinc"),
        (["nickel"], "nickel"),
    ]
    for keywords, commodity in rules:
        if has_any_event_keyword(d, keywords):
            return commodity
    return ""


def auto_detect_geography(description: str, event_type: str) -> str:
    """
    Choose a geography default based on the description text.

    Design rules
    ─────────────
    • Every returned string must be a substring of at least one term in
      MSIL_SUPPLY_GEOS (26_scoring_engine.py) so the geo guard never
      false-blocks a real MSIL-relevant event.
    • Return the most specific correct geography — state over country where
      the state is meaningful for MSIL (Gujarat, Haryana, Tamil Nadu …).
    • Never return a plant-site name (Hansalpur) unless the description
      literally names that plant/taluka — a port 240 km away is not the plant.
    • China and Taiwan returned as separate strings (both are in MSIL_SUPPLY_GEOS);
      "East Asia" is NOT in MSIL_SUPPLY_GEOS so it is never returned.
    • Same principle for Southeast Asia — return the specific country.
    """
    d = normalize_event_text(description)

    # ══════════════════════════════════════════════════════════════════
    # NON-INDIA GEOGRAPHIES
    # ══════════════════════════════════════════════════════════════════

    # Gulf / Middle East
    if has_any_event_keyword(d, [
        "iran", "israel", "hormuz", "middle east", "red sea", "suez",
        "gulf", "uae", "saudi", "iraq", "kuwait", "qatar", "oman",
        "bahrain", "yemen", "jordan", "lebanon", "dubai", "abu dhabi",
        "riyadh", "muscat", "doha", "jeddah", "aden",
    ]):
        return "Middle East"

    # Japan — Suzuki's HQ country; major ECU/semiconductor source
    if has_any_event_keyword(d, [
        "japan", "japanese", "yen", "jpy", "tokyo", "osaka", "kyushu",
        "tohoku", "nagoya", "hamamatsu", "kumamoto", "hiroshima",
        "yokohama", "kobe", "fukushima", "sendai", "sapporo", "naka",
    ]):
        return "Japan"

    # Taiwan — TSMC, semiconductor fabs
    if has_any_event_keyword(d, [
        "taiwan", "taiwanese", "taipei", "tsmc", "hsinchu", "tainan",
        "kaohsiung",
    ]):
        return "Taiwan"

    # China — auto components, rare earths, battery materials
    if has_any_event_keyword(d, [
        "china", "chinese", "beijing", "shanghai", "shenzhen",
        "guangzhou", "hong kong", "wuhan", "chengdu", "chongqing",
        "tianjin", "suzhou", "nanjing", "hangzhou", "qingdao",
        "renminbi", "yuan", "cny",
    ]):
        return "China"

    # South Korea — some auto component suppliers (Hyundai affiliate parts)
    if has_any_event_keyword(d, [
        "korea", "korean", "seoul", "busan", "incheon", "ulsan",
        "won", "krw",
    ]):
        return "South Korea"

    # Russia / Ukraine — palladium, steel, wheat (indirect inflation)
    if has_any_event_keyword(d, [
        "russia", "russian", "ukraine", "ukrainian", "moscow", "kyiv",
        "mariupol", "odessa", "zaporizhzhia", "novorossiysk", "ural",
        "ruble", "hryvnia",
    ]):
        return "Russia/Ukraine"

    # Thailand — natural rubber #1 global source
    if has_any_event_keyword(d, [
        "thailand", "thai", "bangkok", "ayutthaya", "chonburi",
        "rayong", "baht",
    ]):
        return "Thailand"

    # Malaysia — rubber, palm oil, some auto components
    if has_any_event_keyword(d, [
        "malaysia", "malaysian", "kuala lumpur", "penang", "johor",
        "ringgit",
    ]):
        return "Malaysia"

    # Indonesia — rubber, nickel, coal
    if has_any_event_keyword(d, [
        "indonesia", "indonesian", "jakarta", "surabaya", "batam",
        "kalimantan", "sulawesi", "rupiah",
    ]):
        return "Indonesia"

    # Germany — Bosch, ZF, Continental (tier-1 suppliers to MSIL)
    if has_any_event_keyword(d, [
        "germany", "german", "frankfurt", "munich", "stuttgart",
        "wolfsburg", "ingolstadt", "berlin", "hamburg", "euro",
    ]):
        return "Germany"

    # South Africa — platinum, palladium (catalytic converters)
    if has_any_event_keyword(d, [
        "south africa", "johannesburg", "cape town", "durban",
        "pretoria", "rand", "zar",
    ]):
        return "South Africa"

    # Congo / Zimbabwe / DRC — cobalt, lithium
    if has_any_event_keyword(d, [
        "congo", "drc", "democratic republic", "zimbabwe", "zambia",
        "cobalt mine", "lithium mine",
    ]):
        return "DRC/Zimbabwe"

    # ══════════════════════════════════════════════════════════════════
    # INDIA — MSIL PLANT SITES (most specific first)
    # ══════════════════════════════════════════════════════════════════

    # Hansalpur plant — only when the plant or its taluka is explicitly named
    if has_any_event_keyword(d, ["hansalpur", "viramgam"]):
        return "Hansalpur"

    # Gujarat state — all other Gujarat locations (ports, cities, districts)
    if has_any_event_keyword(d, [
        "gujarat", "kandla", "mundra", "pipavav",
        "ahmedabad", "rajkot", "vadodara", "baroda", "surat",
        "sanand", "anand", "bharuch", "mehsana", "jamnagar",
        "bhavnagar", "porbandar", "gandhidham", "morbi", "kutch",
        "vapi", "valsad", "navsari", "amreli", "junagadh", "botad",
        "surendranagar", "patan", "banaskantha", "sabarkantha",
    ]):
        return "Gujarat"

    # Haryana — MSIL Gurugram / Manesar / Kharkhoda cluster
    # Note: Bhiwadi is in Rajasthan (Alwar district), NOT Haryana
    if has_any_event_keyword(d, [
        "haryana", "manesar", "gurugram", "gurgaon", "kharkhoda",
        "sonepat", "rohtak", "bawal", "faridabad", "rewari",
        "dharuhera", "kundli", "panipat", "bahadurgarh",
        "palwal", "ballabhgarh", "jhajjar", "nuh",
    ]):
        return "Haryana"

    # Uttarakhand — Haridwar / Pantnagar (MSIL associates, supplier hub)
    if has_any_event_keyword(d, [
        "uttarakhand", "uttaranchal", "haridwar", "pantnagar",
        "rudrapur", "dehradun", "rishikesh", "roorkee",
    ]):
        return "Uttarakhand"

    # ══════════════════════════════════════════════════════════════════
    # INDIA — OTHER STATES (return state name, not just "India")
    # Each returned string is a substring of an MSIL_SUPPLY_GEOS term.
    # ══════════════════════════════════════════════════════════════════

    # Maharashtra — Pune auto belt, Mumbai port, Nagpur logistics hub
    if has_any_event_keyword(d, [
        "maharashtra", "mumbai", "bombay", "pune", "nagpur", "nashik",
        "aurangabad", "kolhapur", "solapur", "ahmednagar", "thane",
        "navi mumbai", "talegaon", "ranjangaon", "chakan",
        "pimpri", "chinchwad", "nhava", "jnpt", "nhava sheva",
    ]):
        return "Maharashtra"

    # Tamil Nadu — Chennai port, auto corridor, Ennore port
    if has_any_event_keyword(d, [
        "tamil", "chennai", "madras", "coimbatore", "madurai",
        "tirupur", "salem", "tiruchirappalli", "trichy", "vellore",
        "ennore", "kamarajar", "tuticorin", "thoothukudi",
        "sriperumbudur", "oragadam",
    ]):
        return "Tamil Nadu"

    # Karnataka — Bengaluru tech/auto suppliers, Mangalore port
    if has_any_event_keyword(d, [
        "karnataka", "bengaluru", "bangalore", "mysuru", "mysore",
        "hubli", "dharwad", "mangaluru", "mangalore", "belagavi",
        "belgaum", "tumkur", "hosur",
    ]):
        return "Karnataka"

    # Rajasthan — Bhiwadi/Neemrana supplier cluster near Haryana
    if has_any_event_keyword(d, [
        "rajasthan", "jaipur", "bhiwadi", "neemrana", "alwar",
        "jodhpur", "udaipur", "kota", "ajmer", "bikaner",
        "bhilwara", "sikar",
    ]):
        return "Rajasthan"

    # Andhra Pradesh / Telangana — Vizag port, Hyderabad suppliers
    if has_any_event_keyword(d, [
        "andhra", "telangana", "hyderabad", "secunderabad",
        "visakhapatnam", "vizag", "vijayawada", "warangal",
        "gangavaram", "krishnapatnam", "kakinada",
    ]):
        return "Andhra Pradesh"

    # Odisha — Paradip port, steel/iron ore supply
    if has_any_event_keyword(d, [
        "odisha", "orissa", "bhubaneswar", "cuttack", "rourkela",
        "paradip", "gopalpur", "angul", "jharsuguda",
    ]):
        return "Odisha"

    # Kerala — rubber plantations (#1 India rubber source)
    if has_any_event_keyword(d, [
        "kerala", "kochi", "cochin", "trivandrum", "thiruvananthapuram",
        "kozhikode", "calicut", "thrissur", "kottayam",
        "alappuzha", "kollam",
    ]):
        return "Kerala"

    # Punjab — road freight corridor to Haryana plants
    if has_any_event_keyword(d, [
        "punjab", "amritsar", "ludhiana", "jalandhar", "patiala",
        "mohali", "chandigarh",
    ]):
        return "Punjab"

    # Uttar Pradesh — Noida/Ghaziabad supplier belt, Yamuna Expressway
    if has_any_event_keyword(d, [
        "uttar pradesh", "noida", "ghaziabad", "lucknow", "agra",
        "varanasi", "kanpur", "meerut", "mathura", "yamuna expressway",
        "greater noida",
    ]):
        return "Uttar Pradesh"

    # West Bengal — Haldia port, Kolkata
    if has_any_event_keyword(d, [
        "west bengal", "bengal", "kolkata", "calcutta", "haldia",
        "durgapur", "asansol", "howrah",
    ]):
        return "West Bengal"

    # Madhya Pradesh / Chhattisgarh — coal, steel, logistics corridor
    if has_any_event_keyword(d, [
        "madhya pradesh", "chhattisgarh", "indore", "bhopal",
        "raipur", "bilaspur", "raigarh", "jabalpur",
    ]):
        return "Madhya Pradesh"

    # Jharkhand — iron ore, coal (Tata Steel / SAIL supply base)
    if has_any_event_keyword(d, [
        "jharkhand", "ranchi", "jamshedpur", "dhanbad", "bokaro",
        "hazaribagh",
    ]):
        return "Jharkhand"

    # ══════════════════════════════════════════════════════════════════
    # INDIA — GENERIC (country-level identifiers, other states,
    # ports and highways not already caught above)
    # ══════════════════════════════════════════════════════════════════
    _india_generic = [
        "india", "indian", "bharat",
        # Remaining states / UTs
        "assam", "goa", "himachal", "bihar", "manipur", "meghalaya",
        "mizoram", "nagaland", "tripura", "sikkim", "arunachal",
        "jammu", "kashmir", "ladakh", "puducherry", "pondicherry",
        # Remaining ports
        "mormugao", "new mangalore", "karwar",
        # Key highway references
        "nh48", "nh8", "nh44", "nh58", "nh24", "nh19", "nh16",
        "dedicated freight corridor", "western dfc", "eastern dfc",
        "icd", "inland container depot",
        # Financial / entity identifiers
        "rupee", "inr", "rbi", "sebi", "msil", "maruti", "suzuki india",
        "nifty", "sensex", "bse", "nse",
    ]
    _negated_india_link = [
        "no india supply linkage", "no indian supply linkage",
        "no india linkage", "no indian linkage",
        "not linked to india", "not connected to india",
        "outside india supply", "outside indian supply",
        "no msil linkage", "no maruti linkage",
    ]
    if has_any_event_keyword(d, _negated_india_link):
        _explicit_non_india = [
            ("Brazil", ["brazil", "brazilian"]),
            ("United States", ["usa", "u.s.", "united states", "america"]),
            ("United Kingdom", ["uk", "u.k.", "united kingdom", "britain"]),
            ("Europe", ["europe", "european union", "eu"]),
            ("Mexico", ["mexico", "mexican"]),
            ("Argentina", ["argentina", "argentinian"]),
            ("Canada", ["canada", "canadian"]),
            ("Australia", ["australia", "australian"]),
        ]
        for label, terms in _explicit_non_india:
            if has_any_event_keyword(d, terms):
                return label
        return "Global"
    if has_any_event_keyword(d, _india_generic):
        return "India"

    # ── Event-type India defaults (purely domestic MSIL event types) ────────
    if event_type in {
        "government_policy_domestic", "financial_credit_shock",
        "agricultural_weather_domestic", "demand_shock",
        "competitor_market_event", "social_reputational",
        "epidemic_health_domestic", "regulatory_tax_change",
        "labor_disruption", "logistics_disruption",
    }:
        return "India"

    return "Global"


# ═══════════════════════════════════════════════════════════════════════════
# PROPAGATION GRAPH — animated demo-style explorer
# ═══════════════════════════════════════════════════════════════════════════
def render_propagation_graph(reasoning: dict) -> str:
    """
    Fully static server-side layout — no JavaScript timing dependencies.
    All node positions are computed in Python and written as inline styles.
    Nodes render with opacity:1 from the first paint. JS is used only for
    tooltips and the AUTO PLAY animated walk-through.
    """
    import json as _j, html as _h

    # ── 1. Build flat node + edge lists ──────────────────────────────────
    nodes, edges = [], []
    ev = reasoning["event_node"]
    nodes.append({"id":"event","label":ev["label"],"sub":ev.get("sub",""),
                  "badge":ev.get("badge",""),"type":"event","detail":ev.get("detail","")})
    for m in reasoning["material_nodes"]:  nodes.append(m)
    for s in reasoning["supplier_nodes"]:  nodes.append(s)
    for p in reasoning["plant_nodes"]:     nodes.append(p)
    imp = reasoning["impact_node"]
    nodes.append({"id":"impact","label":imp["label"],
                  "sub":imp["plain"]["plain_summary"][:80]+"…","badge":"","type":"impact",
                  "detail":imp.get("detail","")})
    for e in reasoning["edges"]["event_to_material"]:    edges.append(e)
    for e in reasoning["edges"].get("event_to_supplier", []):    edges.append(e)
    for e in reasoning["edges"]["material_to_supplier"]: edges.append(e)
    for e in reasoning["edges"]["supplier_to_plant"]:    edges.append(e)
    for e in reasoning["edges"].get("supplier_to_impact", []):   edges.append(e)
    for e in reasoning["edges"].get("plant_to_impact", []):      edges.append(e)

    # ── 2. Compute layout in Python (no JS timing issues) ────────────────
    TIER = {"event":0,"HIGH":1,"MEDIUM":1,"LOW":1,"saving":1,"supplier":2,"gap":2,"plant":3,"impact":4}
    NODE_W = {"event":320,"impact":320}   # wide nodes
    NODE_W_DEF = 165
    NODE_H = 78
    W, H = 1360, 760      # canvas pixel dimensions
    VIEW_H = H + 86       # room for fixed controls outside the zoom layer
    TITLE_H = 108         # title band plus breathing room for event node
    PAD_B = 128           # bottom padding so impact node is not under controls
    usable_h = H - TITLE_H - PAD_B

    # Group by tier
    tiers: dict = {}
    for n in nodes:
        t = TIER.get(n["type"], 2)
        tiers.setdefault(t, []).append(n)
    tier_list = sorted(tiers.keys())

    for ri, tier in enumerate(tier_list):
        group = tiers[tier]
        n_nodes = len(group)
        yf = (ri / max(len(tier_list) - 1, 1))
        cy = TITLE_H + yf * usable_h

        for i, nd in enumerate(group):
            nw = NODE_W.get(nd["type"], NODE_W_DEF)
            ep = nw / 2 + 36
            uw = max(1, W - 2 * ep)
            cx = ep + (uw / 2 if n_nodes == 1 else (i / max(n_nodes - 1, 1)) * uw)
            nd["_x"] = cx
            nd["_y"] = cy
            nd["_w"] = nw
            nd["_h"] = NODE_H

    # ── 3. Build SVG edge paths ──────────────────────────────────────────
    id_to_node = {n["id"]: n for n in nodes}
    EDGE_COLOR = {"red":"#ef4444","orange":"#F97316","yellow":"#facc15",
                  "green":"#22C55E","blue":"#38bdf8"}
    svg_paths = []
    for e in edges:
        fn = id_to_node.get(e.get("from",""))
        tn = id_to_node.get(e.get("to",""))
        if not fn or not tn: continue
        if "_x" not in fn or "_x" not in tn: continue
        x1,y1 = fn["_x"], fn["_y"] + fn["_h"]/2
        x2,y2 = tn["_x"], tn["_y"] - tn["_h"]/2
        mx = (x1+x2)/2
        cy1 = y1 + (y2-y1)*0.4
        cy2 = y1 + (y2-y1)*0.6
        col = EDGE_COLOR.get(e.get("color","blue"), "#38bdf8")
        reason = _h.escape(e.get("reason","") or "")
        svg_paths.append(
            f'<path d="M{x1:.1f},{y1:.1f} C{mx:.1f},{cy1:.1f} {mx:.1f},{cy2:.1f} {x2:.1f},{y2:.1f}" '
            f'class="thread on f-{e.get("color","blue")}" stroke="{col}" '
            f'data-reason="{reason}" data-totype="{tn["type"]}" />'
        )

    # ── 4. Build node HTML divs ──────────────────────────────────────────
    TYPE_CSS = {
        "event":    "t-event",
        "HIGH":     "t-HIGH glow-r",
        "MEDIUM":   "t-MEDIUM",
        "LOW":      "t-LOW",
        "saving":   "t-saving",
        "supplier": "t-supplier",
        "gap":      "t-gap",
        "plant":    "t-plant",
        "impact":   "t-impact",
    }
    node_divs = []
    for n in nodes:
        if "_x" not in n: continue
        css = TYPE_CSS.get(n["type"], "t-supplier")
        lx = n["_x"] - n["_w"]/2
        ty = n["_y"] - n["_h"]/2
        label  = _h.escape(str(n.get("label","") or ""))
        sub    = _h.escape(str(n.get("sub","") or ""))
        badge  = _h.escape(str(n.get("badge","") or ""))
        detail = _h.escape(str(n.get("detail","") or "No detail available."))
        sub_html   = f'<div class="nsb">{sub}</div>'   if sub   else ""
        badge_html = f'<div class="nbg">{badge}</div>' if badge else ""
        node_divs.append(
            f'<div class="nd {css}" id="nd_{n["id"]}" '
            f'style="left:{lx:.1f}px;top:{ty:.1f}px;width:{n["_w"]:.0f}px" '
            f'data-label="{label}" data-detail="{detail}" '
            f'data-type="{n["type"]}">'
            f'<div class="nlb">{label}</div>{sub_html}{badge_html}</div>'
        )

    nodes_html = "\n".join(node_divs)
    edges_svg  = "\n".join(svg_paths)
    NJ = _j.dumps([{k:v for k,v in n.items() if not k.startswith("_")} for n in nodes])
    EJ = _j.dumps(edges)

    return f"""<!DOCTYPE html><html><head><meta charset="UTF-8">
<style>
*{{margin:0;padding:0;box-sizing:border-box}}
body{{background:#050e1f;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;color:#e0eaff;height:{VIEW_H}px;overflow:hidden;user-select:none}}
#viewport{{position:relative;width:100%;height:{VIEW_H}px;overflow:hidden;background:#050e1f;cursor:grab;touch-action:none;border:1px solid #0f2240}}
#viewport.dragging{{cursor:grabbing}}
#viewport.fullscreen-mode{{position:fixed!important;inset:0!important;width:100vw!important;height:100vh!important;z-index:999999!important;border:0}}
#scene{{position:absolute;left:0;top:0;width:{W}px;height:{H}px;overflow:visible;transform-origin:0 0}}
#lines{{position:absolute;top:0;left:0;width:{W}px;height:{H}px;overflow:visible;pointer-events:auto;z-index:1}}
.nd{{position:absolute;border-radius:10px;padding:10px 12px;text-align:center;z-index:10;cursor:pointer;
     opacity:1;transform:scale(1);transition:opacity .3s ease,transform .3s ease,box-shadow .2s}}
.nd:hover{{transform:scale(1.06)!important;z-index:20;box-shadow:0 0 28px rgba(255,255,255,0.2)}}
.nd.hidden{{opacity:0!important;transform:scale(0.85)!important;pointer-events:none!important}}
.nlb{{font-weight:700;font-size:12px;word-break:break-word;line-height:1.25;letter-spacing:.2px}}
.nsb{{font-size:10px;opacity:.7;margin-top:4px;line-height:1.35}}
.nbg{{display:inline-block;font-size:8.5px;font-weight:800;padding:2px 7px;border-radius:20px;margin-top:5px;letter-spacing:.4px}}
.t-event{{background:linear-gradient(135deg,#1a0a3a,#2d1060);border:2px solid #7c3aed;box-shadow:0 0 28px #7c3aed55}}
.t-event .nlb{{color:#d8b4fe;font-size:14px}}.t-event .nsb{{color:#a78bfa;font-size:11px}}
.t-HIGH{{background:#1a0810;border:1.5px solid #ef4444;box-shadow:0 0 18px #ef444433}}
.t-HIGH .nlb{{color:#fca5a5}}.t-HIGH .nbg{{background:#ef444418;color:#ef4444}}
.t-MEDIUM{{background:#1a1208;border:1.5px solid #f97316;box-shadow:0 0 14px #f9731633}}
.t-MEDIUM .nlb{{color:#fdba74}}.t-MEDIUM .nbg{{background:#f9731618;color:#f97316}}
.t-LOW{{background:#0f1a10;border:1.5px solid #facc15;box-shadow:0 0 12px #facc1530}}
.t-LOW .nlb{{color:#fef08a}}.t-LOW .nbg{{background:#facc1518;color:#facc15}}
.t-saving{{background:#061a10;border:1.5px solid #22c55e;box-shadow:0 0 14px #22c55e33}}
.t-saving .nlb{{color:#86efac}}.t-saving .nbg{{background:#22c55e18;color:#22c55e}}
.t-supplier{{background:#101736;border:1.5px solid #818cf8;box-shadow:0 0 14px #6366f133}}
.t-supplier .nlb{{color:#c4b5fd}}.t-supplier .nbg{{background:#6366f118;color:#a5b4fc}}
.t-gap{{background:#17120a;border:1.5px dashed #facc15;box-shadow:0 0 14px #facc1530}}
.t-gap .nlb{{color:#fde68a}}.t-gap .nbg{{background:#facc1518;color:#facc15}}
.t-plant{{background:#0a1628;border:1.5px solid #38bdf8;box-shadow:0 0 14px #38bdf833}}
.t-plant .nlb{{color:#7dd3fc;font-size:12px}}.t-plant .nbg{{background:#38bdf818;color:#38bdf8}}
.t-impact{{background:linear-gradient(135deg,#061510,#080f20);border:2px solid #34d399;box-shadow:0 0 24px #34d39944}}
.t-impact .nlb{{color:#6ee7b7;font-size:13px}}
.glow-r{{animation:gr 2.2s ease-in-out infinite}}
@keyframes gr{{0%,100%{{box-shadow:0 0 18px #ef444433}}50%{{box-shadow:0 0 36px #ef4444aa}}}}
.thread{{fill:none;stroke-width:1.8;stroke-dasharray:7 5;stroke-linecap:round;opacity:0;transition:opacity .4s;pointer-events:auto}}
.thread.on{{opacity:1!important}}
.f-red{{stroke:#ef4444;animation:fl 2s linear infinite}}
.f-orange{{stroke:#F97316;animation:fl 2.5s linear infinite}}
.f-yellow{{stroke:#facc15;animation:fl 3s linear infinite}}
.f-green{{stroke:#22C55E;animation:fl 2.2s linear infinite}}
.f-blue{{stroke:#38bdf8;animation:fl 1.8s linear infinite}}
@keyframes fl{{0%{{stroke-dashoffset:0}}100%{{stroke-dashoffset:-72}}}}
#title-bar{{position:absolute;top:0;left:0;right:0;padding:10px 18px;background:#050e1fff;border-bottom:1px solid #0f2240;display:flex;align-items:center;justify-content:space-between;z-index:50}}
#title-bar h1{{font-size:12px;font-weight:700;color:#7dd3fc;letter-spacing:1.3px}}
#step-lbl{{font-size:10.5px;color:#64748b;font-style:italic}}
#legend{{position:absolute;top:58px;right:18px;background:#080f20e8;border:1px solid #0f2240;border-radius:8px;padding:9px 12px;font-size:9.5px;line-height:1.8;z-index:80;pointer-events:none}}
#legend div{{display:flex;align-items:center;gap:7px}}
.dot{{width:8px;height:8px;border-radius:50%;flex-shrink:0}}
#ctrls{{position:absolute;bottom:34px;left:50%;transform:translateX(-50%);display:flex;gap:9px;z-index:120;flex-wrap:wrap;justify-content:center;pointer-events:auto}}
.btn{{padding:8px 20px;border-radius:8px;border:1px solid #1e3a5f;background:#0a1628;color:#7dd3fc;font-size:11px;font-weight:700;cursor:pointer;transition:all .2s;letter-spacing:.45px}}
.btn:hover{{background:#1e3a5f;color:#e0f2fe;border-color:#38bdf8}}
.btn.playing{{border-color:#ef4444;color:#fca5a5;background:#1a0810}}
#pan-help{{position:absolute;left:14px;bottom:18px;z-index:80;font-size:10px;color:#7dd3fc88;background:#07162d;border:1px solid #14345c;border-radius:8px;padding:6px 10px;pointer-events:none}}
#tooltip{{position:fixed;background:#0d2040;border:1px solid #1e4080;border-radius:8px;padding:10px 14px;font-size:11px;max-width:280px;z-index:200;pointer-events:none;display:none;line-height:1.6;box-shadow:0 4px 20px #00000088;color:#dbeafe}}
#tooltip strong{{color:#7dd3fc;font-size:12px;display:block;margin-bottom:2px}}
</style></head><body>
<div id="viewport">
<div id="scene">
<div id="title-bar"><h1>SUPPLY CHAIN INTELLIGENCE — EVENT RISK PROPAGATION</h1>
<span id="step-lbl">Full propagation shown · Hover any node for details · Click ▶ AUTO PLAY for presentation mode</span></div>
<svg id="lines" viewBox="0 0 {W} {H}" preserveAspectRatio="none"
     style="position:absolute;top:0;left:0;width:{W}px;height:{H}px;overflow:visible">{edges_svg}
</svg>
{nodes_html}
</div>
<div id="legend">
  <div style="font-weight:700;color:#7dd3fc;margin-bottom:4px;">THREAD COLOURS</div>
  <div><span class="dot" style="background:#ef4444"></span> Red = High risk pathway</div>
  <div><span class="dot" style="background:#f97316"></span> Orange = Moderate risk</div>
  <div><span class="dot" style="background:#facc15"></span> Yellow = Low / indirect risk</div>
  <div><span class="dot" style="background:#22c55e"></span> Green = Opportunity</div>
  <div><span class="dot" style="background:#38bdf8"></span> Blue = Production / revenue impact</div>
</div>
<div id="ctrls">
  <button class="btn" id="btn-play">▶ AUTO PLAY</button>
  <button class="btn" id="btn-reset">↺ RESET</button>
  <button class="btn" id="btn-all">⊞ SHOW ALL</button>
  <button class="btn" id="btn-fit">⤢ FIT</button>
  <button class="btn" id="btn-zoom-in">＋</button>
  <button class="btn" id="btn-zoom-out">−</button>
  <button class="btn" id="btn-fs" title="Full screen">⛶ FULLSCREEN</button>
</div>
<div id="tooltip"></div>
<div id="pan-help">Drag to pan · Mouse wheel to zoom · FIT recentres the map</div>
</div>
<script>
const TIER_SEQ=[['event'],['HIGH','MEDIUM','LOW','saving'],['supplier','gap'],['plant'],['impact']];
const SL=[
  'Step 1 of 5 — Identifying raw materials exposed to this event',
  'Step 2 of 5 — Mapping impact on MSIL input costs',
  'Step 3 of 5 — Tracing impact to MSIL supplier factories',
  'Step 4 of 5 — Calculating production risk at each MSIL plant',
  'Step 5 of 5 — Estimating total financial impact on MSIL'
];
let tmr=null;

function showLayer(types,label){{
  types.forEach(function(t){{
    document.querySelectorAll('.nd[data-type="'+t+'"]').forEach(function(el){{el.classList.remove('hidden');}});
    document.querySelectorAll('.thread[data-totype="'+t+'"]').forEach(function(el){{el.classList.add('on');}});
  }});
  if(label) document.getElementById('step-lbl').textContent=label;
}}

function doReset(){{
  clearTimeout(tmr);
  document.querySelectorAll('.nd').forEach(function(el){{el.classList.add('hidden');}});
  document.querySelectorAll('.thread').forEach(function(el){{el.classList.remove('on');}});
  var btn=document.getElementById('btn-play');
  btn.classList.remove('playing');btn.textContent='▶ AUTO PLAY';
  document.getElementById('step-lbl').textContent='Click ▶ AUTO PLAY for presentation mode · Hover any node for details';
}}

function doAll(){{
  clearTimeout(tmr);
  TIER_SEQ.forEach(function(t,i){{showLayer(t,SL[i]);}});
  document.getElementById('step-lbl').textContent='Full propagation shown — hover nodes or edges for details';
  var btn=document.getElementById('btn-play');
  btn.classList.remove('playing');btn.textContent='▶ AUTO PLAY';
}}

function doPlay(){{
  doReset();
  var btn=document.getElementById('btn-play');
  btn.classList.add('playing');btn.textContent='⏸ PLAYING...';
  var i=0;
  function next(){{
    if(i<TIER_SEQ.length){{showLayer(TIER_SEQ[i],SL[i]);i++;tmr=setTimeout(next,2100);}}
    else{{btn.classList.remove('playing');btn.textContent='▶ AUTO PLAY';}}
  }}
  next();
}}

var tooltip=document.getElementById('tooltip');
function showTip(el){{
  var lbl=el.dataset.label||'';
  var det=(el.dataset.detail||'No detail available.').replace(/\\n/g,'<br>');
  tooltip.innerHTML='<strong>'+lbl+'</strong><br>'+det;
  tooltip.style.display='block';
}}
function moveTip(e){{
  var x=e.clientX+16,y=e.clientY-10;
  if(x+300>window.innerWidth) x=e.clientX-316;
  tooltip.style.left=x+'px';tooltip.style.top=y+'px';
}}
function hideTip(){{tooltip.style.display='none';}}

// Wire up node tooltips + click-to-reveal
document.querySelectorAll('.nd').forEach(function(el){{
  el.addEventListener('mouseenter',function(){{showTip(el);}});
  el.addEventListener('mousemove',moveTip);
  el.addEventListener('mouseleave',hideTip);
  el.addEventListener('click',function(){{
    var t=el.dataset.type||'event';
    var ti=TIER_SEQ.findIndex(function(arr){{return arr.indexOf(t)>=0;}});
    for(var i=0;i<=ti+1&&i<TIER_SEQ.length;i++) showLayer(TIER_SEQ[i],SL[i]);
  }});
}});

// Wire up edge tooltips
document.querySelectorAll('.thread').forEach(function(p){{
  p.addEventListener('mouseenter',function(ev){{
    var r=p.getAttribute('data-reason')||'';
    tooltip.innerHTML='<strong>Why this link</strong>'+(r?'<br>'+r:'');
    tooltip.style.display='block';moveTip(ev);
  }});
  p.addEventListener('mousemove',moveTip);
  p.addEventListener('mouseleave',hideTip);
}});

document.getElementById('btn-play').addEventListener('click',doPlay);
document.getElementById('btn-reset').addEventListener('click',doReset);
document.getElementById('btn-all').addEventListener('click',doAll);
const viewport=document.getElementById('viewport');
const scene=document.getElementById('scene');
const SCENE_W={W};
const SCENE_H={H};
let scale=1, tx=0, ty=0, dragging=false, sx=0, sy=0, stx=0, sty=0;

function applyPanZoom(){{
  scene.style.transform='translate('+tx+'px,'+ty+'px) scale('+scale+')';
}}
function fitGraph(){{
  var vw=viewport.clientWidth||SCENE_W;
  var vh=viewport.clientHeight||{VIEW_H};
  var controlReserve=108;
  scale=Math.min(1.02, Math.max(0.42, Math.min((vw-38)/SCENE_W, (vh-controlReserve-32)/SCENE_H)));
  tx=Math.max(12, (vw-SCENE_W*scale)/2);
  ty=Math.max(12, (vh-controlReserve-SCENE_H*scale)/2);
  applyPanZoom();
}}
function zoomAt(factor, cx, cy){{
  var old=scale;
  scale=Math.max(0.45, Math.min(1.8, scale*factor));
  var rect=viewport.getBoundingClientRect();
  var px=(cx-rect.left-tx)/old;
  var py=(cy-rect.top-ty)/old;
  tx=cx-rect.left-px*scale;
  ty=cy-rect.top-py*scale;
  applyPanZoom();
}}
viewport.addEventListener('mousedown',function(e){{
  if(e.target.closest('.btn')||e.target.closest('.nd')) return;
  dragging=true;viewport.classList.add('dragging');sx=e.clientX;sy=e.clientY;stx=tx;sty=ty;
}});
window.addEventListener('mousemove',function(e){{
  if(!dragging) return;
  tx=stx+(e.clientX-sx);ty=sty+(e.clientY-sy);applyPanZoom();
}});
window.addEventListener('mouseup',function(){{dragging=false;viewport.classList.remove('dragging');}});
viewport.addEventListener('wheel',function(e){{
  e.preventDefault();
  zoomAt(e.deltaY<0?1.12:0.88,e.clientX,e.clientY);
}},{{passive:false}});

document.getElementById('btn-fit').addEventListener('click',fitGraph);
document.getElementById('btn-zoom-in').addEventListener('click',function(){{zoomAt(1.15,viewport.getBoundingClientRect().left+viewport.clientWidth/2,viewport.getBoundingClientRect().top+viewport.clientHeight/2);}});
document.getElementById('btn-zoom-out').addEventListener('click',function(){{zoomAt(0.87,viewport.getBoundingClientRect().left+viewport.clientWidth/2,viewport.getBoundingClientRect().top+viewport.clientHeight/2);}});
document.getElementById('btn-fs').addEventListener('click',function(){{
  if(document.fullscreenElement){{
    document.exitFullscreen();
    viewport.classList.remove('fullscreen-mode');
    this.textContent='⛶ FULLSCREEN';
    setTimeout(fitGraph,80);
    return;
  }}
  var btn=this;
  function fallback(){{
    viewport.classList.toggle('fullscreen-mode');
    btn.textContent=viewport.classList.contains('fullscreen-mode')?'✕ EXIT':'⛶ FULLSCREEN';
    setTimeout(fitGraph,80);
  }}
  if(viewport.requestFullscreen){{
    viewport.requestFullscreen().then(function(){{btn.textContent='✕ EXIT';setTimeout(fitGraph,120);}}).catch(fallback);
  }} else {{
    fallback();
  }}
}});
document.addEventListener('fullscreenchange',function(){{
  if(!document.fullscreenElement){{
    viewport.classList.remove('fullscreen-mode');
    document.getElementById('btn-fs').textContent='⛶ FULLSCREEN';
  }}
  setTimeout(fitGraph,80);
}});
window.addEventListener('resize',fitGraph);

// Show all nodes immediately — zero JS timing dependency, all positions pre-baked in HTML
fitGraph();
doAll();
</script></body></html>"""


# ═══════════════════════════════════════════════════════════════════════════
# SIDEBAR
# ═══════════════════════════════════════════════════════════════════════════
llm_sidebar_label = "Gemini active" if os.environ.get("GOOGLE_API_KEY") else "Template fallback"
PERCENTILE_HELP_MD = ""  # removed — scenario labels now use plain language (Base Case / Adverse / Optimistic)
SCENARIO_RANGE_HELP = (
    "Scenario range: Best/Optimistic = better-than-expected case, "
    "Most likely/Base Case = central estimate, Worst/Adverse = severe but plausible downside."
)
NAV_OPTIONS = [
    "Daily Intelligence",
    "Event Impact Scorer",
    "12-Week Risk Outlook",
    "Commodity Forecasts",
    "Daily Alerts",
    "Validation Lab",
]
PAGE_NAMES = [opt.split("  ", 1)[1] if "  " in opt else opt for opt in NAV_OPTIONS]
PAGE_BY_SLUG = {page_slug(name): name for name in PAGE_NAMES}


def _find_daily_event(event_id: str) -> dict | None:
    if not event_id:
        return None
    try:
        daily = get_live_bundle(force=False).get("daily", {})
    except Exception:
        return None
    for bucket in ("previous_day_events", "last_7_days_events"):
        for event in daily.get(bucket, []) or []:
            if str(event.get("id")) == str(event_id):
                return event
    return None


_query_page = st.query_params.get("page", "")
if isinstance(_query_page, list):
    _query_page = _query_page[0] if _query_page else ""
if _query_page and _query_page in PAGE_BY_SLUG:
    _page_from_query = PAGE_BY_SLUG[_query_page]
    st.session_state["_active_tab"] = _page_from_query
st.session_state.setdefault("_active_tab", "Daily Intelligence")
# Older builds stored the sidebar radio value in this stable key. The current
# build derives the sidebar selection from the URL/page each run so custom
# drawer links and Streamlit's radio widget cannot fight each other.
st.session_state.pop("_sidebar_nav", None)

_query_event_id = st.query_params.get("daily_event_id", "")
if isinstance(_query_event_id, list):
    _query_event_id = _query_event_id[0] if _query_event_id else ""
if _query_event_id and st.session_state.get("_loaded_daily_event_id") != _query_event_id:
    _daily_event = _find_daily_event(_query_event_id)
    if _daily_event:
        _form_prefill = selected_event_to_form(_daily_event)
        for _k, _v in _form_prefill.items():
            st.session_state[_k] = _v
        st.session_state["_prefill_description_marker"] = _form_prefill.get("event_description", "")
        st.session_state["_active_tab"] = "Event Impact Scorer"
        st.session_state["_loaded_daily_event_id"] = _query_event_id

with st.sidebar:
    import base64 as _b64
    _logo_path = os.path.join(ROOT, "Maruti-Suzuki-Logo-png.png")
    if not os.path.exists(_logo_path):
        _logo_path = os.path.join(ROOT, "logo.png")
    if not os.path.exists(_logo_path):
        _logo_path = os.path.join(ROOT, "maruti_logo.png")
    _logo_b64 = ""
    if os.path.exists(_logo_path):
        with open(_logo_path, "rb") as _lf:
            _logo_b64 = _b64.b64encode(_lf.read()).decode()
    _logo_html = (
        f'<div style="display:inline-block;background:transparent;border-radius:8px;'
        f'padding:0;box-shadow:none">'
        f'<img src="data:image/png;base64,{_logo_b64}" '
        f'style="height:56px;width:56px;object-fit:cover;border-radius:8px;display:block"></div>'
        if _logo_b64 else
        '<span></span>'
    )
    st.markdown(f"""
    <div style="padding:14px 10px 10px">
      <div style="margin-bottom:12px;padding-bottom:12px;border-bottom:1px solid rgba(255,255,255,0.18)">
        {_logo_html}
        <div style="margin-top:8px;font-size:0.95rem;font-weight:900;color:#FFFFFF;letter-spacing:1.1px">
          SUPPLY CHAIN INTELLIGENCE
        </div>
        <div style="margin-top:4px;font-size:0.66rem;font-weight:600;color:rgba(255,255,255,0.6)">
          Maruti Suzuki case study · public data only
        </div>
      </div>
      <div style="font-size:0.7rem;font-weight:700;color:rgba(255,255,255,0.72);
                  letter-spacing:0.8px;text-transform:uppercase;margin-bottom:8px">
        Early Warning System
      </div>
      <div style="font-size:0.62rem;font-weight:700;text-transform:uppercase;letter-spacing:1px;
                  color:rgba(255,255,255,0.48);margin-bottom:8px;margin-top:12px">Navigate</div>
    </div>
    """, unsafe_allow_html=True)

    _sel = st.session_state.get("_active_tab", "Daily Intelligence")
    _si = 0
    for _xi, _xo in enumerate(NAV_OPTIONS):
        if (_xo.split("  ", 1)[1] if "  " in _xo else _xo) == _sel:
            _si = _xi; break
    _sb_sel = st.radio("Navigate to", NAV_OPTIONS, index=_si,
                       label_visibility="collapsed", key=f"_sidebar_nav_{page_slug(_sel)}")
    page = _sb_sel.split("  ", 1)[1] if "  " in _sb_sel else _sb_sel
    st.session_state["_active_tab"] = page
    if st.query_params.get("page", "") != page_slug(page):
        st.query_params["page"] = page_slug(page)

    st.markdown(f"""
    <div style="margin-top:20px;padding:0 8px">
      <div style="height:1px;background:rgba(255,255,255,0.14);margin-bottom:14px"></div>
      <div style="font-size:0.7rem;color:rgba(255,255,255,0.58);line-height:2">
        Model: <span style="color:rgba(255,255,255,0.82)">Phase7-v1.1</span><br>
        Narrative: <span style="color:rgba(255,255,255,0.82)">{llm_sidebar_label}</span><br>
        Updated: <span style="color:rgba(255,255,255,0.82)">{datetime.today().strftime('%d %b %Y')}</span><br>
        Validation: <span style="color:#86EFAC">339 scenario checks ✓</span>
      </div>
      <div style="margin-top:16px;padding:10px 12px;background:rgba(255,255,255,0.08);
           border:1px solid rgba(255,255,255,0.12);border-radius:8px;
           font-size:0.68rem;color:rgba(255,255,255,0.72);line-height:1.6">
        ⚠ Estimates based on public data only. Not verified internal MSIL figures.
      </div>
      <div style="margin-top:10px;padding:8px 12px;background:rgba(255,255,255,0.06);
           border-radius:8px;font-size:0.66rem;color:rgba(255,255,255,0.68);line-height:1.5">
        💡 Sidebar hidden? Click the <b style="color:#FFFFFF">&gt;</b> arrow on the left edge of the screen to reopen it.
      </div>
    </div>
    """, unsafe_allow_html=True)

# ── Force sidebar open if currently collapsed (runs once per session) ──────
# Streamlit 1.35+ persists sidebar state in the browser, so
# initial_sidebar_state="expanded" only helps on very first ever load.
# This JS injection uses window.parent to click the expand button if needed.
if not st.session_state.get("_sidebar_force_opened"):
    st.session_state["_sidebar_force_opened"] = True
    components.html("""
    <script>
    (function() {
        var SELECTORS = [
            '[data-testid="collapsedControl"]',
            'button[aria-label="Open sidebar navigation"]',
            'button[aria-label="Show sidebar navigation"]',
            '[data-testid="stSidebarToggleButton"]'
        ];
        function tryOpen() {
            var doc = window.parent.document;
            for (var i = 0; i < SELECTORS.length; i++) {
                var btn = doc.querySelector(SELECTORS[i]);
                if (btn) { btn.click(); return true; }
            }
            return false;
        }
        // Retry a few times as Streamlit loads async
        if (!tryOpen()) {
            setTimeout(tryOpen, 400);
            setTimeout(tryOpen, 900);
            setTimeout(tryOpen, 1800);
        }
    })();
    </script>
    """, height=0)

# Always provide our own sidebar recovery button. Streamlit's native collapsed
# control is version/browser-state dependent, so this gives users a fixed handle.
_drawer_nav_html = "".join(
    f'<a class="msil-drawer-nav" href="?page={page_slug(opt.split("  ", 1)[1] if "  " in opt else opt)}" '
    f'target="_top" data-page="{page_slug(opt.split("  ", 1)[1] if "  " in opt else opt)}">{opt}</a>'
    for opt in NAV_OPTIONS
)
_sidepanel_html = """
<script>
(function() {
  var BTN_ID = "msil-sidepanel-reopen";
  var CSS_ID = "msil-sidepanel-reopen-css";
  var DRAWER_ID = "msil-sidepanel-drawer";
  var SCRIM_ID = "msil-sidepanel-scrim";
  var LOGO_SRC = "data:image/png;base64,__LOGO_B64__";
  function install() {
    var doc = window.parent.document;
    var style = doc.getElementById(CSS_ID);
    if (!style) {
      style = doc.createElement("style");
      style.id = CSS_ID;
      doc.head.appendChild(style);
    }
    style.textContent =
        "#" + BTN_ID + "{position:fixed;left:10px;top:18px;z-index:2147483647;" +
        "background:#002060;color:#FFFFFF;border:1px solid #E31837;border-radius:7px;" +
        "width:38px;height:36px;padding:0;font:800 18px -apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;" +
        "display:flex;align-items:center;justify-content:center;line-height:1;" +
        "box-shadow:0 6px 18px rgba(0,0,0,.24);cursor:pointer;letter-spacing:.2px}" +
        "#" + BTN_ID + ":hover{background:#003087}" +
        "#" + SCRIM_ID + "{position:fixed;inset:0;background:rgba(0,0,0,.22);z-index:2147483645;display:none}" +
        "#" + DRAWER_ID + "{position:fixed;left:0;top:0;height:100vh;width:315px;z-index:2147483646;" +
        "background:#001A40;border-right:3px solid #E31837;box-shadow:8px 0 28px rgba(0,0,0,.28);" +
        "transform:translateX(-104%);transition:transform .2s ease;padding:22px 20px;box-sizing:border-box;" +
        "font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;color:#FFFFFF}" +
        "#" + DRAWER_ID + ",#" + DRAWER_ID + " div,#" + DRAWER_ID + " button,#" + DRAWER_ID + " a{color:#FFFFFF!important}" +
        "#" + DRAWER_ID + ".open{transform:translateX(0)}" +
        "#" + SCRIM_ID + ".open{display:block}" +
        "#" + DRAWER_ID + " .msil-logo-box{background:transparent;border-radius:8px;padding:0;display:inline-block;margin:10px 0 18px}" +
        "#" + DRAWER_ID + " img{height:64px;width:64px;object-fit:cover;border-radius:8px;display:block}" +
        "#" + DRAWER_ID + " .msil-drawer-title{font-weight:900;letter-spacing:.9px;font-size:15px;margin:4px 0 2px;color:#FFFFFF!important}" +
        "#" + DRAWER_ID + " .msil-drawer-sub{font-size:11px;color:rgba(255,255,255,.70)!important;font-weight:700;margin-bottom:24px}" +
        "#" + DRAWER_ID + " .msil-drawer-close{position:absolute;right:14px;top:12px;background:rgba(255,255,255,.10);color:#FFFFFF;border:1px solid rgba(255,255,255,.22);border-radius:6px;padding:5px 9px;cursor:pointer}" +
        "#" + DRAWER_ID + " .msil-drawer-nav{display:block;width:100%;text-align:left;background:transparent;color:rgba(255,255,255,.82)!important;text-decoration:none;border:0;border-left:3px solid transparent;border-radius:5px;padding:10px 10px;margin:2px 0;font-size:14px;font-weight:700;cursor:pointer;box-sizing:border-box}" +
        "#" + DRAWER_ID + " .msil-drawer-nav:hover{background:rgba(255,255,255,.10);color:#FFFFFF;border-left-color:#E31837}" +
        "#" + DRAWER_ID + " .msil-drawer-nav.active{background:rgba(255,255,255,.13);color:#FFFFFF!important;border-left-color:#E31837}" +
        "#" + DRAWER_ID + " .msil-drawer-nav.loading{background:rgba(255,255,255,.16);color:#FFFFFF!important;border-left-color:#75D7FF}" +
        "#" + DRAWER_ID + " .msil-drawer-note{position:absolute;left:20px;right:20px;bottom:20px;font-size:11px;line-height:1.45;color:rgba(255,255,255,.72)!important;background:rgba(255,255,255,.08);padding:10px;border-radius:7px}";
    if (!doc.getElementById(SCRIM_ID)) {
      var scrim = doc.createElement("div");
      scrim.id = SCRIM_ID;
      scrim.onclick = closeDrawer;
      doc.body.appendChild(scrim);
    }
    var drawer = doc.getElementById(DRAWER_ID);
    var drawerWasOpen = drawer && drawer.classList.contains("open");
    if (!drawer) {
      drawer = doc.createElement("aside");
      drawer.id = DRAWER_ID;
      doc.body.appendChild(drawer);
    }
    drawer.innerHTML =
      '<button type="button" class="msil-drawer-close">✕</button>' +
      (LOGO_SRC.length > 30 ? '<div class="msil-logo-box"><img src="' + LOGO_SRC + '"></div>' : '') +
      '<div class="msil-drawer-title">SUPPLY CHAIN INTELLIGENCE</div>' +
      '<div class="msil-drawer-sub">Early Warning System</div>' +
      '<div>__DRAWER_NAV__</div>' +
      '<div class="msil-drawer-note">Public-data estimates only. Use this panel when the native Streamlit sidebar is hidden.</div>';
    if (drawerWasOpen) drawer.classList.add("open");
    drawer.querySelector(".msil-drawer-close").onclick = closeDrawer;
    var currentSlug = new URL(window.parent.location.href).searchParams.get("page") || "daily-intelligence";
    Array.prototype.slice.call(drawer.querySelectorAll(".msil-drawer-nav")).forEach(function(nav) {
      var slug = nav.getAttribute("data-page") || "daily-intelligence";
      nav.setAttribute("aria-label", "Open " + nav.textContent.trim());
      if (slug === currentSlug) nav.classList.add("active");
      // Do not preventDefault here. These must remain real links even if the
      // injected Streamlit component is remounted while the drawer is open.
      nav.addEventListener("click", function() {
        nav.classList.add("loading");
        nav.textContent = "Opening " + nav.textContent.trim() + "...";
      }, {once:true});
    });
    var btn = doc.getElementById(BTN_ID);
    if (!btn) {
      btn = doc.createElement("button");
      btn.id = BTN_ID;
      btn.type = "button";
      doc.body.appendChild(btn);
    }
    btn.textContent = "☰";
    btn.setAttribute("aria-label", "Open side panel");
    btn.setAttribute("title", "Open side panel");
    function sidebarIsOpen() {
      var sb = doc.querySelector('[data-testid="stSidebar"]');
      if (!sb) return false;
      var rect = sb.getBoundingClientRect();
      return rect && rect.width > 160 && rect.right > 120;
    }
    function updateButtonVisibility() {
      var btn = doc.getElementById(BTN_ID);
      var drawer = doc.getElementById(DRAWER_ID);
      if (!btn) return;
      if ((drawer && drawer.classList.contains("open")) || sidebarIsOpen()) {
        btn.style.display = "none";
      } else {
        btn.style.display = "flex";
      }
    }
    function openDrawer() {
      var drawer = doc.getElementById(DRAWER_ID);
      var scrim = doc.getElementById(SCRIM_ID);
      if (drawer) drawer.classList.add("open");
      if (scrim) scrim.classList.add("open");
      var btn = doc.getElementById(BTN_ID);
      if (btn) btn.style.display = "none";
    }
    function closeDrawer() {
      var drawer = doc.getElementById(DRAWER_ID);
      var scrim = doc.getElementById(SCRIM_ID);
      if (drawer) drawer.classList.remove("open");
      if (scrim) scrim.classList.remove("open");
      updateButtonVisibility();
    }
    btn.onclick = openDrawer;
    updateButtonVisibility();
    window.parent.addEventListener("resize", updateButtonVisibility);
    setInterval(updateButtonVisibility, 1200);
  }
  install();
  setTimeout(install, 800);
  setTimeout(install, 2000);
})();
</script>
""".replace("__LOGO_B64__", _logo_b64).replace("__DRAWER_NAV__", _drawer_nav_html)
components.html(_sidepanel_html, height=0)

if _logo_b64:
    st.markdown(f"""
    <div class="msil-topbar" style="display:flex;align-items:center;gap:14px;margin:4px 0 14px 0;
                padding:8px 14px;background:#002060;border:1px solid #003087;
                border-left:4px solid #E31837;border-radius:6px;box-shadow:0 1px 6px rgba(0,26,64,0.08)">
      <img src="data:image/png;base64,{_logo_b64}" style="height:46px;width:46px;object-fit:cover;border-radius:7px;display:block">
      <div style="font-size:0.92rem;font-weight:900;color:#FFFFFF;letter-spacing:0.8px">
        MARUTI SUZUKI
      </div>
      <div style="height:24px;width:1px;background:rgba(255,255,255,0.28)"></div>
      <div class="msil-topbar-sub" style="font-size:0.82rem;font-weight:700;color:rgba(255,255,255,0.82)">
        Supply Chain Intelligence
      </div>
    </div>
    """, unsafe_allow_html=True)
install_midnight_refresh_timer()


def render_daily_event_cards(events: list[dict], prefix: str, max_items: int = 12) -> list[dict]:
    """Render daily intelligence event cards and return operator-selected events."""
    selected = []
    if not events:
        st.info("No public events were available in this cache. Check network access or refresh the live cache.")
        return selected
    for i, ev in enumerate(events[:max_items], 1):
        rec = ev.get("recommendation", "Watchlist")
        rec_cls = "tp-high" if rec == "Important to MSIL" else ("tp-med" if rec == "Watchlist" else "tp-info")
        title = ev.get("title", "Untitled event")
        card_cls, signal_label, signal_cls = daily_signal_style(ev)
        event_date = display_date(ev.get("date"))
        event_type_label = ev.get("event_type", "").replace("_", " ").title()
        source_label = ev.get("source_domain", "public feed")
        geography = ev.get("geography", "Global")
        why = ev.get("why_msil", "")
        key = f"{prefix}_select_{ev.get('id', i)}"
        default = bool(ev.get("system_selected"))
        with st.container(border=True):
            c1, c2 = st.columns([0.72, 0.28])
            with c1:
                st.markdown(
                    f"""
                    <div class="daily-news-card {card_cls}">
                      <div class="daily-news-title">
                        {i}. {html.escape(title)}&nbsp; {tag(html.escape(rec), rec_cls)}
                      </div>
                      <div class="daily-news-meta">
                        <span class="{signal_cls}">{html.escape(signal_label)}</span>
                        &nbsp;·&nbsp; Event date: {html.escape(event_date)}
                        &nbsp;·&nbsp; Geography: {html.escape(str(geography))}
                        &nbsp;·&nbsp; Type: {html.escape(event_type_label)}
                        &nbsp;·&nbsp; Articles: {int(ev.get('num_articles', 0) or 0)}
                        &nbsp;·&nbsp; Source: {html.escape(str(source_label))}
                      </div>
                      <div class="daily-news-why">{html.escape(str(why))}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
            with c2:
                st.metric(
                    "MSIL score",
                    f"{ev.get('msil_relevance_score', 0):.2f}",
                    help=(
                        "0 to 1 screening score for MSIL relevance. It combines source relevance, "
                        "auto/supplier/commodity/geography signals, and whether the event has a "
                        "direct mechanism. It is for ranking, not a final audited probability."
                    ),
                )
                p50 = float(ev.get("p50_revenue_impact_inr_cr", 0) or 0)
                opportunity = float(ev.get("opportunity_revenue_inr_cr", 0) or 0)
                if not ev.get("impact_quantified") and not (p50 or opportunity):
                    st.metric("Impact estimate", "Review")
                elif opportunity > p50:
                    st.metric("Opportunity", f"₹{opportunity:,.0f} Cr")
                else:
                    st.metric("Base impact", f"₹{p50:,.0f} Cr")
            cc1, cc2, cc3 = st.columns([0.32, 0.34, 0.34])
            with cc1:
                chosen = st.checkbox("Important for MSIL", value=default, key=key)
            with cc2:
                _event_id = quote(str(ev.get("id", i)), safe="")
                st.link_button(
                    "Assess this event",
                    f"?page=event-impact-scorer&daily_event_id={_event_id}",
                    use_container_width=True,
                )
            with cc3:
                src = ev.get("source_url", "")
                if src:
                    st.link_button("Open source", src, use_container_width=True)
            if chosen:
                selected.append(ev)
    return selected


# ═══════════════════════════════════════════════════════════════════════════
# PAGE 0 — DAILY INTELLIGENCE LANDING
# ═══════════════════════════════════════════════════════════════════════════
if page == "Daily Intelligence":
    _h1, _hhelp = st.columns([0.96, 0.04])
    with _h1:
        st.markdown('<div class="page-title">Daily Intelligence</div>', unsafe_allow_html=True)
    with _hhelp:
        section_help_button(
            "daily_intelligence",
            "Daily Intelligence",
            "The first-screen monitor. It refreshes public news/event data once per India day, ranks previous-day and last-7-days events, and lets the operator override what should be assessed for MSIL.",
        )
    st.markdown('<div class="page-sub">Previous-day and last-7-days public events ranked for automobile/MSIL relevance before manual assessment.</div>', unsafe_allow_html=True)

    update_status = render_public_data_update_control()
    render_cxo_preflight_panel()
    if update_status.get("status") == "running":
        bundle = get_live_bundle()
    else:
        bundle = ensure_live_bundle("Daily Intelligence", force=False)
    daily = bundle.get("daily", {})
    manifest = bundle.get("manifest", {})

    k1, k2, k3, k4 = st.columns(4)
    with k1:
        cache_key = manifest.get("cache_date", today_key())
        st.metric("Cache date (India)", display_date(cache_key))
        st.caption(f"Raw cache key: {cache_key}")
    with k2:
        st.metric("Previous-day events", len(daily.get("previous_day_events", [])))
    with k3:
        st.metric("7-day candidates", len(daily.get("last_7_days_events", [])))
    with k4:
        st.metric("Live fetch", "OK" if daily.get("live_fetch_ok") else "Fallback")
    st.caption(f"Source: {daily.get('source', 'public data cache')} · Generated: {daily.get('generated_at', manifest.get('generated_at', ''))}")
    curated_count = int(daily.get("curated_article_count") or 0)
    if curated_count:
        st.caption(f"Curated newspaper/business articles checked today: {curated_count}")
    elif "curated" in str(daily.get("source", "")).lower():
        st.warning(
            "Curated newspaper/business source search returned no articles. "
            "Use the update button again when network access is available; otherwise this page is relying mainly on the public event feed."
        )

    refresh_report_path = os.path.join(ROOT, "05_Knowledge_Graph", "processed", "reports", "data_refresh_latest.json")
    if os.path.exists(refresh_report_path):
        try:
            with open(refresh_report_path, "r", encoding="utf-8") as _f:
                refresh_report = json.load(_f)
            freshness_rows = refresh_report.get("freshness", [])
            stale_count = sum(1 for r in freshness_rows if r.get("status") in {"STALE", "MISSING"})
            with st.expander(
                f"Public data freshness — {refresh_report.get('overall_status', 'CHECK')} "
                f"({stale_count} stale/missing)",
                expanded=stale_count > 0,
            ):
                st.caption(f"Last refresh report: {refresh_report.get('generated_at', '')}")
                if freshness_rows:
                    _fresh_df = pd.DataFrame(freshness_rows)
                    _show_cols = [
                        c for c in [
                            "dataset", "status", "data_max_date", "data_age_days",
                            "file_age_days", "freshness_threshold_days"
                        ] if c in _fresh_df.columns
                    ]
                    st.markdown(
                        wrapped_table(
                            _fresh_df[_show_cols],
                            widths={
                                "dataset": "34%",
                                "status": "14%",
                                "data_max_date": "16%",
                                "data_age_days": "12%",
                                "file_age_days": "12%",
                                "freshness_threshold_days": "12%",
                            },
                        ),
                        unsafe_allow_html=True,
                    )
                st.caption(
                    "Daily event monitoring can be fresh even when structural datasets are older. "
                    "Use UPDATE_ALL_DATA to refresh public source tables and rebuild the knowledge graph."
                )
        except Exception as _fresh_err:
            st.caption(f"Freshness report could not be read: {_fresh_err}")

    st.markdown(sec("Previous day — events to review"), unsafe_allow_html=True)
    prev_selected = render_daily_event_cards(daily.get("previous_day_events", []), "prev", max_items=10)

    st.markdown(sec("Last 7 days — continuing watchlist"), unsafe_allow_html=True)
    weekly_selected = render_daily_event_cards(daily.get("last_7_days_events", []), "week", max_items=14)

    selected_events = prev_selected or weekly_selected
    cta1, cta2 = st.columns([0.5, 0.5])
    with cta1:
        if st.button("Assess first selected event", type="primary", use_container_width=True, disabled=not selected_events):
            ev = selected_events[0]
            _form_prefill = selected_event_to_form(ev)
            for k, v in _form_prefill.items():
                st.session_state[k] = v
            st.session_state["_prefill_description_marker"] = _form_prefill.get("event_description", "")
            st.session_state["_active_tab"] = "Event Impact Scorer"
            st.query_params["page"] = "event-impact-scorer"
            st.rerun()
    with cta2:
        if st.button("Open manual event scorer", use_container_width=True):
            st.session_state["_active_tab"] = "Event Impact Scorer"
            st.query_params["page"] = "event-impact-scorer"
            st.rerun()

# ═══════════════════════════════════════════════════════════════════════════
# PAGE 1 — EVENT IMPACT SCORER
# ═══════════════════════════════════════════════════════════════════════════
if page == "Event Impact Scorer":

    # ── Page title ──
    st.markdown('<div class="page-title">Event Impact Scorer</div>', unsafe_allow_html=True)
    st.markdown('<div class="page-sub">Describe any supply chain event and get a complete management assessment of its impact on MSIL</div>', unsafe_allow_html=True)

    # ── Input form — management-friendly ──
    st.session_state.setdefault("event_description", "Iran attacks Israel; Strait of Hormuz shipping disrupted")
    with st.container(border=True):
        st.markdown("##### What happened?")
        event_description = st.text_area(
            "event_desc_label",
            key="event_description",
            height=82,
            placeholder="Describe the event in plain English — e.g. 'Crude oil prices spike 40% due to Middle East conflict'",
            label_visibility="collapsed",
        )

        # Auto-detect event type — keyword-based (instant).
        # If LLM corrected the classification on a previous submit,
        # those corrections become the new defaults until description changes.
        auto_type = auto_detect_type(event_description)
        _prefill_active = st.session_state.get("_prefill_description_marker") == event_description
        if _prefill_active and st.session_state.get("_prefill_event_type"):
            auto_type = st.session_state.get("_prefill_event_type")
        auto_geography = auto_detect_geography(event_description, auto_type)
        if _prefill_active and st.session_state.get("_prefill_geography"):
            auto_geography = st.session_state.get("_prefill_geography")
        # LLM is advisory only. Hidden session corrections are intentionally
        # not applied because scoring must use visible deterministic inputs.
        st.session_state.pop("_llm_type_correction", None)
        st.session_state.pop("_llm_geo_correction", None)
        auto_label = EVENT_LABELS_INV.get(auto_type, auto_type)
        auto_commodity = auto_detect_commodity(event_description)
        if _prefill_active and st.session_state.get("_prefill_commodity"):
            auto_commodity = st.session_state.get("_prefill_commodity")
        auto_severity = auto_estimate_severity(event_description, auto_type)
        if _prefill_active and st.session_state.get("_prefill_severity"):
            auto_severity = st.session_state.get("_prefill_severity")

        # Visible scoring-input state. Gemini corrections are applied only via
        # explicit user action; the pending payload is consumed before widgets
        # are instantiated so Streamlit can safely update widget-backed keys.
        _input_sig = normalize_event_text(event_description)
        _default_event_label = auto_label if auto_label in EVENT_TYPE_OPTIONS else list(EVENT_TYPE_OPTIONS.keys())[0]
        _pending_apply = st.session_state.pop("_pending_gemini_apply", None)
        if st.session_state.get("_event_input_signature") != _input_sig:
            st.session_state["_event_input_signature"] = _input_sig
            st.session_state["event_geography_input"] = auto_geography
            st.session_state["event_commodity_input"] = auto_commodity
            st.session_state["event_category_label"] = _default_event_label
            st.session_state.pop("_gemini_validation", None)
            st.session_state.pop("_gemini_validation_sig", None)

        if _pending_apply and _pending_apply.get("sig") == _input_sig:
            if _pending_apply.get("event_geography_input"):
                st.session_state["event_geography_input"] = _pending_apply["event_geography_input"]
            if "event_commodity_input" in _pending_apply:
                st.session_state["event_commodity_input"] = _pending_apply.get("event_commodity_input", "")
            if _pending_apply.get("event_category_label") in EVENT_TYPE_OPTIONS:
                st.session_state["event_category_label"] = _pending_apply["event_category_label"]
            st.session_state["_gemini_applied_sig"] = _input_sig

        st.session_state.setdefault("event_geography_input", auto_geography)
        st.session_state.setdefault("event_commodity_input", auto_commodity)
        if st.session_state.get("event_category_label") not in EVENT_TYPE_OPTIONS:
            st.session_state["event_category_label"] = _default_event_label

        selected_type_for_defaults = EVENT_TYPE_OPTIONS.get(
            st.session_state.get("event_category_label", _default_event_label),
            auto_type,
        )

        col_sev, col_adv = st.columns([1, 1])
        with col_sev:
            sev_labels = ["Auto-estimate from event"] + list(SEV_OPTIONS.keys())
            sev_label = st.selectbox(
                "Seriousness",
                sev_labels,
                index=0,
                help="Leave this on auto unless you have management judgement that the event is unusually mild or severe.",
            )
            severity = auto_estimate_severity(event_description, selected_type_for_defaults) if sev_label == "Auto-estimate from event" else SEV_OPTIONS[sev_label]
            st.caption(f"Using severity: {severity}")

        with col_adv:
            # Smart duration picker — plain English labels, auto-suggestion by event type
            _DURATION_OPTIONS = {
                "1–2 weeks (short disruption)":        2,
                "3–4 weeks (one month)":               4,
                "1–3 months (medium-term)":            8,
                "3–6 months (sustained impact)":       16,
                "6–12 months (structural / policy)":   26,
                "12+ months (long-term / permanent)":  52,
            }
            # Auto-suggest default duration based on detected event type
            _DURATION_DEFAULTS = {
                "geopolitical_instability":  "3–6 months (sustained impact)",
                "port_disruption":           "3–4 weeks (one month)",
                "supplier_failure":          "1–3 months (medium-term)",
                "labor_disruption":          "3–4 weeks (one month)",
                "natural_disaster":          "1–3 months (medium-term)",
                "commodity_price_shock":     "6–12 months (structural / policy)",
                "currency_macro_shock":      "6–12 months (structural / policy)",
                "regulatory_tax_change":     "12+ months (long-term / permanent)",
                "government_policy":         "12+ months (long-term / permanent)",
                "logistics_disruption":      "1–2 weeks (short disruption)",
                "armed_conflict":            "3–6 months (sustained impact)",
            }
            _auto_dur_label = _DURATION_DEFAULTS.get(selected_type_for_defaults, "1–3 months (medium-term)")
            if _prefill_active and st.session_state.get("_prefill_duration_weeks"):
                try:
                    _prefill_weeks = int(st.session_state.get("_prefill_duration_weeks"))
                    _auto_dur_label = min(
                        _DURATION_OPTIONS,
                        key=lambda label: abs(_DURATION_OPTIONS[label] - _prefill_weeks),
                    )
                except Exception:
                    pass
            _dur_keys = list(_DURATION_OPTIONS.keys())
            _dur_default_idx = _dur_keys.index(_auto_dur_label) if _auto_dur_label in _dur_keys else 2
            _dur_label = st.selectbox(
                "How long will this last?",
                _dur_keys,
                index=_dur_default_idx,
                help="Auto-suggested based on event type. For petrol price changes, tax policy, or structural shifts, choose 6 months+.",
            )
            duration_weeks = _DURATION_OPTIONS[_dur_label]

        # Initialise with auto-detected defaults so they always exist
        # (st.expander always executes its body even when collapsed, so the
        #  text_input/selectbox below will override these on every run)
        geography  = st.session_state.get("event_geography_input", auto_geography)
        commodity  = st.session_state.get("event_commodity_input", auto_commodity)
        event_type = EVENT_TYPE_OPTIONS.get(st.session_state.get("event_category_label", _default_event_label), auto_type)

        # Advanced options — collapsed by default
        with st.expander("⚙  Advanced options — geography, raw material, event category override", expanded=False):
            adv1, adv2, adv3 = st.columns(3)
            with adv1:
                geography = st.text_input("Where is it happening?", key="event_geography_input")
            with adv2:
                commodity = st.text_input(
                    "Raw material affected (if known)",
                    key="event_commodity_input",
                    placeholder="crude_oil, steel, aluminium…",
                )
            with adv3:
                override_label = st.selectbox(
                    "Event category (auto-detected — override if needed)",
                    list(EVENT_TYPE_OPTIONS.keys()),
                    key="event_category_label",
                )
                event_type = EVENT_TYPE_OPTIONS[override_label]

        # Show auto-detected type as a hint
        st.markdown(
            f'Auto-detected event category: <span class="det-tag">📌 {auto_label}</span>'
            f'<span style="font-size:0.72rem;color:var(--dim);margin-left:8px">'
            f'(override in Advanced options above if incorrect)</span>',
            unsafe_allow_html=True,
        )

        gemini_ready = bool(os.environ.get("GOOGLE_API_KEY"))
        gcol1, gcol2 = st.columns([0.26, 0.74])
        with gcol1:
            validate_btn = st.button(
                "Validate with Gemini",
                key="gemini_validate_inputs",
                use_container_width=True,
                disabled=not gemini_ready or not event_description.strip(),
                help="Ask Gemini to check the visible category, geography, and material before scoring.",
            )
        with gcol2:
            st.caption(
                "Gemini is used as an input validator here. It can recommend corrections, "
                "but scoring uses only the visible fields after you apply them."
            )

        if validate_btn:
            with st.spinner("Gemini is checking category, geography, and material..."):
                try:
                    from narrative_engine import classify_event_llm
                    st.session_state["_gemini_validation"] = classify_event_llm(
                        event_description,
                        keyword_type=event_type,
                        keyword_geo=geography,
                    )
                    st.session_state["_gemini_validation_sig"] = _input_sig
                except Exception as _gemini_err:
                    st.session_state["_gemini_validation"] = {
                        "event_type": event_type,
                        "geography": geography,
                        "commodity": commodity,
                        "confidence": "low",
                        "reason": "",
                        "needs_human_review": True,
                        "source": "error_fallback",
                        "note": f"Gemini validation failed: {_gemini_err}",
                    }
                    st.session_state["_gemini_validation_sig"] = _input_sig

        if not gemini_ready:
            st.caption("Gemini validation is unavailable because GOOGLE_API_KEY is not configured.")

        llm_preview = st.session_state.get("_gemini_validation", {})
        if llm_preview and st.session_state.get("_gemini_validation_sig") == _input_sig:
            source = str(llm_preview.get("source", "unknown"))
            confidence = str(llm_preview.get("confidence", "medium")).title()
            reason = str(llm_preview.get("reason", "") or llm_preview.get("note", "") or "").strip()
            suggestions = llm_input_suggestions(llm_preview, event_type, geography, commodity)

            if source in {"keyword_fallback", "error_fallback"}:
                st.warning(llm_preview.get("note", "Gemini validation was not available; using visible inputs."))
            elif suggestions:
                st.info(
                    f"Gemini suggests reviewing {len(suggestions)} input field(s). "
                    f"Confidence: {confidence}. {reason}"
                )
                st.markdown(
                    wrapped_table(
                        [
                            {
                                "Field": s["field"],
                                "Current visible input": s["current"],
                                "Gemini suggestion": s["suggested"],
                            }
                            for s in suggestions
                        ],
                        columns=["Field", "Current visible input", "Gemini suggestion"],
                        widths={"Field": "22%", "Current visible input": "36%", "Gemini suggestion": "42%"},
                    ),
                    unsafe_allow_html=True,
                )
                if st.button("Apply Gemini suggestions to visible fields", key="apply_gemini_input_suggestions", use_container_width=True):
                    st.session_state["_pending_gemini_apply"] = pending_gemini_apply_payload(event_description, suggestions)
                    st.rerun()
            else:
                st.success(
                    f"Gemini agrees with the visible inputs. Confidence: {confidence}."
                    + (f" {reason}" if reason else "")
                )

    run_btn = st.button("🔍  Assess Impact on MSIL", type="primary", use_container_width=True)

    # ── Empty state before run ──
    if not run_btn:
        st.markdown("""
        <div class="no-results-state">
          <div class="nrs-icon">🏭</div>
          <div class="nrs-title">Ready to analyse any supply chain event</div>
          <div class="nrs-sub">
            Describe an event above — conflict, commodity price move, policy change, plant issue, competitor news —<br>
            and click <strong>Assess Impact on MSIL</strong> to get a full risk assessment.
          </div>
        </div>""", unsafe_allow_html=True)

    if run_btn:
        with st.spinner("Analysing event across MSIL's full supply chain…"):
            try:
                from scoring_engine import score_event_with_forecast
                from reasoning_engine import build_reasoning
                from narrative_engine import generate_narrative, classify_event_llm

                # ── Deterministic scoring inputs ─────────────────────────────
                # The business calculation must not depend on a generative API.
                # The visible form values below are the sole source of truth for
                # scoring. Gemini may advise, but it never silently rewrites the
                # data path used for impact numbers.
                final_type = event_type
                final_geo  = geography
                final_com  = commodity if commodity else None

                if (
                    st.session_state.get("_gemini_validation_sig") == normalize_event_text(event_description)
                    and st.session_state.get("_gemini_validation")
                ):
                    llm_cls = st.session_state.get("_gemini_validation", {})
                else:
                    llm_cls = classify_event_llm(
                        event_description,
                        keyword_type=event_type,
                        keyword_geo=geography,
                    )
                    st.session_state["_gemini_validation"] = llm_cls
                    st.session_state["_gemini_validation_sig"] = normalize_event_text(event_description)

                llm_suggestions = llm_input_suggestions(llm_cls, event_type, geography, commodity)
                if llm_suggestions and llm_cls.get("source") in {"llm", "llm_cached", "llm_disk_cached"}:
                    st.info(
                        "Gemini advisory: the API sees a possible mismatch in the visible inputs. "
                        "The score below still uses the visible form values; apply the suggestion and rerun "
                        "if you want Gemini's interpretation to become the scoring input."
                    )
                    st.markdown(
                        wrapped_table(
                            [
                                {
                                    "Field": s["field"],
                                    "Current visible input": s["current"],
                                    "Gemini suggestion": s["suggested"],
                                }
                                for s in llm_suggestions
                            ],
                            columns=["Field", "Current visible input", "Gemini suggestion"],
                            widths={"Field": "22%", "Current visible input": "36%", "Gemini suggestion": "42%"},
                        ),
                        unsafe_allow_html=True,
                    )
                    if st.button("Apply Gemini suggestions and rerun", key="apply_gemini_after_assessment", use_container_width=True):
                        st.session_state["_pending_gemini_apply"] = pending_gemini_apply_payload(event_description, llm_suggestions)
                        st.rerun()

                event_dict = {
                    "event_description":     event_description,
                    "event_type":            final_type,
                    "affected_geography":    final_geo,
                    "affected_commodity":    final_com,
                    "event_date":            datetime.today().strftime("%Y-%m-%d"),
                    "severity":              severity,
                    "expected_duration_weeks": duration_weeks,
                }
                result = score_event_with_forecast(event_dict, forecast_horizon_weeks=duration_weeks)
                result["llm_advisory"] = llm_cls
                narrative = generate_narrative(result)

                kn     = result["key_numbers"]
                mc     = result["monte_carlo"]
                rating = result["overall_risk_rating"]
                di     = result.get("demand_impact", {})
                ds     = result.get("decision_support", {})
                demand_positive = di.get("demand_direction") == "positive"

                # ── 1. Overall verdict banner ────────────────────────
                if demand_positive:
                    uplift_u_b = di.get("demand_uplift_units", 0)
                    uplift_r_b = di.get("demand_uplift_revenue_inr_cr", 0.0)
                    st.markdown(opportunity_card(uplift_r_b, uplift_u_b, di.get("demand_opportunity_note", "")), unsafe_allow_html=True)
                else:
                    st.markdown(risk_card(rating), unsafe_allow_html=True)
                st.markdown(engine_badge(narrative.get("engine", "unknown narrative engine")), unsafe_allow_html=True)
                api_state = api_status_payload(narrative.get("engine", ""))
                if narrative.get("api_error"):
                    st.warning(
                        "Gemini was unavailable for this run, so the board narrative used the local template. "
                        "The scoring, financial impact, propagation map, and action impact still ran locally."
                    )
                with st.expander("Gemini API status and free-tier load planning", expanded=False):
                    api_load = narrative.get("api_load", {}) or {}
                    prompt_chars = api_load.get("prompt_chars", 0)
                    max_tokens = api_load.get("max_output_tokens", 0)
                    timeout_s = api_load.get("timeout_seconds", 0)
                    if prompt_chars:
                        load_line = (
                            f"`{prompt_chars}` characters sent, "
                            f"`{max_tokens}` max output tokens, "
                            f"`{timeout_s}` second timeout"
                        )
                    else:
                        load_line = (
                            "No Gemini prompt was completed for this run; "
                            f"configured timeout `{timeout_s}` seconds."
                        )
                    st.markdown(
                        f"**Status:** {api_state['status']}  \n"
                        f"**Configured model:** `{api_state['model']}`  \n"
                        f"**Calls used for this assessment:** `{api_load.get('calls_this_assessment', api_state['calls_per_assessment'])}`  \n"
                        f"**Prompt/API load:** {load_line}  \n"
                        f"**Planning assumption:** about `{api_state['planning_rpm']}` Gemini calls/minute "
                        f"and `{api_state['planning_rpd']}` Gemini calls/day on free tier. "
                        "The exact quota is project/model specific and must be checked in Google AI Studio."
                    )
                    if narrative.get("api_error"):
                        st.warning(narrative.get("api_error"))
                    if narrative.get("cache_hit"):
                        st.success("Narrative reused from local cache, so no additional Gemini call was made.")
                    st.caption(
                        "The core scoring model runs locally. Gemini is used for visible input validation and board narrative wording, "
                        "so if the API is down, slow, or rate-limited, the assessment still completes using deterministic local inputs and template mode. "
                        f"Official Google rate-limit reference: {api_state['official_url']}"
                    )

                cxo_brief = ds.get("cxo_brief", {})
                cxo_rows = cxo_brief.get("questions", [])
                if cxo_rows:
                    st.markdown(sec("CXO decision brief — what, why, how, where, business, time"), unsafe_allow_html=True)
                    with st.container(border=True):
                        st.markdown(f"**Verdict:** {cxo_brief.get('verdict', 'Review required')}")
                        st.markdown(
                            wrapped_table(
                                cxo_rows,
                                columns=["Management question", "Answer"],
                                widths={"Management question": "18%", "Answer": "82%"},
                            ),
                            unsafe_allow_html=True,
                        )
                        st.caption(cxo_brief.get("validity_note", ""))

                # ── 2. Key numbers (KPIs) ────────────────────────────
                st.markdown(sec("Financial impact summary"), unsafe_allow_html=True)

                if demand_positive:
                    uplift_u = di.get("demand_uplift_units", 0)
                    uplift_r = di.get("demand_uplift_revenue_inr_cr", 0.0)
                    net = round(uplift_r - kn['revenue_impact_P50_inr_cr'], 1)
                    k1, k2, k3, k4 = st.columns(4)
                    with k1: st.markdown(kpi("Supply-side Revenue at Risk",  f"₹{kn['revenue_impact_P50_inr_cr']} Cr","Most likely","red"),unsafe_allow_html=True)
                    with k2: st.markdown(kpi("Demand Uplift Opportunity",    f"₹{uplift_r} Cr",f"~{uplift_u:,} additional vehicles","green"),unsafe_allow_html=True)
                    with k3: st.markdown(kpi("Worst-case Supply Risk",        f"₹{kn['revenue_impact_P90_inr_cr']} Cr","Rare (1-in-10) scenario","orange"),unsafe_allow_html=True)
                    with k4: st.markdown(kpi("Net Estimated Impact",          f"₹{net} Cr","Opportunity minus supply risk","blue"),unsafe_allow_html=True)
                    st.markdown(f"""<div class="risk-card rc-opp">
                      <div class="rc-icon">🚀</div>
                      <div>
                        <div class="rc-title rc-opp2">Demand Opportunity Detected</div>
                        <div class="rc-sub">{di.get("demand_opportunity_note","")}</div>
                      </div>
                    </div>""", unsafe_allow_html=True)
                else:
                    ka, kb, kc, kd = st.columns(4)
                    acc = "red" if kn['revenue_impact_P50_inr_cr'] > 300 else "orange"
                    with ka: st.markdown(kpi("Vehicles at Risk — Most Likely",  f"{kn['units_at_risk_P50']:,.0f}", "Monthly production impacted",  acc), unsafe_allow_html=True)
                    with kb: st.markdown(kpi("Revenue at Risk — Most Likely",   f"₹{kn['revenue_impact_P50_inr_cr']} Cr", f"{kn['pct_annual_revenue_P50']}% of annual revenue", acc), unsafe_allow_html=True)
                    with kc: st.markdown(kpi("Revenue at Risk — Worst Case",    f"₹{kn['revenue_impact_P90_inr_cr']} Cr", "Rare scenario (1-in-10)", "orange"), unsafe_allow_html=True)
                    with kd: st.markdown(kpi("EBITDA Impact — Most Likely",     f"₹{kn['ebitda_impact_P50_inr_cr']} Cr", "Profit impact estimate",    "blue"),  unsafe_allow_html=True)

                    if di.get("applicable") and di.get("demand_direction") == "negative":
                        with st.container(border=True):
                            st.markdown(f"""
                            🧑‍💼 **Customer Demand Impact (additional)**
                            This event also suppresses vehicle purchases.
                            Estimated **{di.get('total_units_at_risk',0):,} fewer vehicles** sold
                            over {di.get('duration_months',0)} months
                            → ₹{di.get('revenue_at_risk_inr_cr',0)} Crore additional revenue at risk on the demand side.
                            """)
                            # Per-model breakdown
                            model_impacts = di.get("model_impacts", {})
                            if model_impacts:
                                model_rows = sorted(
                                    [
                                        {
                                            "Model": m,
                                            "Demand impact": f"{v['demand_impact_score']*100:.1f}%",
                                            "Estimated vehicles at risk": f"{int(v['units_at_risk']):,}",
                                        }
                                        for m, v in model_impacts.items()
                                        if v.get("units_at_risk", 0) > 0
                                    ],
                                    key=lambda r: -float(r["Demand impact"].rstrip("%")),
                                )[:12]
                                if model_rows:
                                    st.markdown("**Which models are most affected?**")
                                    st.markdown(
                                        wrapped_table(
                                            model_rows,
                                            columns=["Model", "Demand impact", "Estimated vehicles at risk"],
                                            widths={"Model": "44%", "Demand impact": "22%", "Estimated vehicles at risk": "34%"},
                                        ),
                                        unsafe_allow_html=True,
                                    )
                                    st.caption("Entry-level petrol models (Alto, S-Presso, WagonR, Swift) are most exposed to fuel price rises. Premium/hybrid models (Grand Vitara, Invicto) are least exposed.")


                # ── 2a-r. Radar — Impact by Supply Chain Dimension ────
                radar_scores = narrative.get("radar_scores", {}) if narrative else {}
                if radar_scores:
                    st.markdown(sec("Impact by supply chain dimension"), unsafe_allow_html=True)
                    _labels = [lbl.replace("\n", " ") for lbl in radar_scores.keys()]
                    _vals   = list(radar_scores.values())
                    _cols_r = st.columns([1, 1.1])
                    with _cols_r[0]:
                        _fig_r = go.Figure(go.Scatterpolar(
                            r     = _vals + [_vals[0]],
                            theta = _labels + [_labels[0]],
                            fill  = 'toself',
                            fillcolor = 'rgba(192,57,43,0.15)',
                            line  = dict(color='#c0392b', width=2),
                            marker= dict(size=6, color='#c0392b'),
                        ))
                        _fig_r.update_layout(
                            polar=dict(
                                radialaxis=dict(
                                    range=[0, 1],
                                    tickvals=[0.2, 0.4, 0.6, 0.8, 1.0],
                                    ticktext=["20%","40%","60%","80%","100%"],
                                    tickfont=dict(size=8, color="#888"),
                                    gridcolor='#d8d8d8',
                                ),
                                angularaxis=dict(gridcolor='#d8d8d8', tickfont=dict(size=10)),
                                bgcolor='white',
                            ),
                            showlegend=False,
                            height=340,
                            margin=dict(t=50, b=20, l=50, r=50),
                            paper_bgcolor='white',
                            title=dict(text='IMPACT BY SUPPLY CHAIN DIMENSION',
                                       font=dict(size=11, color='#1a1a1a', family='Inter'),
                                       x=0.04, xanchor='left'),
                        )
                        st.plotly_chart(_fig_r, use_container_width=True)
                    with _cols_r[1]:
                        st.markdown("**Dimension scores (derived from event data)**")
                        _score_level = lambda v: ("🔴 HIGH" if v >= 0.70 else ("🟠 MEDIUM" if v >= 0.40 else "🟢 LOW"))
                        _sdf = pd.DataFrame([
                            {"Dimension": lbl.replace("\n", " "),
                             "Score": f"{v:.0%}",
                             "Level": _score_level(v)}
                            for lbl, v in radar_scores.items()
                        ])
                        st.markdown(
                            wrapped_table(
                                _sdf,
                                columns=["Dimension", "Score", "Level"],
                                widths={"Dimension": "44%", "Score": "18%", "Level": "38%"},
                            ),
                            unsafe_allow_html=True,
                        )
                        st.caption("Each axis is scored from actual event data — not generic. "
                                   "Logistics/Supplier Exposure reflect named supplier geography; "
                                   "Commodity Prices reflects material risk scores from the knowledge graph.")

                # ── 2a-c. Consequence ribbon — quantified flow ───────
                ribbon_data = narrative.get("consequence_ribbon", {}) if narrative else {}
                if ribbon_data and ribbon_data.get("nodes") and ribbon_data.get("links"):
                    st.markdown(sec("Consequence ribbon — where the impact concentrates"), unsafe_allow_html=True)
                    st.caption(
                        ribbon_data.get(
                            "subtitle",
                            "Ribbon width is proportional to estimated business impact."
                        )
                        + " Supplier nodes are public-data matches until internal BOM/supplier master confirms exact linkage."
                    )
                    st.plotly_chart(consequence_ribbon_figure(ribbon_data), use_container_width=True)
                    ribbon_rows = consequence_ribbon_summary_rows(ribbon_data)
                    if ribbon_rows:
                        st.markdown("**Top consequence paths**")
                        st.markdown(
                            wrapped_table(
                                ribbon_rows,
                                columns=["concentration path", "estimated value", "read-out"],
                                widths={
                                    "concentration path": "36%",
                                    "estimated value": "16%",
                                    "read-out": "48%",
                                },
                            ),
                            unsafe_allow_html=True,
                        )

                # ── 2b. Risk Areas Assessed ───────────────────────────
                risk_areas = narrative.get("risk_areas", []) if narrative else []
                if risk_areas:
                    st.markdown(sec("Risk areas assessed"), unsafe_allow_html=True)
                    _RA_BG  = {"HIGH":"#fff0f0","MEDIUM":"#fff8ec","LOW":"#f0fff4","NONE":"#f8f9fa"}
                    _RA_TC  = {"HIGH":"#c0392b","MEDIUM":"#d35400","LOW":"#1e7e34","NONE":"#6c757d"}
                    _RA_ICO = {"HIGH":"🔴","MEDIUM":"🟠","LOW":"🟡","NONE":"🟢"}
                    _ra_rows = ""
                    for _r in risk_areas:
                        _bg  = _RA_BG.get(_r["rating"], "#fff")
                        _tc  = _RA_TC.get(_r["rating"], "#333")
                        _ico = _RA_ICO.get(_r["rating"], "")
                        _ra_rows += (
                            f'<tr style="border-bottom:1px solid #e8eef4">'
                            f'<td style="padding:9px 14px;font-weight:500;vertical-align:top;'
                            f'white-space:nowrap;color:#1a2b3c">{html.escape(_r["area"])}</td>'
                            f'<td style="padding:9px 14px;background:{_bg};color:{_tc};'
                            f'font-weight:700;text-align:center;vertical-align:top;'
                            f'white-space:nowrap">{_ico} {_r["rating"]}</td>'
                            f'<td style="padding:9px 14px;line-height:1.5;vertical-align:top;'
                            f'color:#2c3e50">{html.escape(_r["evidence"])}</td>'
                            f'</tr>'
                        )
                    st.markdown(
                        f'<div style="overflow-x:auto;border:1px solid #d8e2ee;border-radius:8px;margin-bottom:0.5rem">'
                        f'<table style="width:100%;border-collapse:collapse;font-size:13px;font-family:Inter,sans-serif">'
                        f'<thead><tr style="background:#002060;color:white">'
                        f'<th style="padding:10px 14px;text-align:left;white-space:nowrap;width:22%">Risk Area</th>'
                        f'<th style="padding:10px 14px;text-align:center;white-space:nowrap;width:9%">Rating</th>'
                        f'<th style="padding:10px 14px;text-align:left">Evidence &amp; Reasoning</th>'
                        f'</tr></thead>'
                        f'<tbody>{_ra_rows}</tbody>'
                        f'</table></div>',
                        unsafe_allow_html=True,
                    )

                # ── 2b-r. How we reached this assessment (risk trail) ─
                risk_trail = narrative.get("risk_trail", "") if narrative else ""
                if risk_trail:
                    _trail_lines = [l.strip() for l in risk_trail.split("\n") if l.strip()]
                    if _trail_lines:
                        _trail_html = "".join(
                            f'<div style="padding:4px 0;border-bottom:1px solid #e8eef4;'
                            f'font-size:12.5px;color:#2c3e50;line-height:1.55">'
                            f'{html.escape(l)}</div>'
                            for l in _trail_lines
                        )
                        st.markdown(
                            f'<div style="background:#f0f4f8;border:1px solid #b0c4d8;'
                            f'border-radius:6px;padding:10px 16px;margin-bottom:0.8rem">'
                            f'<div style="font-size:11px;font-weight:700;color:#003087;'
                            f'text-transform:uppercase;letter-spacing:0.8px;margin-bottom:8px">'
                            f'How we reached this assessment</div>'
                            f'{_trail_html}</div>',
                            unsafe_allow_html=True,
                        )

                # ── 2b-s. Named supplier action list ──────────────────
                supplier_rows = narrative.get("supplier_impact", []) if narrative else []
                if supplier_rows:
                    st.markdown(sec("Named supplier action list"), unsafe_allow_html=True)
                    st.caption(
                        "Public-data supplier matches from the knowledge graph. Treat these as priority "
                        "call-downs until internal MSIL supplier master and BOM confirm exact part linkage."
                    )
                    _supplier_display = []
                    for _s in supplier_rows:
                        _supplier_display.append({
                            "Supplier": _s.get("name", ""),
                            "Material link": _s.get("material", ""),
                            "Risk": _s.get("risk", ""),
                            "Owner": _s.get("owner", ""),
                            "By when": _s.get("timing", ""),
                            "Action": _s.get("action", ""),
                            "Why it matters": _s.get("why_it_matters", ""),
                            "Proof needed": _s.get("proof_needed", ""),
                        })
                    st.markdown(
                        wrapped_table(
                            _supplier_display,
                            columns=[
                                "Supplier", "Material link", "Risk", "Owner", "By when",
                                "Action", "Why it matters", "Proof needed"
                            ],
                            widths={
                                "Supplier": "13%",
                                "Material link": "10%",
                                "Risk": "7%",
                                "Owner": "10%",
                                "By when": "8%",
                                "Action": "18%",
                                "Why it matters": "17%",
                                "Proof needed": "17%",
                            },
                        ),
                        unsafe_allow_html=True,
                    )

                # ── 2c. Plant & Vehicle Impact ────────────────────────
                veh_rows = narrative.get("vehicle_impact", []) if narrative else []
                if veh_rows:
                    st.markdown(sec("Plant & vehicle model impact"), unsafe_allow_html=True)
                    vdf = pd.DataFrame([
                        {
                            "Plant":                r["plant"],
                            "Models at Risk":       r["models"],
                            "Annual Capacity":      f"{r['annual_capacity'] // 1000}K/yr",
                            "Units at Risk":        f"{r['units_at_risk']:,}",
                            "Capacity % Exposed":   f"{r['pct_capacity']:.1f}%",
                            "Revenue Exposure":     f"₹{r['revenue_cr']:,.0f} Cr",
                        }
                        for r in veh_rows
                    ])
                    st.markdown(
                        wrapped_table(
                            vdf,
                            columns=["Plant", "Models at Risk", "Annual Capacity", "Units at Risk", "Capacity % Exposed", "Revenue Exposure"],
                            widths={
                                "Plant": "13%",
                                "Models at Risk": "35%",
                                "Annual Capacity": "12%",
                                "Units at Risk": "12%",
                                "Capacity % Exposed": "13%",
                                "Revenue Exposure": "15%",
                            },
                        ),
                        unsafe_allow_html=True,
                    )
                    st.caption("Revenue exposure is proportional to unit share; actual model-level split requires SIAM data.")

                # ── 2d. Quantification logic ──────────────────────────
                quant = narrative.get("quant_logic", "") if narrative else ""
                if quant:
                    with st.expander("How the numbers are derived — step-by-step calculation", expanded=False):
                        st.code(quant, language=None)

                # ── 3. Executive decision support ────────────────────
                if demand_positive:
                    st.markdown(sec("How should MSIL capture this opportunity?"), unsafe_allow_html=True)
                else:
                    st.markdown(sec("What should MSIL do now?"), unsafe_allow_html=True)
                with st.container(border=True):
                    d1, d2, d3 = st.columns([1.25, 1, 1])
                    with d1:
                        st.markdown("**Recommended mode**")
                        mode_label = ds.get('recommended_mode', 'Monitor')
                        if demand_positive:
                            mode_label = "Opportunity Capture"
                        st.markdown(f"{mode_label}")
                    with d2:
                        st.markdown("**Confidence**")
                        st.markdown(f"{ds.get('confidence_band', 'MEDIUM')} · {ds.get('confidence_score', 0)}/100")
                    with d3:
                        if demand_positive:
                            st.markdown("**Upside spread**")
                            uplift_r_ds = di.get("demand_uplift_revenue_inr_cr", 0.0)
                            st.markdown(f"Conservative ₹{round(uplift_r_ds*0.5,0):.0f} Cr → Optimistic ₹{round(uplift_r_ds*1.5,0):.0f} Cr")
                        else:
                            sens = ds.get("sensitivity", {})
                            st.markdown("**Downside spread**")
                            st.markdown(f"Adverse scenario is {sens.get('p90_vs_p50_multiple', 0)}× base case")
                    if demand_positive:
                        st.success(f"Demand tailwind detected. Prioritise production scale-up, dealer inventory build, and targeted marketing to convert the opportunity.")
                    else:
                        st.info(ds.get("decision_rule", "Refresh the scenario as new event information arrives."))

                    action_rows = ds.get("action_plan", [])
                    if action_rows:
                        st.markdown("**Action plan**")
                        if any("specific action" in row for row in action_rows):
                            action_display_rows = [
                                {
                                    "owner / timing": f"{row.get('owner', '')} | {row.get('timing', '')}",
                                    "decision question": row.get("decision question", ""),
                                    "specific action": row.get("specific action", row.get("action", "")),
                                    "evidence / trigger": f"Evidence: {row.get('evidence needed', '')} Trigger: {row.get('trigger', '')}",
                                }
                                for row in action_rows
                            ]
                            action_columns = [
                                "owner / timing", "decision question", "specific action",
                                "evidence / trigger"
                            ]
                            action_widths = {
                                "owner / timing": "13%",
                                "decision question": "22%",
                                "specific action": "35%",
                                "evidence / trigger": "30%",
                            }
                        else:
                            action_display_rows = action_rows
                            action_columns = ["owner", "timing", "action", "trigger"]
                            action_widths = {"owner": "14%", "timing": "16%", "action": "36%", "trigger": "34%"}
                        st.markdown(
                            wrapped_table(
                                action_display_rows,
                                columns=action_columns,
                                widths=action_widths,
                            ),
                            unsafe_allow_html=True,
                        )
                    action_impact = ds.get("action_impact", {})
                    impact_rows = action_impact.get("rows", [])
                    if impact_rows:
                        st.markdown("**Controllable action impact**")
                        if action_impact.get("mode") == "opportunity_capture":
                            ia, ib, ic = st.columns(3)
                            with ia:
                                st.metric("Modelled upside", f"₹{action_impact.get('baseline_upside_inr_cr', 0):,.1f} Cr")
                            with ib:
                                st.metric("Upside captured", f"₹{action_impact.get('controllable_total_inr_cr', 0):,.1f} Cr")
                            with ic:
                                st.metric("Still unconverted", f"₹{action_impact.get('residual_inr_cr', 0):,.1f} Cr")
                        else:
                            ia, ib, ic, idc = st.columns(4)
                            with ia:
                                st.metric("Base-case downside", f"₹{action_impact.get('baseline_p50_inr_cr', 0):,.1f} Cr")
                            with ib:
                                st.metric("Adverse case", f"₹{action_impact.get('baseline_p90_inr_cr', 0):,.1f} Cr")
                            with ic:
                                st.metric("Exposure protected", f"₹{action_impact.get('controllable_total_inr_cr', 0):,.1f} Cr")
                            with idc:
                                st.metric("Residual after actions", f"₹{action_impact.get('residual_inr_cr', 0):,.1f} Cr")
                        st.caption(action_impact.get("note", ""))
                        st.markdown(
                            wrapped_table(
                                impact_rows,
                                columns=[
                                    "owner", "timing", "controllable lever", "evidence needed",
                                    "impact if taken", "residual after action", "rationale"
                                ],
                                widths={
                                    "owner": "8%",
                                    "timing": "9%",
                                    "controllable lever": "25%",
                                    "evidence needed": "20%",
                                    "impact if taken": "13%",
                                    "residual after action": "12%",
                                    "rationale": "13%",
                                },
                            ),
                            unsafe_allow_html=True,
                        )

                with st.expander("Why did the model reach this answer?", expanded=False):
                    driver_rows = ds.get("impact_drivers", [])
                    if driver_rows:
                        st.markdown(
                            wrapped_table(
                                driver_rows,
                                columns=["driver", "signal", "why_it_matters"],
                                widths={"driver": "22%", "signal": "30%", "why_it_matters": "48%"},
                            ),
                            unsafe_allow_html=True,
                        )
                    assumptions = ds.get("assumptions", [])
                    if assumptions:
                        st.markdown("**Key assumptions**")
                        for a in assumptions:
                            st.caption(f"• {a}")
                    upgrades = ds.get("data_upgrades", [])
                    if upgrades:
                        st.markdown("**Data that would improve accuracy**")
                        st.markdown(
                            wrapped_table(
                                upgrades,
                                columns=["data", "effect"],
                                widths={"data": "32%", "effect": "68%"},
                            ),
                            unsafe_allow_html=True,
                        )

                coverage_rows = ds.get("impact_coverage", [])
                if coverage_rows:
                    st.markdown(sec("Full impact coverage — what all did the model check?"), unsafe_allow_html=True)
                    st.caption(
                        "The propagation graph below shows only active pathways. "
                        "This table shows every layer scanned, including watchlist, opportunity, not-material and data-gap areas."
                    )
                    st.markdown(
                        wrapped_table(
                            coverage_rows,
                            columns=["Layer checked", "Status", "Items checked", "Interpretation / next action"],
                            widths={
                                "Layer checked": "17%",
                                "Status": "10%",
                                "Items checked": "34%",
                                "Interpretation / next action": "39%",
                            },
                        ),
                        unsafe_allow_html=True,
                    )

                if narrative:
                    with st.expander("Board narrative preview", expanded=False):
                        st.markdown("**Executive summary**")
                        st.write(narrative.get("executive_summary", ""))
                        st.markdown("**Mitigation recommendations**")
                        st.write(narrative.get("mitigation_recommendations", ""))

                # ── Board PDF export ─────────────────────────────────
                with st.container(border=True):
                    st.markdown("**📄 Board PDF report**")
                    st.caption("Creates a management-ready PDF from this exact assessment.")
                    try:
                        from board_pdf import build_pdf

                        report_dir = f"{ROOT}/05_Knowledge_Graph/processed/reports"
                        os.makedirs(report_dir, exist_ok=True)
                        event_slug = re.sub(r"[^a-z0-9]+", "-", event_type.lower()).strip("-") or "event"
                        ts_slug = datetime.today().strftime("%Y%m%d_%H%M%S")
                        pdf_path = f"{report_dir}/MSIL_SC_Assessment_{event_slug}_{ts_slug}.pdf"

                        _pdf_reasoning = build_reasoning(result)
                        build_pdf(result, narrative, pdf_path, reasoning=_pdf_reasoning)

                        with open(pdf_path, "rb") as pdf_file:
                            st.download_button(
                                "⬇ Download PDF report",
                                data=pdf_file.read(),
                                file_name=os.path.basename(pdf_path),
                                mime="application/pdf",
                                use_container_width=True,
                            )
                        st.caption(f"Saved under processed reports: {os.path.basename(pdf_path)}")
                    except Exception as pdf_err:
                        st.warning(f"PDF report could not be generated: {pdf_err}")

                # ── 4. Scenario simulation chart ─────────────────────
                st.markdown(sec("Scenario simulation — what could happen?"), unsafe_allow_html=True)

                if demand_positive:
                    # Positive event: compare supply risk vs demand opportunity
                    fig = go.Figure()
                    fig.add_trace(go.Bar(
                        name="Supply-side Risk",
                        x=["Worst case","Expected","Best case"],
                        y=[kn['revenue_impact_P90_inr_cr'], kn['revenue_impact_P50_inr_cr'],
                           mc["revenue_impact_inr_cr"]["P10"]],
                        marker_color=["#FECACA","#FCA5A5","#FEE2E2"],
                        marker_line_color=["#E31837","#E31837","#E31837"],
                        marker_line_width=1.5,
                        text=[f"₹{v} Cr" for v in [kn['revenue_impact_P90_inr_cr'],
                               kn['revenue_impact_P50_inr_cr'], mc["revenue_impact_inr_cr"]["P10"]]],
                        textposition="outside",
                    ))
                    uplift_r = di.get("demand_uplift_revenue_inr_cr", 0.0)
                    fig.add_trace(go.Bar(
                        name="Demand Opportunity",
                        x=["Worst case","Expected","Best case"],
                        y=[uplift_r * 0.5, uplift_r, uplift_r * 1.5],
                        marker_color=["#BBF7D0","#86EFAC","#4ADE80"],
                        marker_line_color=["#16A34A","#16A34A","#16A34A"],
                        marker_line_width=1.5,
                        text=[f"₹{round(v,1)} Cr" for v in [uplift_r*0.5, uplift_r, uplift_r*1.5]],
                        textposition="outside",
                    ))
                    fig.update_layout(**{**PLOTLY_LIGHT,
                        "title": "Supply Risk vs Demand Opportunity — Three Scenarios (₹ Crore)",
                        "barmode": "group", "height": 340, "showlegend": True,
                        "yaxis_title": "₹ Crore", "xaxis_title": "Scenario",
                    })
                    st.plotly_chart(fig, use_container_width=True)
                    st.caption("🔴 Red bars = supply-side cost risk  ·  🟢 Green bars = demand opportunity upside")
                else:
                    slabels = ["Best case\n(unlikely)", "Better than\nexpected", "Most likely\noutcome", "Worse than\nexpected", "Worst case\n(rare)"]
                    rvals   = [mc["revenue_impact_inr_cr"]["P10"], mc["revenue_impact_inr_cr"]["P25"],
                               mc["revenue_impact_inr_cr"]["P50"], mc["revenue_impact_inr_cr"]["P75"],
                               mc["revenue_impact_inr_cr"]["P90"]]
                    fig = go.Figure()
                    fig.add_trace(go.Bar(
                        x=slabels, y=rvals,
                        marker_color=["#BBF7D0","#86EFAC","#FDE68A","#FED7AA","#FECACA"],
                        marker_line_color=["#16A34A","#16A34A","#CA8A04","#EA580C","#E31837"],
                        marker_line_width=1.5,
                        text=[f"₹{v} Cr" for v in rvals],
                        textposition="outside",
                        textfont=dict(color="#64748B", size=11),
                    ))
                    fig.update_layout(**{**PLOTLY_LIGHT,
                        "title": "Revenue at Risk — Range of Scenarios (₹ Crore)",
                        "xaxis_title": "Scenario", "yaxis_title": "Revenue at Risk (₹ Crore)",
                        "height": 330, "showlegend": False,
                    })
                    st.plotly_chart(fig, use_container_width=True)
                    st.caption("Based on 10,000 simulated scenarios — from most optimistic to most severe. The 'Most likely' bar is the central estimate.")

                # ── 4. Factory & Material exposure ───────────────────
                if demand_positive:
                    st.markdown(sec("Which factories can capture this demand uplift?"), unsafe_allow_html=True)
                else:
                    st.markdown(sec("Which factories and raw materials are most affected?"), unsafe_allow_html=True)
                fa, fb = st.columns(2)

                with fa:
                    with st.container(border=True):
                        if demand_positive:
                            st.markdown("**🏭 MSIL Factories — Capacity to Capture Uplift**")
                            plant_rows = []
                            for plant, impact in result["plant_impact"].items():
                                rsi = impact.get("adjusted_RSI", 0)
                                # For positive events: low supply risk = high uplift capacity
                                avail = max(0.0, 1.0 - rsi)
                                cap = "🟢 Ready" if avail >= 0.75 else ("🟡 Partial" if avail >= 0.4 else "🔴 Constrained")
                                plant_rows.append({
                                    "Factory":            plant,
                                    "Uplift Capacity":    cap,
                                    "Available Headroom": f"{round(avail*100, 1)}%",
                                    "Vehicles / Month":   f"{impact.get('units_at_risk_monthly', 0):,}",
                                })
                            if plant_rows:
                                st.markdown(
                                    wrapped_table(
                                        plant_rows,
                                        columns=["Factory", "Uplift Capacity", "Available Headroom", "Vehicles / Month"],
                                        widths={"Factory": "30%", "Uplift Capacity": "22%", "Available Headroom": "24%", "Vehicles / Month": "24%"},
                                    ),
                                    unsafe_allow_html=True,
                                )
                                st.caption("Factories with high available headroom are best positioned to ramp production for demand uplift.")
                            else:
                                st.caption("All factories have full capacity headroom for this opportunity.")
                        else:
                            st.markdown("**🏭 MSIL Factories — Exposure Level**")
                            plant_rows = []
                            for plant, impact in result["plant_impact"].items():
                                rsi = impact.get("adjusted_RSI", 0)
                                exp = "🔴 High" if rsi >= 0.6 else ("🟠 Moderate" if rsi >= 0.35 else "🟡 Low")
                                plant_rows.append({
                                    "Factory":          plant,
                                    "Exposure":         exp,
                                    "Output at Risk":   f"{impact.get('pct_capacity_at_risk', 0)}%",
                                    "Vehicles / Month": f"{impact.get('units_at_risk_monthly', 0):,}",
                                })
                            if plant_rows:
                                st.markdown(
                                    wrapped_table(
                                        plant_rows,
                                        columns=["Factory", "Exposure", "Output at Risk", "Vehicles / Month"],
                                        widths={"Factory": "34%", "Exposure": "22%", "Output at Risk": "22%", "Vehicles / Month": "22%"},
                                    ),
                                    unsafe_allow_html=True,
                                )
                                st.caption("Only factories with non-zero risk shown. Others are not directly exposed to this event.")
                            else:
                                st.caption("No direct factory impact detected for this event.")

                with fb:
                    with st.container(border=True):
                        st.markdown("**🔩 Raw Materials — Risk Level**")
                        mat_rows = []
                        for mat, impact in result.get("top_materials_at_risk", []):
                            rs = impact.get("risk_score", 0)
                            rl = "🔴 High" if rs >= 0.6 else ("🟠 Moderate" if rs >= 0.3 else "🟡 Low")
                            mat_rows.append({
                                "Material":   mat.replace("_", " ").title(),
                                "Risk Level": rl,
                                "Cost Share": f"{impact.get('cost_share_pct', 0)}%",
                                "Score":      f"{round(rs, 2)}",
                            })
                        if mat_rows:
                            st.markdown(
                                wrapped_table(
                                    mat_rows,
                                    columns=["Material", "Risk Level", "Cost Share", "Score"],
                                    widths={"Material": "38%", "Risk Level": "26%", "Cost Share": "18%", "Score": "18%"},
                                ),
                                unsafe_allow_html=True,
                            )
                            st.caption("Materials not listed here have low or negligible risk from this event.")
                        else:
                            st.caption("No direct material risk detected for this event.")

                model_nodes = build_reasoning(result).get("model_nodes", [])
                if model_nodes:
                    st.markdown(sec("Vehicle model impact — outside the propagation map"), unsafe_allow_html=True)
                    st.caption(
                        "This table keeps car/model exposure visible without adding extra boxes into the supply-chain propagation diagram."
                    )
                    model_rows = [
                        {
                            "Vehicle / model family": node.get("label", ""),
                            "Status": node.get("badge", ""),
                            "Why it matters": node.get("detail", ""),
                        }
                        for node in model_nodes
                    ]
                    st.markdown(
                        wrapped_table(
                            model_rows,
                            columns=["Vehicle / model family", "Status", "Why it matters"],
                            widths={
                                "Vehicle / model family": "22%",
                                "Status": "24%",
                                "Why it matters": "54%",
                            },
                        ),
                        unsafe_allow_html=True,
                    )

                # ── 5. Supply chain propagation graph ────────────────
                st.markdown(sec("How does this event travel through MSIL's supply chain?"), unsafe_allow_html=True)
                st.caption(
                    "This diagram is the active impact path. Items that were checked but not activated are listed in the full impact coverage table above."
                )
                reasoning  = build_reasoning(result)
                graph_html = render_propagation_graph(reasoning)
                components.html(graph_html, height=860, scrolling=False)
                _, explanation_rows = render_flow_sankey(reasoning)
                with st.expander("Plain-English explanation of each node", expanded=False):
                    st.markdown(
                        wrapped_table(
                            explanation_rows,
                            columns=["Node", "Type", "Explanation"],
                            widths={"Node": "24%", "Type": "18%", "Explanation": "58%"},
                        ),
                        unsafe_allow_html=True,
                    )

                # Supplier note
                st.markdown("""
                <div class="supplier-note">
                  ℹ️  <strong>About the supplier boxes:</strong>
                  Supply events flow through materials, supplier groups, plants, and financial impact.
                  Demand events can flow directly through the dealer/finance network because the risk is customer affordability,
                  not a physical material shortage.
                </div>
                """, unsafe_allow_html=True)

                # ── 6. Warnings ──────────────────────────────────────
                warns = result.get("warnings", [])
                if warns:
                    with st.expander("📋 Engine notes and data quality flags", expanded=False):
                        for w in warns:
                            st.caption(f"• {w}" if isinstance(w, str) else str(w))

            except Exception as e:
                st.error(f"Assessment failed: {e}")
                with st.expander("Technical details"):
                    st.exception(e)


# ═══════════════════════════════════════════════════════════════════════════
# PAGE 2 — 12-WEEK RISK OUTLOOK
# ═══════════════════════════════════════════════════════════════════════════
if page == "12-Week Risk Outlook":
    _h1, _hhelp = st.columns([0.96, 0.04])
    with _h1:
        st.markdown('<div class="page-title">12-Week Forward Risk Outlook</div>', unsafe_allow_html=True)
    with _hhelp:
        section_help_button(
            "risk_outlook",
            "12-Week Risk Outlook",
            "A forward monitor that rolls the known risk events and commodity assumptions week by week for the next 12 weeks. It is not the same as your typed event assessment; it is a market watch view for upcoming risk pressure.",
        )
    st.markdown('<div class="page-sub">Market monitor for raw-material risk. Your event text is preserved; this page does not replace the event assessment.</div>', unsafe_allow_html=True)
    if st.session_state.get("event_description"):
        st.caption(f"Current event retained: {st.session_state.get('event_description')}")

    force_refresh = st.button("Refresh outlook data", key="refresh_outlook_data")
    bundle = ensure_live_bundle("12-Week Risk Outlook", force=force_refresh)
    outlook = bundle.get("outlook", {})

    if not outlook:
        with st.container(border=True):
            st.markdown("""
            <div class="no-results-state">
              <div class="nrs-icon">📅</div>
              <div class="nrs-title">No outlook data available</div>
              <div class="nrs-sub">Live refresh could not build the 12-week forward risk forecast. Check network access or use the cached forecast files.</div>
            </div>""", unsafe_allow_html=True)
    else:
        st.caption(f"Live cache date: {display_date(bundle.get('cache_date', today_key()))}")
        st.info(outlook.get("summary", ""))
        st.caption(SCENARIO_RANGE_HELP)

        weeks = outlook.get("week_by_week", [])
        if weeks:
            df_w = pd.DataFrame(weeks)
            cmap = {"LOW": "#BBF7D0", "MEDIUM": "#FEF9C3", "HIGH": "#FECACA", "CRITICAL": "#E9D5FF"}
            bcolors = [cmap.get(r, "#E2E8F0") for r in df_w["overall_risk_rating"]]
            bline   = {"LOW": "#16A34A", "MEDIUM": "#CA8A04", "HIGH": "#E31837", "CRITICAL": "#7C3AED"}
            blines  = [bline.get(r, "#94A3B8") for r in df_w["overall_risk_rating"]]

            fig = go.Figure()
            fig.add_trace(go.Bar(
                x=df_w["week_date"], y=df_w["total_p50_revenue_inr_cr"],
                marker_color=bcolors, marker_line_color=blines, marker_line_width=1.5,
                text=[f"₹{v:.0f}" for v in df_w["total_p50_revenue_inr_cr"]],
                textposition="outside", textfont=dict(color="#94A3B8", size=10),
                hovertemplate="<b>Week of %{x}</b><br>Revenue at risk: ₹%{y:.0f} Crore<extra></extra>",
            ))
            fig.update_layout(**{**PLOTLY_LIGHT,
                "title": "Weekly Supply Chain Risk — Revenue at Risk (₹ Crore, most likely outcome)",
                "xaxis_title": "Week", "yaxis_title": "Revenue at Risk (₹ Crore)", "height": 380,
            })
            st.plotly_chart(fig, use_container_width=True)
            st.caption("🟢 Low risk  🟡 Moderate  🔴 High risk  🟣 Severe risk")

        savings = outlook.get("cost_saving_signals", [])
        if savings:
            st.markdown(sec("Procurement Opportunities This Week"), unsafe_allow_html=True)
            with st.container(border=True):
                st.success(
                    f"**{len(savings)} raw material prices are currently FALLING** — "
                    "good for MSIL. Consider locking in forward purchase contracts to secure lower input costs."
                )
                for s in savings:
                    st.caption(f"• **{s.get('commodity','').title()}**: "
                               f"{s.get('acceleration_pct',0):+.1f}% — {s.get('management_note','')}")


# ═══════════════════════════════════════════════════════════════════════════
# PAGE 3 — COMMODITY FORECASTS
# ═══════════════════════════════════════════════════════════════════════════
if page == "Commodity Forecasts":
    _h1, _hhelp = st.columns([0.96, 0.04])
    with _h1:
        st.markdown('<div class="page-title">Raw Material Price Forecasts</div>', unsafe_allow_html=True)
    with _hhelp:
        section_help_button(
            "commodity_forecasts",
            "Commodity Forecasts",
            "A raw-material price monitor for oil, steel, aluminium, rubber, chips, and similar inputs. Use it to see whether the market trend supports or weakens an event assessment.",
        )
    st.markdown('<div class="page-sub">Market monitor for commodity prices. Use this when the event depends on oil, steel, aluminium, rubber, chips, or freight-sensitive inputs.</div>', unsafe_allow_html=True)
    if st.session_state.get("event_description"):
        st.caption(f"Current event retained: {st.session_state.get('event_description')}")

    force_refresh = st.button("Refresh commodity data", key="refresh_commodity_data")
    bundle = ensure_live_bundle("Commodity Forecasts", force=force_refresh)
    prophet_path = bundle.get("prophet_csv")
    lstm_path = bundle.get("lstm_csv")
    prophet_files = [prophet_path] if prophet_path and os.path.exists(prophet_path) else []
    lstm_files = [lstm_path] if lstm_path and os.path.exists(lstm_path) else []
    st.caption(f"Live cache date: {display_date(bundle.get('cache_date', today_key()))}")
    st.caption(SCENARIO_RANGE_HELP)

    tab1, tab2 = st.tabs(["12-Month Price Forecast", "4-Week Short-Term Forecast"])

    with tab1:
        if not prophet_files:
            with st.container(border=True):
                st.markdown('<div class="no-results-state"><div class="nrs-icon">📊</div><div class="nrs-title">No 12-month forecast data</div><div class="nrs-sub">Run <code>34_prophet_forecast.py</code></div></div>', unsafe_allow_html=True)
        else:
            df = pd.read_csv(prophet_files[-1])
            c_sel = st.selectbox("Select raw material", df["commodity"].unique(), key="p_sel")
            cdf = df[df["commodity"] == c_sel].sort_values("forecast_date")
            fig = go.Figure()
            fig.add_trace(go.Scatter(
                x=list(cdf["forecast_date"]) + list(cdf["forecast_date"])[::-1],
                y=list(cdf["price_p90"]) + list(cdf["price_p10"])[::-1],
                fill="toself", fillcolor="rgba(0,32,96,0.06)", line=dict(color="rgba(0,0,0,0)"), name="Range",
            ))
            fig.add_trace(go.Scatter(x=cdf["forecast_date"], y=cdf["price_p10"], mode="lines",
                name="Best case", line=dict(color="#16A34A", width=1, dash="dash")))
            fig.add_trace(go.Scatter(x=cdf["forecast_date"], y=cdf["price_p50"], mode="lines+markers",
                name="Most likely", line=dict(color="#002060", width=2.5), marker=dict(size=5, color="#002060")))
            fig.add_trace(go.Scatter(x=cdf["forecast_date"], y=cdf["price_p90"], mode="lines",
                name="Worst case", line=dict(color="#E31837", width=1, dash="dash")))
            fig.update_layout(**{**PLOTLY_LIGHT,
                "title": f"{c_sel.replace('_',' ').title()} — 12-Month Price Forecast",
                "xaxis_title": "Date", "yaxis_title": "Price", "height": 400})
            st.plotly_chart(fig, use_container_width=True)
            st.caption("Navy line = most likely trajectory · Shaded band = full range of scenarios · Red dashed = worst case · Green dashed = best case")
            render_forecast_insight(c_sel.replace("_", " ").title(), cdf, "12-month")

    with tab2:
        if not lstm_files:
            with st.container(border=True):
                st.markdown('<div class="no-results-state"><div class="nrs-icon">⚡</div><div class="nrs-title">No 4-week forecast data</div><div class="nrs-sub">Run <code>36_lstm_forecast.py</code></div></div>', unsafe_allow_html=True)
        else:
            df = pd.read_csv(lstm_files[-1])
            c_sel = st.selectbox("Select raw material", df["commodity"].unique(), key="l_sel")
            cdf = df[df["commodity"] == c_sel].sort_values("forecast_date")
            fig = go.Figure()
            fig.add_trace(go.Scatter(x=cdf["forecast_date"], y=cdf["price_p50"], mode="lines+markers",
                name="Most likely", line=dict(color="#E31837", width=2.5), marker=dict(size=6, color="#E31837")))
            if "price_p90" in cdf.columns:
                fig.add_trace(go.Scatter(x=cdf["forecast_date"], y=cdf["price_p90"], mode="lines",
                    name="Worst case", line=dict(color="#EA580C", dash="dot")))
                fig.add_trace(go.Scatter(x=cdf["forecast_date"], y=cdf["price_p10"], mode="lines",
                    name="Best case", line=dict(color="#16A34A", dash="dot"),
                    fill="tonexty", fillcolor="rgba(227,24,55,0.04)"))
            fig.update_layout(**{**PLOTLY_LIGHT,
                "title": f"{c_sel.replace('_',' ').title()} — 4-Week Short-Term Price Forecast",
                "xaxis_title": "Date", "yaxis_title": "Price", "height": 360})
            st.plotly_chart(fig, use_container_width=True)
            st.caption("Short-term view is useful for immediate procurement and event-response monitoring.")
            render_forecast_insight(c_sel.replace("_", " ").title(), cdf, "4-week")


# ═══════════════════════════════════════════════════════════════════════════
# PAGE 4 — DAILY ALERTS
# ═══════════════════════════════════════════════════════════════════════════
if page == "Daily Alerts":
    _h1, _hhelp = st.columns([0.96, 0.04])
    with _h1:
        st.markdown('<div class="page-title">Daily Supply Chain Alerts</div>', unsafe_allow_html=True)
    with _hhelp:
        section_help_button(
            "daily_alerts",
            "Daily Alerts",
            "A daily GDELT news digest. It filters public news events, scores the ones that may affect MSIL, and ranks them by estimated materiality.",
        )
    st.markdown('<div class="page-sub">Events flagged by GDELT news monitoring — scored and ranked by potential impact on MSIL</div>', unsafe_allow_html=True)

    force_refresh = st.button("Refresh daily alerts", key="refresh_daily_alerts")
    bundle = ensure_live_bundle("Daily Alerts", force=force_refresh)
    alerts = bundle.get("alerts", [])
    file_date = bundle.get("cache_date", today_key())

    if alerts is None:
        with st.container(border=True):
            st.markdown("""<div class="no-results-state">
              <div class="nrs-icon">🔔</div>
              <div class="nrs-title">No alerts yet</div>
              <div class="nrs-sub">Live refresh could not build the public-event digest.</div>
            </div>""", unsafe_allow_html=True)
    else:
        with st.container(border=True):
            ca, cb = st.columns(2)
            with ca:
                st.metric("Digest date", display_date(file_date))
            with cb:
                st.metric("Significant events flagged", f"{len(alerts)}", help="Events with estimated revenue impact above ₹100 Crore")

        if not alerts:
            st.success("✓ No significant supply chain events flagged today.")
        else:
            for i, alert in enumerate(alerts[:10], 1):
                rating = alert.get("overall_risk_rating", "LOW")
                icon, title, action, cls, _, tp_cls = RISK_META.get(rating, ("⚪","Unknown","","low","","tp-info"))
                p50   = alert.get("p50_revenue_impact_inr_cr", 0)
                p90   = alert.get("p90_revenue_impact_inr_cr", 0)
                units = alert.get("p50_units_at_risk", 0)
                etype_lbl = EVENT_LABELS_INV.get(alert.get("event_type",""), alert.get("event_type","").replace("_"," ").title())

                with st.expander(f"{icon} Alert {i} — {etype_lbl} | Most likely impact: ₹{p50} Crore", expanded=(i == 1)):
                    st.markdown(
                        f'<span class="tag-pill {tp_cls}">{icon} {title}</span> '
                        f'<span style="font-size:0.8rem;color:var(--muted);margin-left:8px">{action}</span>',
                        unsafe_allow_html=True
                    )
                    st.markdown(f"**{alert.get('event_description', '')}**")
                    st.caption(f"📍 {alert.get('geography','')}  ·  Severity: {alert.get('severity','')}")
                    m1, m2, m3 = st.columns(3)
                    with m1: st.metric("Revenue — Most Likely",  f"₹{p50} Cr")
                    with m2: st.metric("Revenue — Worst Case",   f"₹{p90} Cr")
                    with m3: st.metric("Vehicles at Risk",       f"{units:,.0f}")
                    if alert.get("source_url"):
                        st.caption(f"🔗 Source: [{alert['source_url'][:80]}...]({alert['source_url']})")


# ═══════════════════════════════════════════════════════════════════════════
# PAGE 5 — VALIDATION LAB
# ═══════════════════════════════════════════════════════════════════════════
if page == "Validation Lab":
    _h1, _hhelp = st.columns([0.96, 0.04])
    with _h1:
        st.markdown('<div class="page-title">Validation Lab</div>', unsafe_allow_html=True)
    with _hhelp:
        section_help_button(
            "validation_lab",
            "Validation Lab",
            "A testing area for health checks, stress tests, repeated-run consistency, positive/negative event logic, and irrelevant-event false positives.",
        )
    st.markdown('<div class="page-sub">Health checks, stress tests, and evidence that the model behaves plausibly across scenarios</div>', unsafe_allow_html=True)

    REPORTS = f"{ROOT}/05_Knowledge_Graph/processed/reports"
    health_files = sorted(glob.glob(f"{REPORTS}/system_health_*.json"))
    stress_json_files = sorted(glob.glob(f"{REPORTS}/stress_test_*.json"))
    stress_csv_files = sorted(glob.glob(f"{REPORTS}/scenario_stress_test_*.csv"))
    extended_files = sorted(glob.glob(f"{REPORTS}/extended_validation_*.csv"))

    ha, hb, hc = st.columns(3)
    with ha:
        with st.container(border=True):
            st.markdown("**System health**")
            if health_files:
                with open(health_files[-1]) as f:
                    health = json.load(f)
                status = health.get("overall_status", "UNKNOWN")
                checks = health.get("checks", [])
                passed = sum(1 for c in checks if c.get("status") == "PASS")
                hard_failed = len(health.get("hard_failures", []))
                warnings = len(health.get("warnings", []))
                if not health.get("hard_failures") and not health.get("warnings"):
                    hard_failed = sum(1 for c in checks if c.get("status") == "FAIL" and c.get("severity") == "ERROR")
                    warnings = sum(1 for c in checks if c.get("status") == "FAIL" and c.get("severity") == "WARN")
                st.metric("Overall status", status)
                st.caption(f"{passed} passed · {hard_failed} hard failed · {warnings} warnings · Source: {os.path.basename(health_files[-1])}")
            else:
                st.warning("No health report found. Run 41_system_health_check.py.")

    with hb:
        with st.container(border=True):
            st.markdown("**Scenario stress coverage**")
            if stress_json_files:
                with open(stress_json_files[-1]) as f:
                    stress_payload = json.load(f)
                stress_summary = stress_payload.get("summary", {})
                results = stress_payload.get("results", [])
                ok_count = sum(1 for r in results if r.get("pass_rate", 0) >= 1)
                st.metric("Stress scenarios", stress_summary.get("total_cases", len(results)))
                st.caption(f"{ok_count} all-checks OK · Source: {os.path.basename(stress_json_files[-1])}")
            elif stress_csv_files:
                df_s = pd.read_csv(stress_csv_files[-1], low_memory=False)
                ok_count = int(df_s["review_flag"].fillna("").str.startswith("OK").sum()) if "review_flag" in df_s else len(df_s)
                st.metric("Stress scenarios", len(df_s))
                st.caption(f"{ok_count} plausible / OK flags · Source: {os.path.basename(stress_csv_files[-1])}")
            else:
                st.warning("No stress-test report found. Run 42_scenario_stress_test.py.")

    with hc:
        with st.container(border=True):
            st.markdown("**Extended logic validation**")
            if extended_files:
                df_ext = pd.read_csv(extended_files[-1], low_memory=False)
                ok_count = int((df_ext["review_flag"] == "OK").sum()) if "review_flag" in df_ext else len(df_ext)
                cxo_count = int(df_ext["cxo_answer_complete"].fillna(False).sum()) if "cxo_answer_complete" in df_ext else 0
                st.metric("Extended scenarios", len(df_ext))
                st.caption(f"{ok_count} OK · CXO answers complete {cxo_count}/{len(df_ext)} · Source: {os.path.basename(extended_files[-1])}")
            else:
                st.warning("No extended validation report found. Run 43_extended_validation.py.")

    stress_df = None
    if stress_json_files:
        with open(stress_json_files[-1]) as f:
            stress_payload = json.load(f)
        stress_df = pd.DataFrame(stress_payload.get("results", []))
        if not stress_df.empty:
            actual_df = pd.json_normalize(stress_df["actual"])
            stress_df = pd.concat([stress_df.drop(columns=["actual"]), actual_df.add_prefix("actual.")], axis=1)
    elif stress_csv_files:
        stress_df = pd.read_csv(stress_csv_files[-1], low_memory=False)

    if stress_df is not None and not stress_df.empty:
        st.markdown(sec("Stress test scenarios"), unsafe_allow_html=True)
        show_cols = [
            c for c in [
                "id", "name", "category", "actual.overall_risk_rating", "actual.primary_impact_channel",
                "actual.revenue_impact_P50_inr_cr", "actual.demand_direction",
                "actual.demand_uplift_revenue_cr", "passed", "total_applicable", "pass_rate",
                "scenario", "event_type", "rating", "primary_channel",
                "risk_revenue_p50_cr", "demand_direction", "opportunity_revenue_cr",
                "demand_loss_revenue_cr", "review_flag",
            ] if c in stress_df.columns
        ]
        st.markdown(
            wrapped_table(stress_df[show_cols].head(80)),
            unsafe_allow_html=True,
        )

        rating_col = "actual.overall_risk_rating" if "actual.overall_risk_rating" in stress_df.columns else "rating"
        if rating_col in stress_df.columns:
            rating_counts = stress_df[rating_col].value_counts().reindex(["LOW", "MEDIUM", "HIGH", "CRITICAL"]).fillna(0)
            fig = go.Figure(go.Bar(
                x=rating_counts.index,
                y=rating_counts.values,
                marker_color=[RISK_COLOR_HEX.get(r, "#94A3B8") for r in rating_counts.index],
                text=[str(int(v)) for v in rating_counts.values],
                textposition="outside",
            ))
            fig.update_layout(**{**PLOTLY_LIGHT,
                "title": "Stress Test Coverage by Risk Rating",
                "xaxis_title": "Risk rating", "yaxis_title": "Scenario count", "height": 320,
            })
            st.plotly_chart(fig, use_container_width=True)

    if extended_files:
        st.markdown(sec("Extended validation — management answer quality"), unsafe_allow_html=True)
        df_ext = pd.read_csv(extended_files[-1], low_memory=False)
        show_cols = [
            c for c in [
                "scenario", "source", "expected_direction", "event_type", "rating",
                "primary_channel", "p50_revenue_cr", "opportunity_revenue_cr",
                "review_flag", "cxo_answer_complete", "cxo_verdict",
            ] if c in df_ext.columns
        ]
        st.markdown(
            wrapped_table(df_ext[show_cols].head(80)),
            unsafe_allow_html=True,
        )

    if health_files:
        with st.expander("Detailed health-check results", expanded=False):
            with open(health_files[-1]) as f:
                health = json.load(f)
            checks = health.get("checks", [])
            if checks:
                st.markdown(
                    wrapped_table(pd.DataFrame(checks)),
                    unsafe_allow_html=True,
                )
