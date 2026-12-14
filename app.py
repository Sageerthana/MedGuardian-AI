"""MedGuardian AI presentation layer; existing backend remains unchanged."""
import asyncio
import html
import json
import re
import time
from pathlib import Path

import streamlit as st

st.set_page_config(page_title="MedGuardian AI | Patient intelligence", layout="wide", initial_sidebar_state="collapsed")

from meko_client import meko_session
from orchestrator import clinical_workflow, billing_workflow
from context_engine import retrieval_mode
from structured_context import active_registry_path
from security_gateway import SecurityGateway

ROOT = Path(__file__).resolve().parent
EVAL = ROOT / "evaluation"
AUDIT = EVAL / "security_audit.jsonl"
BASELINE = "evaluation_full_20261207_103209.json"
FINAL = "evaluation_full_20261210_142721.json"
RETRY = "optimization_test_20261210_151442.json"
MODE = retrieval_mode()
for key in ("clinical_result", "billing_result", "denial_result"):
    if key not in st.session_state:
        st.session_state[key] = None

st.markdown('''<style>
:root { --ink:#0F172A; --maroon:#0F766E; --muted:#475569; --line:#E2E8F0; }
.stApp {background:#F8FAFC; color:var(--ink);}
[data-testid="stHeader"] {background:rgba(255,255,255,.97);}
[data-testid="stMainBlockContainer"], .block-container {max-width:1380px; padding:2.5rem 3rem 2rem;}
/* No sidebar navigation: all pages use the horizontal header. */
[data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"], [data-testid="collapsedControl"], [data-testid="stSidebarCollapseButton"] {display:none !important;}
[data-testid="stToolbar"] [data-testid="stAppDeployButton"] {display:none !important;}
h1,h2,h3 {letter-spacing:-.035em; color:var(--ink);}
[data-testid="stMain"] h1, [data-testid="stMain"] h2, [data-testid="stMain"] h3 {color:#0F172A !important;}
h1 {font-size:2.2rem !important; font-weight:650 !important;}
h2 {font-size:1.42rem !important; font-weight:620 !important;}
h3 {font-size:1.08rem !important;}
.stButton button[kind="primary"], .stDownloadButton button[kind="primary"] {background:#0F766E; border-color:#0F766E; color:white; border-radius:6px;}
/* Shared action styling, including forms and downloads. */
:is(.stButton,.stDownloadButton,[data-testid="stFormSubmitButton"]) button {
  box-sizing:border-box; min-height:44px; padding:.55rem 1rem;
  border-radius:7px; font-weight:600; display:flex; align-items:center;
  justify-content:center; text-align:center; line-height:1.25;
}
:is(.stButton,.stDownloadButton,[data-testid="stFormSubmitButton"]) button p {
  margin:0; line-height:1.25; text-align:center; overflow-wrap:normal;
}
[data-testid="stMain"] button[kind="primary"]:not(:disabled) {background:#0F766E; border-color:#0F766E; color:#fff;}
[data-testid="stMain"] button[kind="primary"]:not(:disabled) p {color:#fff !important;}
[data-testid="stMain"] button[kind="secondary"]:not(:disabled) {background:#fff; color:#0F766E; border-color:#99D5CC;}
[data-testid="stMain"] button[kind="secondary"]:not(:disabled) p {color:#0F766E !important;}
:is(.stButton,.stDownloadButton,[data-testid="stFormSubmitButton"]) button:disabled {opacity:.55; cursor:not-allowed;}
[data-testid="stMain"] [data-testid="stHorizontalBlock"] {gap:1rem;}

.stTextInput input {border-radius:6px;}
[data-testid="stMetric"] {border:1px solid #E2E8F0; padding:16px 18px; border-radius:8px; background:#fff; min-height:104px;}
[data-testid="stMetricLabel"] p {color:#475569 !important; font-size:.83rem;}
[data-testid="stMetricValue"], [data-testid="stMetricValue"] * {color:#0F766E !important; font-size:1.85rem; letter-spacing:-.04em;}
[data-testid="stTabs"] [role="tab"] {font-size:.91rem; padding:0 14px;}
[data-testid="stExpander"] {border-color:#E2E8F0;}
.mg-brand {padding:1rem .15rem .5rem; color:#fff; font-size:1.42rem; font-weight:650; letter-spacing:-.045em;}
.mg-brand span {color:#99F6E4;}
.mg-brand small {display:block; color:#b9acb2; font-size:.72rem; font-weight:400; letter-spacing:.035em; margin-top:.3rem;}
.mg-eyebrow {text-transform:uppercase; letter-spacing:.14em; color:#0F766E; font-size:.7rem; font-weight:700; margin-bottom:.4rem;}
.mg-hero {background:#F0FDFA; border:1px solid #CCFBF1; border-left:4px solid #0F766E; padding:2rem 2.1rem; border-radius:7px; margin:.4rem 0 1.3rem;}
.mg-hero h2 {font-family:Georgia,serif; font-size:2.05rem !important; font-weight:400 !important; line-height:1.15; letter-spacing:-.04em; margin:.35rem 0 .7rem;}
.mg-hero p {color:#475569; max-width:720px; font-size:.96rem; margin:0;}
.mg-panel {border:1px solid #E2E8F0; border-radius:8px; padding:1.15rem 1.3rem; background:#fff; margin-bottom:.55rem;}
.mg-panel h3 {margin:0 0 .55rem; font-size:1.05rem !important;}
.mg-panel p {color:#475569; font-size:.9rem; margin:0; line-height:1.6;}
.mg-kicker {font-size:.7rem; text-transform:uppercase; letter-spacing:.11em; color:#0F766E; font-weight:650; margin-bottom:.5rem;}
.mg-status {display:inline-block; padding:3px 9px; border-radius:4px; font-size:.76rem; font-weight:650; background:#CCFBF1; color:#0F766E;}
.mg-track {height:8px; background:#E2E8F0; border-radius:3px; margin:.35rem 0 1rem; overflow:hidden;}
.mg-track div {height:100%; background:#0F766E;}
.mg-bar-label {display:flex; justify-content:space-between; gap:.5rem; font-size:.88rem; color:#475569;}
.mg-timeline {border-left:2px solid #99D5CC; padding:.1rem 0 .8rem 1.2rem; margin:.3rem 0 .8rem .35rem;}
.mg-timeline .date {color:#0F766E; font-weight:650; font-size:.77rem;}
.mg-timeline p {color:#334155; font-size:.94rem; line-height:1.6; margin:.4rem 0;}
.mg-foot {font-size:.77rem; color:#64748B; border-top:1px solid #E2E8F0; padding-top:1rem; margin-top:2rem;}
@media(max-width:800px){.block-container,[data-testid="stMainBlockContainer"]{padding:1.4rem 1rem;} .mg-hero{padding:1.25rem;} }

.mg-evidence {border:1px solid #E2E8F0; border-radius:8px; padding:1.05rem 1.25rem; background:#fff; margin:.45rem 0 .65rem;}
.mg-evidence-head {display:flex; align-items:flex-start; justify-content:space-between; gap:1rem; margin-bottom:.8rem;}
.mg-evidence-name {font-size:1rem; font-weight:650; color:#0F172A; overflow-wrap:anywhere;}
.mg-evidence-type {font-size:.78rem; color:#475569; margin-top:.2rem;}
.mg-evidence-state {font-size:.78rem; font-weight:650; white-space:nowrap; color:#475569;}
.mg-evidence-state.verified {color:#047857;}
.mg-evidence-state.unverified {color:#B91C1C;}
.mg-details {margin:.2rem 0;}
.mg-detail {display:grid; grid-template-columns:minmax(100px, 1fr) minmax(0, 2fr); gap:1rem; align-items:baseline; border-top:1px solid #E2E8F0; padding:.55rem 0;}
.mg-detail dt {color:#475569; font-size:.86rem; margin:0;}
.mg-detail dd {color:#0F172A; font-size:.9rem; margin:0; overflow-wrap:anywhere; white-space:pre-wrap;}
.mg-detail dd.mono {font-family:ui-monospace,Consolas,monospace; font-size:.8rem;}
@media(max-width:600px){.mg-detail{grid-template-columns:1fr;gap:.15rem;} .mg-evidence-head{flex-wrap:wrap;}}

/* Branded application shell: shared by every workspace page. */
.mg-site-header {display:flex; align-items:center; justify-content:space-between; gap:1.25rem; padding:1rem 1.25rem; border:1px solid #E2E8F0; border-radius:10px; background:#fff; margin:0 0 1.45rem;}
.mg-lockup {display:flex; align-items:center; gap:.85rem; min-width:0;}
.mg-mark {display:grid; place-items:center; flex:0 0 43px; height:43px; border-radius:10px; background:#0F766E; color:#fff; font-weight:750; font-size:.88rem; letter-spacing:-.03em;}
.mg-wordmark {color:#0F172A; font-size:1.35rem; line-height:1.2; font-weight:750; letter-spacing:-.045em;}
.mg-wordmark span {color:#0F766E;}
.mg-tagline {font-size:.72rem; color:#475569; margin-top:.22rem; letter-spacing:.015em;}
.mg-header-meta {display:flex; align-items:center; gap:.8rem; flex-wrap:wrap; justify-content:flex-end;}
.mg-header-page {font-size:.8rem; color:#475569; font-weight:600;}
.mg-demo-label {font-size:.71rem; color:#0F766E; background:#CCFBF1; border:1px solid #CCFBF1; border-radius:5px; padding:.35rem .6rem; font-weight:650; white-space:nowrap;}
.mg-home-hero {display:grid; grid-template-columns:minmax(0,1.55fr) minmax(0,1fr); gap:2rem; align-items:center; background:linear-gradient(115deg,#F0FDFA 0%,#fff 100%); border:1px solid #CCFBF1; border-radius:12px; padding:2.4rem; margin:0 0 .6rem;}
.mg-home-hero h1 {font-size:clamp(2.25rem,4vw,3.4rem) !important; line-height:1.08; letter-spacing:-.055em; font-weight:750 !important; margin:.55rem 0 .8rem; color:#0F172A !important; padding:0;}
.mg-home-hero h1 span {color:#0F766E;}
.mg-home-lead {color:#0F766E; font-size:1.17rem; font-weight:600; line-height:1.4; margin:0 0 .7rem;}
.mg-home-copy {color:#475569; font-size:.94rem; line-height:1.65; margin:0; max-width:650px;}
.mg-home-flow {display:grid; gap:7px; padding:1.1rem; background:#fff; border:1px solid #E2E8F0; border-radius:9px;}
.mg-home-flow-title {color:#475569; font-size:.69rem; font-weight:700; text-transform:uppercase; letter-spacing:.12em; padding-bottom:.3rem;}
.mg-flow-item {display:flex; align-items:center; gap:.65rem; padding:.62rem .7rem; border:1px solid #E2E8F0; border-radius:6px; color:#0F172A; font-size:.84rem; font-weight:600;}
.mg-flow-num {color:#0F766E; font-size:.71rem; font-weight:700; min-width:1.25rem;}
.mg-flow-arrow {color:#0F766E; font-size:.8rem; line-height:1; text-align:center;}
.mg-site-footer {border-top:1px solid #E2E8F0; padding:1.35rem .25rem .5rem; margin-top:2.25rem; color:#475569;}
.mg-footer-grid {display:grid; grid-template-columns:minmax(0,1.5fr) minmax(0,1fr) minmax(0,1fr); gap:1.5rem;}
.mg-footer-name {color:#0F172A; font-size:1rem; font-weight:750; letter-spacing:-.025em; margin-bottom:.35rem;}
.mg-footer-name span {color:#0F766E;}
.mg-footer-heading {color:#0F172A; text-transform:uppercase; font-size:.69rem; font-weight:700; letter-spacing:.1em; margin-bottom:.45rem;}
.mg-footer-copy {font-size:.79rem; line-height:1.65;}
.mg-footer-bottom {display:flex; flex-wrap:wrap; justify-content:space-between; gap:.7rem; border-top:1px solid #E2E8F0; margin-top:1rem; padding-top:.8rem; font-size:.72rem;}
.mg-footer-warning {color:#0F766E; font-weight:650;}
[data-testid="stMain"] [data-testid="stWidgetLabel"] p {color:#0F172A !important;}
@media(max-width:850px){.mg-home-hero{grid-template-columns:1fr;gap:1.25rem;padding:1.4rem;} .mg-footer-grid{grid-template-columns:1fr 1fr;gap:1rem;} .mg-footer-grid > div:first-child{grid-column:1/-1;}}
@media(max-width:520px){.mg-site-header{align-items:flex-start;flex-direction:column;gap:.7rem;padding:.8rem;} .mg-header-meta{justify-content:flex-start;} .mg-home-hero h1{font-size:2.3rem !important;} .mg-footer-grid{grid-template-columns:1fr;} .mg-footer-grid > div:first-child{grid-column:auto;}}

/* Header navigation: native radio controls, styled as website tabs. */
.mg-site-header {margin:0; border-radius:12px 12px 0 0; border-bottom:0; padding:1.15rem 1.4rem;}
.st-key-nav {border:1px solid #E2E8F0; border-top:1px solid #E2E8F0; border-radius:0 0 12px 12px; padding:.35rem .65rem; margin-top:-1rem; margin-bottom:.8rem; background:#fff;}
.st-key-nav [role="radiogroup"] {display:flex; flex-wrap:wrap; flex-direction:row; gap:.2rem .15rem; align-items:center;}
.st-key-nav [role="radiogroup"] label {position:relative; padding:.63rem .62rem; margin:0; border-radius:5px; min-height:42px; align-items:center; border:1px solid transparent; cursor:pointer;}
.st-key-nav [role="radiogroup"] label:hover {background:#CCFBF1;}
.st-key-nav [role="radiogroup"] label:has(input:checked) {background:#0F766E; border-color:#0F766E;}
.st-key-nav [role="radiogroup"] label:focus-within {outline:2px solid #0F766E; outline-offset:2px;}
.st-key-nav [role="radiogroup"] label p {color:#334155 !important; font-weight:600; font-size:.82rem; white-space:nowrap; margin:0;}
.st-key-nav [role="radiogroup"] label:has(input:checked) p {color:#fff !important;}
/* Keep native inputs keyboard-accessible while hiding the radio indicator. */
.st-key-nav [role="radiogroup"] label > div:first-child:not([data-testid="stMarkdownContainer"]) {position:absolute; width:1px; height:1px; overflow:hidden; clip-path:inset(50%); margin:0; padding:0;}
.mg-home-hero {padding:2.5rem; min-height:300px;}
.mg-feature {height:100%; box-sizing:border-box; border:1px solid #E2E8F0; background:#fff; border-radius:10px; padding:1.25rem; min-height:175px;}
.mg-feature-num {color:#0F766E; font-size:.72rem; font-weight:700; letter-spacing:.1em; margin-bottom:.55rem;}
.mg-feature h3 {margin:.2rem 0 .5rem; color:#0F172A; font-size:1.12rem !important;}
.mg-feature p {margin:0; color:#475569; font-size:.88rem; line-height:1.55;}
.mg-innovation {padding:1.5rem; background:#0F172A; color:#fff; border-radius:10px; margin:.3rem 0;}
.mg-innovation .mg-eyebrow {color:#99F6E4;}
.mg-innovation h2 {color:white !important; font-size:1.55rem !important; margin:.3rem 0 .6rem;}
.mg-innovation p {color:#CBD5E1; font-size:.94rem; line-height:1.6; margin:0;}
.mg-innovation-grid {display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:.75rem; margin-top:1rem;}
.mg-innovation-grid div {padding:.8rem; border:1px solid #334155; border-radius:6px; font-size:.84rem; color:#E2E8F0;}
.mg-innovation-grid strong {display:block;color:#fff;margin-bottom:.3rem;}
.mg-manual-step {border-left:3px solid #0F766E; padding:.5rem .9rem; margin:.45rem 0; background:#F0FDFA; border-radius:0 6px 6px 0; color:#0F172A; font-size:.88rem;}
@media(max-width:800px) { .mg-home-hero {padding:1.4rem;min-height:0;} .mg-innovation-grid {grid-template-columns:1fr;} .st-key-nav [role="radiogroup"] label {padding:.5rem .55rem;} }

/* Deep charcoal website shell: shared brand, navigation and footer. */
.mg-site-header {background:#0F172A; border-color:#0F172A; color:#f8f8f8;}
.mg-wordmark {color:#f8f8f8;}
.mg-wordmark span {color:#99F6E4;}
.mg-tagline {color:#CBD5E1;}
.mg-header-page {color:#E2E8F0;}
.mg-demo-label {color:#99F6E4; background:#1E293B; border-color:#334155;}
.st-key-nav {background:#0F172A; border-color:#0F172A; border-top-color:#334155;}
.st-key-nav [role="radiogroup"] label p {color:#f8f8f8 !important;}
.st-key-nav [role="radiogroup"] label:hover {background:#115E59;}
.st-key-nav [role="radiogroup"] label:has(input:checked),
.st-key-nav [role="radiogroup"] label:has(input:checked):hover {background:#0F766E; border-color:#0F766E;}
.st-key-nav [role="radiogroup"] label:has(input:checked) p {color:#fff !important;}
.st-key-nav [role="radiogroup"] label:focus-within {outline-color:#99F6E4;}
.mg-site-footer {background:#0F172A; color:#CBD5E1; border:1px solid #0F172A; border-radius:12px; padding:1.6rem 1.5rem 1.2rem;}
.mg-footer-name,.mg-footer-heading {color:#f8f8f8;}
.mg-footer-name span {color:#99F6E4;}
.mg-footer-copy {color:#CBD5E1;}
.mg-footer-bottom {border-top-color:#334155; color:#CBD5E1;}
.mg-footer-warning {color:#99F6E4;}
@media(max-width:520px){.mg-site-footer{padding:1.15rem;}}

/* Medical-tech design system. Native widgets keep their original IDs and state. */
:root {--brand:#0F766E;--brand-hover:#115E59;--mint:#CCFBF1;--surface:#FFFFFF;--shadow:0 3px 15px rgba(15,23,42,.045);}
.stApp, .stApp button, .stApp input, .stApp select {font-family:Inter,"Plus Jakarta Sans",system-ui,-apple-system,"Segoe UI",sans-serif;}
.stApp {font-size:16px;}
[data-testid="stHeader"] {background:#F8FAFC;}
[data-testid="stMainBlockContainer"],.block-container {max-width:1440px;padding:2.5rem clamp(1rem,3vw,3rem) 2rem;min-width:0;box-sizing:border-box;}
[data-testid="stMain"] [data-testid="stVerticalBlock"], [data-testid="stMain"] [data-testid="stElementContainer"] {min-width:0;}
[data-testid="stMarkdownContainer"] p {overflow-wrap:anywhere;line-height:1.65;}
[data-testid="stCaptionContainer"] p {color:#475569!important;}
[data-testid="stMain"] h1 {font-weight:750!important;line-height:1.16;}
[data-testid="stMain"] h2,[data-testid="stMain"] h3 {line-height:1.35;}
.mg-site-header {background:#0F172A;border-color:#0F172A;padding:1.25rem 1.5rem;border-radius:16px 16px 0 0;}
.mg-wordmark {color:#fff;font-size:1.45rem;}.mg-mark{border-radius:12px;}
.mg-tagline,.mg-header-page{color:#CBD5E1;}.mg-demo-label{background:#1E293B;color:#99F6E4;border-radius:999px;}
/* Scoped fallback for versions that omit st-key-nav: the radio immediately follows the brand header. */
:is(.st-key-nav,[data-testid="stElementContainer"]:has(.mg-site-header) + [data-testid="stElementContainer"],.element-container:has(.mg-site-header) + .element-container) {min-width:0;max-width:100%;box-sizing:border-box;}
:is(.st-key-nav,[data-testid="stElementContainer"]:has(.mg-site-header) + [data-testid="stElementContainer"],.element-container:has(.mg-site-header) + .element-container) [data-testid="stRadio"] {min-width:0;width:100%;}
:is(.st-key-nav,[data-testid="stElementContainer"]:has(.mg-site-header) + [data-testid="stElementContainer"],.element-container:has(.mg-site-header) + .element-container) [role="radiogroup"] {
  display:flex!important;flex-flow:row nowrap!important;justify-content:flex-start!important;align-items:center;gap:.35rem!important;overflow-x:auto!important;overflow-y:hidden!important;max-width:100%;min-width:0;box-sizing:border-box;background:#0F172A;padding:.55rem .8rem .65rem;border-top:1px solid #334155;border-radius:0 0 14px 14px;scrollbar-width:thin;scrollbar-color:#64748B #0F172A;overscroll-behavior-x:contain;-webkit-overflow-scrolling:touch;
}
:is(.st-key-nav,[data-testid="stElementContainer"]:has(.mg-site-header) + [data-testid="stElementContainer"],.element-container:has(.mg-site-header) + .element-container) [role="radiogroup"] label {
  flex:0 0 auto!important;min-width:max-content;white-space:nowrap!important;display:flex!important;align-items:center;justify-content:center;position:relative;min-height:44px;padding:.65rem .85rem!important;gap:0!important;margin:0!important;border:1px solid transparent!important;border-radius:9px!important;background:transparent;cursor:pointer;transition:background-color .2s,color .2s,border-color .2s;
}
/* BaseWeb radio indicator is visually hidden, not removed from the focus tree. */
:is(.st-key-nav,[data-testid="stElementContainer"]:has(.mg-site-header) + [data-testid="stElementContainer"],.element-container:has(.mg-site-header) + .element-container) [role="radiogroup"] label > :first-child:not([data-testid="stMarkdownContainer"]):not([data-testid="stRadioLabel"]) {position:absolute!important;width:1px!important;height:1px!important;min-width:0!important;min-height:0!important;overflow:hidden!important;clip-path:inset(50%);margin:0!important;padding:0!important;opacity:0!important;pointer-events:none;}
:is(.st-key-nav,[data-testid="stElementContainer"]:has(.mg-site-header) + [data-testid="stElementContainer"],.element-container:has(.mg-site-header) + .element-container) [role="radiogroup"] label p {color:#E2E8F0!important;font-size:.9rem;font-weight:600;white-space:nowrap!important;margin:0!important;line-height:1.35;}
:is(.st-key-nav,[data-testid="stElementContainer"]:has(.mg-site-header) + [data-testid="stElementContainer"],.element-container:has(.mg-site-header) + .element-container) [role="radiogroup"] label:hover {background:#115E59!important;}
:is(.st-key-nav,[data-testid="stElementContainer"]:has(.mg-site-header) + [data-testid="stElementContainer"],.element-container:has(.mg-site-header) + .element-container) [role="radiogroup"] label:has(input:checked) {background:#0F766E!important;border-color:#2DD4BF!important;}
:is(.st-key-nav,[data-testid="stElementContainer"]:has(.mg-site-header) + [data-testid="stElementContainer"],.element-container:has(.mg-site-header) + .element-container) [role="radiogroup"] label:has(input:checked) p {color:#fff!important;}
:is(.st-key-nav,[data-testid="stElementContainer"]:has(.mg-site-header) + [data-testid="stElementContainer"],.element-container:has(.mg-site-header) + .element-container) [role="radiogroup"] label:focus-within {outline:2px solid #99F6E4!important;outline-offset:-3px;}
.st-key-nav {background:#0F172A!important;border:0!important;margin:0!important;padding:0!important;}
[data-testid="stElementContainer"]:has(.mg-site-header) + [data-testid="stElementContainer"],.element-container:has(.mg-site-header) + .element-container {margin-top:-1rem;}
:is(.stButton,.stDownloadButton,[data-testid="stFormSubmitButton"]) button {border-radius:12px;min-height:46px;transition:background-color .2s,border-color .2s,box-shadow .2s;}
[data-testid="stMain"] button[kind="primary"]:not(:disabled):hover {background:#115E59!important;border-color:#115E59!important;}
[data-testid="stMain"] button[kind="secondary"]:not(:disabled):hover {background:#CCFBF1!important;border-color:#0F766E!important;}
[data-testid="stMain"] button:focus-visible {outline:2px solid #0F766E;outline-offset:3px;}
:is(.mg-panel,.mg-evidence,.mg-feature,[data-testid="stMetric"],[data-testid="stExpander"],[data-testid="stForm"]) {border-radius:14px!important;background:#fff;box-shadow:var(--shadow);}
[data-testid="stMetric"] {min-height:112px;}
[data-testid="stMetricValue"] {white-space:normal;overflow-wrap:anywhere;}
[data-testid="stMetricValue"] * {font-size:clamp(1.05rem,2vw,1.8rem);white-space:normal;overflow-wrap:anywhere;}
[data-testid="stMetricLabel"] p {font-size:.9rem;}
.mg-home-hero {background:linear-gradient(120deg,#E8F7F4,#F0FDFA);border-color:#CCFBF1;border-radius:18px;}
.mg-home-hero h1 {font-size:clamp(2rem,4vw,3.25rem)!important;}
.mg-home-copy,.mg-feature p,.mg-panel p,.mg-innovation p,.mg-hero p {font-size:1rem;line-height:1.65;}
.mg-home-hero svg {width:100%;max-width:420px;height:auto;display:block;margin:auto;}
.mg-hero {border-radius:16px;background:#F0FDFA;border-color:#CCFBF1;border-left:4px solid #0F766E;}
.mg-hero h2 {font-family:inherit;font-weight:700!important;}
.mg-evidence-state.verified{background:#D1FAE5;color:#047857;padding:.25rem .65rem;border-radius:999px;}.mg-evidence-state.unverified{background:#FEE2E2;color:#B91C1C;padding:.25rem .65rem;border-radius:999px;}
.mg-feature {min-height:178px;}.mg-feature-icon {display:grid;place-items:center;background:#CCFBF1;color:#0F766E;width:42px;height:42px;border-radius:12px;margin-bottom:.85rem;}
.mg-feature-icon svg {width:23px;height:23px;stroke:currentColor;fill:none;stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round;}
.mg-innovation {border-radius:16px;background:#0F172A;}
[data-testid="stMain"] .mg-innovation h2 {color:#fff!important;}
.mg-site-footer {border-radius:16px;background:#0F172A;padding:2rem;}
.mg-footer-name {font-size:1.25rem;}.mg-footer-copy{font-size:.9rem;}.mg-footer-bottom{font-size:.8rem;}
@media(max-width:800px){[data-testid="stMainBlockContainer"],.block-container{padding:1.5rem 1rem;} .mg-home-hero{padding:1.5rem;} .mg-site-header{padding:1rem;} .mg-header-meta{gap:.4rem;} .mg-site-footer{padding:1.25rem;} }
@media(max-width:520px){.mg-site-header{flex-direction:row;align-items:center;flex-wrap:wrap;}.mg-header-page{display:none;}.mg-tagline{font-size:.75rem;}.mg-home-hero h1{font-size:2rem!important;}}
@media(max-width:640px){[data-testid="stMain"] [data-testid="stHorizontalBlock"] {flex-wrap:wrap!important;gap:.75rem;} [data-testid="stMain"] [data-testid="stHorizontalBlock"] > :is([data-testid="stColumn"],[data-testid="column"]) {flex:1 1 100%!important;max-width:100%!important;width:100%!important;min-width:0!important;}}
@media(prefers-reduced-motion:reduce){.stApp *{transition:none!important;scroll-behavior:auto!important;}}

/* Navigation repair: stretch the shell, preserve the native radio keyboard controls. */
.mg-site-header {width:100%!important;box-sizing:border-box;}
:is(.st-key-nav, [data-testid="stElementContainer"]:has(.mg-site-header) + [data-testid="stElementContainer"]:has([role="radiogroup"]), .element-container:has(.mg-site-header) + .element-container:has([role="radiogroup"])), :is(.st-key-nav, [data-testid="stElementContainer"]:has(.mg-site-header) + [data-testid="stElementContainer"]:has([role="radiogroup"]), .element-container:has(.mg-site-header) + .element-container:has([role="radiogroup"])) [data-testid="stRadio"], :is(.st-key-nav, [data-testid="stElementContainer"]:has(.mg-site-header) + [data-testid="stElementContainer"]:has([role="radiogroup"]), .element-container:has(.mg-site-header) + .element-container:has([role="radiogroup"])) .stRadio, :is(.st-key-nav, [data-testid="stElementContainer"]:has(.mg-site-header) + [data-testid="stElementContainer"]:has([role="radiogroup"]), .element-container:has(.mg-site-header) + .element-container:has([role="radiogroup"])) [role="radiogroup"] {
  width:100%!important;max-width:100%!important;min-width:0!important;align-self:stretch!important;box-sizing:border-box!important;
}
:is(.st-key-nav, [data-testid="stElementContainer"]:has(.mg-site-header) + [data-testid="stElementContainer"]:has([role="radiogroup"]), .element-container:has(.mg-site-header) + .element-container:has([role="radiogroup"])) {background:#0F172A!important;border-radius:0 0 16px 16px!important;}
:is(.st-key-nav, [data-testid="stElementContainer"]:has(.mg-site-header) + [data-testid="stElementContainer"]:has([role="radiogroup"]), .element-container:has(.mg-site-header) + .element-container:has([role="radiogroup"])) [role="radiogroup"] {display:flex!important;flex-wrap:nowrap!important;overflow-x:auto!important;overflow-y:hidden!important;justify-content:flex-start!important;border-radius:0 0 16px 16px!important;}
:is(.st-key-nav, [data-testid="stElementContainer"]:has(.mg-site-header) + [data-testid="stElementContainer"]:has([role="radiogroup"]), .element-container:has(.mg-site-header) + .element-container:has([role="radiogroup"])) [role="radiogroup"] label {flex:0 0 auto!important;gap:0!important;white-space:nowrap!important;}
/* BaseWeb versions may put the input before, after, or inside the decorative indicator.
   Keep text-bearing containers, visually hide other direct children (including inputs). */
:is(.st-key-nav, [data-testid="stElementContainer"]:has(.mg-site-header) + [data-testid="stElementContainer"]:has([role="radiogroup"]), .element-container:has(.mg-site-header) + .element-container:has([role="radiogroup"])) [role="radiogroup"] label > :not(p):not([data-testid="stMarkdownContainer"]):not(:has(p)):not(:has([data-testid="stMarkdownContainer"])) ,
:is(.st-key-nav, [data-testid="stElementContainer"]:has(.mg-site-header) + [data-testid="stElementContainer"]:has([role="radiogroup"]), .element-container:has(.mg-site-header) + .element-container:has([role="radiogroup"])) [role="radiogroup"] label input[type="radio"] {
  position:absolute!important;inset:auto!important;width:1px!important;height:1px!important;min-width:0!important;min-height:0!important;max-width:1px!important;max-height:1px!important;margin:0!important;padding:0!important;border:0!important;overflow:hidden!important;clip-path:inset(50%)!important;opacity:0!important;pointer-events:none!important;
}
:is(.st-key-nav, [data-testid="stElementContainer"]:has(.mg-site-header) + [data-testid="stElementContainer"]:has([role="radiogroup"]), .element-container:has(.mg-site-header) + .element-container:has([role="radiogroup"])) [role="radiogroup"] label > :is([data-testid="stMarkdownContainer"],:has(p),:has([data-testid="stMarkdownContainer"])) {margin:0!important;padding:0!important;}
:is(.st-key-nav, [data-testid="stElementContainer"]:has(.mg-site-header) + [data-testid="stElementContainer"]:has([role="radiogroup"]), .element-container:has(.mg-site-header) + .element-container:has([role="radiogroup"])) [role="radiogroup"] label:focus-within {outline:2px solid #99F6E4!important;outline-offset:-3px;}

</style>''', unsafe_allow_html=True)


def esc(value):
    return html.escape(str(value), quote=True)


def value(v):
    if v is None or (isinstance(v, str) and v.strip().lower() in {"", "none", "null", "not documented"}):
        return "Not documented"
    if isinstance(v, list):
        return ", ".join(map(str, v)) if v else "Not documented"
    return str(v)


def label(v):
    names = {"MATCH_FOUND":"Record found", "NO_RULE_FLAGS_DETECTED":"No review flags detected", "VERIFIED_HISTORY_FOUND":"Verified review history found", "ALLOWED":"Access permitted", "DENIED":"Access blocked", "VERIFIED":"Verified", "ERROR":"Operation failed"}
    return names.get(v, str(v or "Unknown").replace("_", " ").title()) if isinstance(v, str) else str(v or "Unknown").replace("_", " ").title()


def heading(section, title, subtitle):
    st.markdown(f'<div class="mg-eyebrow">{esc(section)}</div>', unsafe_allow_html=True)
    st.title(title)
    st.caption(subtitle)


def panel(title, body, kicker=""):
    st.markdown(f'<div class="mg-panel"><div class="mg-kicker">{esc(kicker)}</div><h3>{esc(title)}</h3><p>{esc(body)}</p></div>', unsafe_allow_html=True)


def read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None


def full_reports():
    reports = []
    for path in sorted(EVAL.glob("evaluation_full_*.json"), reverse=True):
        data = read_json(path)
        if isinstance(data, dict) and isinstance(data.get("summary"), dict) and isinstance(data.get("patient_results"), list):
            reports.append((path, data))
    return reports


def benchmark_pair():
    reports = full_reports()
    before = next(((p,d) for p,d in reports if p.name == BASELINE), None)
    after = next(((p,d) for p,d in reports if p.name == FINAL), None)
    if after is None:
        after = next(((p,d) for p,d in reports if d["summary"].get("retrieval_mode") == "artifact"), None)
    return before, after


def registered_counts():
    data = read_json(active_registry_path())
    if not isinstance(data, list):
        return None, None
    ids = {x.get("patient_id") for x in data if isinstance(x, dict) and x.get("patient_id")}
    records = {(x.get("patient_id"), x.get("category")) for x in data if isinstance(x, dict) and x.get("patient_id") and x.get("category") in {"clinical", "pharmacy", "billing"}}
    return len(ids), len(records)


def audit_events():
    try:
        lines = AUDIT.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    events = []
    for line in lines:
        try:
            item = json.loads(line)
            if isinstance(item, dict):
                events.append(item)
        except ValueError:
            pass
    return events


async def execute(workflow, patient):
    start = time.perf_counter()
    async with meko_session() as session:
        report = await (clinical_workflow(session, patient) if workflow == "clinical" else billing_workflow(session, patient))
    report["execution_time_seconds"] = round(time.perf_counter() - start, 2)
    return report


def request_patient(workflow):
    default = "P010" if (EVAL / "artifact_registry_full.json").exists() or MODE != "artifact" else "P016"
    result_key = f"{workflow}_result"
    with st.form(f"{workflow}_request"):
        st.caption("Choose a patient to view available information")
        cols = st.columns([3, 2], vertical_alignment="bottom")
        patient = cols[0].text_input("Patient ID", default, key=f"{workflow}_patient").strip().upper()
        submit = cols[1].form_submit_button("View patient record" if workflow == "clinical" else "View billing record", type="primary", use_container_width=True)
    if submit:
        st.session_state[result_key] = None
        if not re.fullmatch(r"P[0-9]{3}", patient):
            st.error("Enter a patient ID in the format P010.")
        else:
            with st.spinner("Finding and checking patient information…"):
                try:
                    st.session_state[result_key] = asyncio.run(execute(workflow, patient))
                except Exception as err:
                    st.error(f"Workflow could not complete ({type(err).__name__}). Retry the request after checking your connection.")
    report = st.session_state[result_key]
    if report and report.get("patient_id") == patient:
        return report
    st.caption("Enter a patient ID and select the button to view their record.")
    return None


def detail_rows(rows):
    """Readable, escaped key/value evidence; preserve full identifiers."""
    parts = []
    for name, val, mono in rows:
        if val is None:
            continue
        cls = ' class="mono"' if mono else ''
        parts.append(f'<div class="mg-detail"><dt>{esc(name)}</dt><dd{cls}>{esc(value(val))}</dd></div>')
    return '<dl class="mg-details">' + ''.join(parts) + '</dl>'


def readable_details(data, names=None, prefix=""):
    """Flatten structured metadata for a human-readable technical view."""
    names = names or {}
    rows = []
    if isinstance(data, dict):
        for k, v in data.items():
            name = names.get(k, label(k))
            title = f"{prefix} / {name}" if prefix else name
            if isinstance(v, (dict, list)):
                rows.extend(readable_details(v, names, title))
            elif v is not None:
                rows.append((title, "Yes" if v is True else "No" if v is False else v,
                             k.endswith("_id") or "hash" in k or k in {"id", "source_conversation"}))
    elif isinstance(data, list):
        for i, item in enumerate(data, 1):
            title = f"{prefix} {i}" if prefix else f"Item {i}"
            if isinstance(item, (dict, list)):
                rows.extend(readable_details(item, names, title))
            elif item is not None:
                rows.append((title, item, "conversation" in title.lower()))
    return rows


def show_details(data, names=None):
    rows = readable_details(data, names)
    if rows:
        st.markdown(detail_rows(rows), unsafe_allow_html=True)
    else:
        st.caption("No technical details returned.")


def show_sources(sources):
    valid = [source for source in (sources or []) if isinstance(source, dict)]
    if not valid:
        st.info("No source references returned.")
        return
    for i, source in enumerate(valid, 1):
        typ = source.get("source_type", "KNOWLEDGE_BASE")
        is_artifact = typ == "MEKO_ARTIFACT"
        verified = source.get("integrity_verified") is True
        name = source.get("filename") or source.get("record_id") or f"Source {i}"
        display_name = f"{label(source.get('category'))} record" if source.get("category") else f"Supporting record {i}"
        state = ("Record verified" if verified else "Record not verified") if is_artifact else "Source reference"
        state_class = ("verified" if verified else "unverified") if is_artifact else ""
        summary = [
            ("Patient", source.get("patient_id"), False),
            ("Record ID", source.get("record_id"), False),
            ("Record type", label(source["category"]) if source.get("category") else None, False),
            
            
        ]
        st.markdown(
            f'<div class="mg-evidence"><div class="mg-evidence-head">'
            f'<div><div class="mg-evidence-name">{esc(display_name)}</div>'
            f'<div class="mg-evidence-type">{esc("Supporting information")}</div></div>'
            f'<div class="mg-evidence-state {state_class}">{esc(state)}</div></div>'
            + detail_rows(summary) + '</div>', unsafe_allow_html=True)
        with st.expander(f"Technical details · {display_name}", expanded=False):
            show_details({k:v for k,v in source.items() if k not in {"patient_id","record_id","category","integrity_verified"}}, {"content_hash":"SHA-256 content hash", "artifact_id":"Artifact ID", "conversation_id":"Conversation ID", "datapack_id":"Datapack ID", "chunk_id":"Chunk ID", "document_id":"Document ID", "source_type":"Source type", "patient_id":"Patient ID", "record_id":"Record ID", "size_bytes":"Size (bytes)", "integrity_verified":"Integrity verified"})


def show_history(report):
    hist = report.get("historical_memory", {})
    cols = st.columns(3)
    cols[0].metric("Verified decisions", hist.get("verified_decisions", 0))
    cols[1].metric("Rejected memories", hist.get("rejected_memories", 0))
    cols[2].metric("Failed verifications", len(hist.get("failed_verifications", [])))
    status = hist.get("status")
    if status == "MEMORY_RETRIEVAL_FAILED":
        st.error("Historical memory retrieval failed. Current review results are separate.")
    elif status != "VERIFIED_HISTORY_FOUND":
        st.info(f"Memory status: {label(status)}")
    for i, decision in enumerate(hist.get("history", [])):
        date = decision.get("timestamp", "")
        stamp = f"{date[:10]} · {date[11:19]} UTC" if len(date) >= 19 else date
        st.markdown(f'<div class="mg-timeline"><div class="date">{esc(stamp)} · {"Latest verified review" if i == 0 else "Earlier review"}</div><p>{esc(decision.get("decision", ""))}</p><span class="mg-status">{esc(label(decision.get("evidence_status")))}</span></div>', unsafe_allow_html=True)
        with st.expander(f"Decision {i+1} · Evidence and provenance"):
            show_details({k: v for k, v in decision.items() if k != "decision"}, {"memory_id":"Memory ID", "decision_id":"Decision ID", "artifact_hash":"SHA-256 evidence hash", "source_conversation":"Source conversation ID", "evidence_status":"Evidence status"})
    if hist.get("failed_verifications"):
        with st.expander("Failed evidence verifications"):
            show_details(hist["failed_verifications"], {"memory_id":"Memory ID", "error_type":"Error type"})
    st.caption("Historical simulated reviews never override current clinical alerts. This view is read-only.")


def bar(name, number):
    n = max(0, min(100, float(number)))
    st.markdown(f'<div class="mg-bar-label"><span>{esc(name)}</span><strong>{n:g}%</strong></div><div class="mg-track"><div style="width:{n}%"></div></div>', unsafe_allow_html=True)


PAGES = ["Home", "Patient Workspace", "Decision Evolution", "Memory Timeline", "Restricted Billing", "Governance Lab", "Evidence Explorer", "Performance Analytics", "User Manual", "About"]
NAV_LABELS = {"Home":"Home", "Patient Workspace":"Patients", "Decision Evolution":"Decision Evolution", "Memory Timeline":"Review History", "Restricted Billing":"Billing", "Governance Lab":"Privacy & Access", "Evidence Explorer":"Evidence", "Performance Analytics":"Analytics", "User Manual":"User Guide", "About":"About"}
# Restore the page after a browser refresh; only allow known page names.
# The URL contains navigation and an opaque synthetic case reference, not records.
if st.session_state.get("nav") not in PAGES:
    requested_page = st.query_params.get("page", "Home")
    st.session_state["nav"] = requested_page if requested_page in PAGES else "Home"

def navigate_to(target):
    """Native Streamlit callback; widget state is changed before the rerun."""
    st.session_state["nav"] = target


def render_site_header(active_page):
    st.markdown(f'''<header class="mg-site-header" aria-label="MedGuardian AI website header">
<div class="mg-lockup"><div class="mg-mark" aria-hidden="true"><svg viewBox="0 0 32 32" width="28" height="28" fill="none"><path d="M16 3 27 7v9c0 6-5 10-11 13C10 26 5 22 5 16V7L16 3Z" stroke="white" stroke-width="1.7"/><path d="M8 16h5l2-5 3 10 2-5h4" stroke="white" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/></svg></div><div><div class="mg-wordmark">MedGuardian<span> AI</span></div><div class="mg-tagline">Intelligent patient context</div></div></div>
<div class="mg-header-meta"><span class="mg-header-page">{esc(NAV_LABELS[active_page])}</span><span class="mg-demo-label">Demo · Synthetic records</span></div>
</header>''', unsafe_allow_html=True)


def render_site_footer():
    st.markdown('''<footer class="mg-site-footer" aria-label="MedGuardian AI website footer">
<div class="mg-footer-grid">
<div><div class="mg-footer-name">MedGuardian<span> AI</span></div><div class="mg-footer-copy">Connected information. Accountable decisions.</div></div>
<div><div class="mg-footer-heading">Project</div><div class="mg-footer-copy">ContextCon · Challenge 06<br>Patient Context, Governed<br>Powered by Meko</div></div>
<div><div class="mg-footer-heading">Trust &amp; limitations</div><div class="mg-footer-copy">Review history<br>Role-based access demonstration<br>Evidence verification</div></div>
</div><div class="mg-footer-bottom"><span>MedGuardian AI · Research prototype</span><span class="mg-footer-warning">Synthetic data only — not for clinical use.</span></div>
</footer>''', unsafe_allow_html=True)


render_site_header(st.session_state["nav"])
page = st.radio("Main navigation", PAGES, horizontal=True, format_func=lambda p: NAV_LABELS[p], label_visibility="collapsed", key="nav")
if st.query_params.get("page") != page:
    st.query_params["page"] = page

if page == "Home":
    st.markdown('''<section class="mg-home-hero" aria-label="Introduction to MedGuardian AI">
<div><div class="mg-eyebrow">Evidence-aware patient intelligence</div><h1>MedGuardian<span> AI</span></h1><div class="mg-home-lead">Better context. Connected care.</div><div class="mg-home-copy">Bring patient records, medication information and previous reviews together. See what has changed, which reviews need attention and the evidence behind each decision.</div></div>
<div><svg viewBox="0 0 340 210" role="img" aria-label="Clinical records, medications, review history and access control connect to MedGuardian" xmlns="http://www.w3.org/2000/svg"><g fill="none" stroke="#99D5CC" stroke-width="2" stroke-dasharray="5 5"><path d="M65 48L170 105L275 48M65 162L170 105L275 162"/></g><g fill="#fff" stroke="#BFE7DF"><rect x="8" y="17" width="114" height="58" rx="12"/><rect x="218" y="17" width="114" height="58" rx="12"/><rect x="8" y="135" width="114" height="58" rx="12"/><rect x="218" y="135" width="114" height="58" rx="12"/></g><g font-family="system-ui,sans-serif" font-size="12" text-anchor="middle" fill="#0F766E" font-weight="600"><text x="65" y="43">Clinical</text><text x="275" y="43">Medication</text><text x="65" y="161">Review</text><text x="275" y="161">Access</text></g><g font-family="system-ui,sans-serif" font-size="11" text-anchor="middle" fill="#475569"><text x="65" y="59">records</text><text x="275" y="59">records</text><text x="65" y="177">history</text><text x="275" y="177">control</text></g><circle cx="170" cy="105" r="44" fill="#CCFBF1"/><circle cx="170" cy="105" r="34" fill="#0F766E"/><path d="M170 83 189 90v14c0 10-8 17-19 22-11-5-19-12-19-22V90Z" fill="none" stroke="white" stroke-width="2.3"/><path d="m160 104 7 7 13-15" stroke="white" stroke-width="2.8" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg></div>
</section>''', unsafe_allow_html=True)
    a, b = st.columns(2)
    a.button("View patients", type="primary", use_container_width=True, on_click=navigate_to, args=("Patient Workspace",), key="home_open_patient")
    b.button("Explore decision evolution", use_container_width=True, on_click=navigate_to, args=("Decision Evolution",), key="home_open_evolution")
    st.subheader("Platform at a glance")
    patients, records = registered_counts()
    _, after = benchmark_pair()
    cols = st.columns(4)
    cols[0].metric("Registered patients", patients if patients is not None else "—")
    cols[1].metric("Registered patient records", records if records is not None else "—")
    cols[2].metric("Specialized agents", "4")
    cols[3].metric("First-run test pass rate", f'{after[1]["summary"]["patient_pass_rate"]:g}%' if after and "patient_pass_rate" in after[1]["summary"] else "—")
    st.caption("Figures come from the saved synthetic-data tests and registered records, not live system health checks.")
    st.markdown('''<section class="mg-innovation"><div class="mg-eyebrow">What makes us different</div><h2>Patient information changes. Reviews should evolve with it.</h2><p>MedGuardian compares previous and current information and identifies which earlier reviews need attention. The original decision and its supporting information are preserved.</p><div class="mg-innovation-grid"><div><strong>Previous record</strong>Original information and saved review</div><div><strong>Current record</strong>See exactly what has changed</div><div><strong>Decision revalidation</strong>Identify affected reviews; preserve history</div></div></section>''', unsafe_allow_html=True)
    st.button("Try the interactive decision evolution demo", type="primary", use_container_width=True, on_click=navigate_to, args=("Decision Evolution",), key="home_demo")
    st.subheader("Explore the platform")
    features = [
        ("01 / Clinical", "Patient Workspace", "View patient history, medications and review alerts."),
        ("02 / Continuity", "Decision Evolution", "Understand how new information affects earlier reviews."),
        ("03 / Memory", "Memory Timeline", "See previous reviews and their supporting information."),
        ("04 / Finance", "Restricted Billing", "View authorized payment and insurance information."),
        ("05 / Governance", "Governance Lab", "Explore access restrictions and activity."),
        ("06 / Provenance", "Evidence Explorer", "Understand the sources behind each review."),
    ]
    feature_icons = {'Patient Workspace': '<path d="M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8Z"/><path d="M4 21v-2a6 6 0 0 1 6-6h4a6 6 0 0 1 6 6v2"/>', 'Decision Evolution': '<circle cx="6" cy="5" r="2"/><circle cx="18" cy="6" r="2"/><circle cx="6" cy="19" r="2"/><path d="M6 7v10M18 8v2a5 5 0 0 1-5 5H6"/>', 'Memory Timeline': '<path d="M3 12a9 9 0 1 0 3-6.7L3 8m0-5v5h5m4-1v6l4 2"/>', 'Restricted Billing': '<rect x="3" y="5" width="18" height="14" rx="3"/><path d="M3 10h18m-6 5h3"/>', 'Governance Lab': '<path d="M12 3l8 3v6c0 5-4 8-8 10-4-2-8-5-8-10V6l8-3Z"/><path d="m8 12 3 3 5-6"/>', 'Evidence Explorer': '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z M14 2v6h6 M8 15l3 3 5-6"/>'}
    for i in range(0, len(features), 3):
        for col, (k, target, description) in zip(st.columns(3), features[i:i+3]):
            with col:
                st.markdown(f'<div class="mg-feature"><div class="mg-feature-icon" aria-hidden="true"><svg viewBox="0 0 24 24">{feature_icons[target]}</svg></div><h3>{esc(NAV_LABELS[target])}</h3><p>{esc(description)}</p></div>', unsafe_allow_html=True)
                st.button(f"Open {NAV_LABELS[target]}", use_container_width=True, on_click=navigate_to, args=(target,), key=f"home_feature_{target}")
    st.subheader("Research and guidance")
    a,b=st.columns(2)
    a.button("View performance analytics", use_container_width=True, on_click=navigate_to, args=("Performance Analytics",), key="home_analytics")
    b.button("Read user guide", use_container_width=True, on_click=navigate_to, args=("User Manual",), key="home_manual")
    st.caption("Synthetic research demonstration · Powered by Meko")

elif page == "Patient Workspace":
    heading("Workspace / Clinical", "Patient workspace", "Find a patient and review their available health information.")
    report = request_patient("clinical")
    if report:
        cl, ph, care = report.get("clinical_report", {}), report.get("pharmacy_report", {}), report.get("care_plan", {})
        summary = cl.get("summary", {})
        st.subheader(f"Patient {report['patient_id']}")
        cols = st.columns(4)
        for col, name, v in zip(cols, ["Age", "Sex", "Blood group", "Review status"], [summary.get("age"), summary.get("sex"), summary.get("blood_group"), label(care.get("status"))]):
            col.metric(name, value(v))
        st.caption(f"Clinical: {label(cl.get('status'))} · Pharmacy: {label(ph.get('status'))} · {report.get('execution_time_seconds', '—')} s")
        if cl.get("status") != "MATCH_FOUND" or ph.get("status") != "MATCH_FOUND":
            st.warning("Incomplete patient context. Do not interpret absent information as a negative finding.")
        tasks = care.get("review_tasks", [])
        for task in tasks:
            if task.get("priority") == "HIGH":
                st.error(task.get("task", "Review required"))
            else:
                st.warning(task.get("task", "Review required"))
        if not tasks and care.get("status") == "NO_RULE_FLAGS_DETECTED":
            st.info("No flags detected by the current rules. This does not establish clinical safety.")
        tabs = st.tabs(["Clinical summary", "Medication review", "Care coordination", "Source evidence"])
        with tabs[0]:
            a,b = st.columns(2)
            with a:
                panel("Medical history", value(summary.get("medical_history")))
                panel("Documented allergies", value(summary.get("allergies")))
            with b:
                labs = summary.get("lab_results", {})
                st.metric("Hemoglobin (g/dL)", value(labs.get("hemoglobin_g_dl")))
                st.metric("HbA1c (%)", value(labs.get("hba1c_percent")))
            st.write("Missing clinical information:", ", ".join(label(x) for x in cl.get("missing_information", [])) or "None flagged")
        with tabs[1]:
            panel("Medications", value(ph.get("medications")))
            panel("Pharmacy allergy record", value(ph.get("allergies")))
            st.write("Prescription status:", value(ph.get("prescription_status")))
            st.write("Missing pharmacy information:", ", ".join(label(x) for x in ph.get("missing_information", [])) or "None flagged")
            for conflict in care.get("medication_conflicts", []):
                st.warning(conflict.get("message", "Potential medication conflict"))
            st.caption("Rule-based reconciliation only; no prescription changes are authorized.")
        with tabs[2]:
            st.write("Coordinated allergies:", value(care.get("coordinated_allergies")))
            if tasks:
                st.dataframe(tasks, use_container_width=True, hide_index=True)
            else:
                st.caption("No review tasks returned.")
            st.write("Historical memory:", label(report.get("historical_memory", {}).get("status")))
            st.caption("Open Review History for earlier reviews.")
        with tabs[3]:
            show_sources(care.get("sources", []))

elif page == "Decision Evolution":
    from decision_evolution_ui import render
    render()

elif page == "Memory Timeline":
    heading("Workspace / Continuity", "Review history", "See earlier verified reviews for the most recently selected patient.")
    report = st.session_state.clinical_result
    if report:
        st.subheader(f"Patient {report['patient_id']}")
        show_history(report)
    else:
        st.info("Open Patients and view a patient record first. P010 is the existing historical-review demonstration.")

elif page == "Restricted Billing":
    heading("Workspace / Finance", "Billing", "View payment and insurance information. Medical information is not displayed here.")
    report = request_patient("billing")
    if report:
        billing = report.get("billing_report", {})
        data = billing.get("billing_summary", {})
        st.subheader(f"Patient {report['patient_id']}")
        cols = st.columns(3)
        invoice = value(data.get("invoice_amount_inr"))
        cols[0].metric("Invoice amount", f"₹{invoice}" if invoice != "Not documented" else invoice)
        cols[1].metric("Insurance", value(data.get("insurance_status")))
        cols[2].metric("Payment", value(data.get("payment_status")))
        st.write("Retrieval status:", label(billing.get("status")))
        show_sources(billing.get("sources", []))
    st.subheader("Access boundaries")
    st.table([{"Scope":"Billing", "Policy":"Allowed"},{"Scope":"Clinical and pharmacy", "Policy":"Denied"},{"Scope":"Clinical memory", "Policy":"Denied"}])
    st.caption("This is an application-level role simulation, not a separately authenticated billing portal.")

elif page == "Governance Lab":
    heading("Trust / Access control", "Privacy & access", "Explore which information each role can access and review recorded activity.")
    st.table([{"Role":"Clinical", "Clinical":"Allow", "Pharmacy":"Deny", "Billing":"Deny"},{"Role":"Pharmacy", "Clinical":"Deny", "Pharmacy":"Allow", "Billing":"Deny"},{"Role":"Care plan", "Clinical":"Allow", "Pharmacy":"Allow", "Billing":"Deny"},{"Role":"Billing", "Clinical":"Deny", "Pharmacy":"Deny", "Billing":"Allow"}])
    st.subheader("Access-denial demonstration")
    st.caption("Try an access request that should be blocked. This demonstrates the application’s access rules without retrieving patient information. It does not test independent server authorization.")
    scenarios = {"Billing → Clinical":("billing","clinical"), "Billing → Pharmacy":("billing","pharmacy"), "Clinical → Billing":("clinical","billing"), "Pharmacy → Clinical":("pharmacy","clinical")}
    choice = st.selectbox("Access request to test", list(scenarios))
    if st.button("Test access restriction", type="primary", use_container_width=True):
        class Sentinel:
            calls = 0
            async def call_tool(self, *args, **kwargs):
                self.calls += 1
                raise RuntimeError("Network disabled for local probe")
        sentinel = Sentinel()
        role, category = scenarios[choice]
        try:
            asyncio.run(SecurityGateway(sentinel, role).retrieve_patient_artifact("P010", category))
            st.session_state.denial_result = (choice, False, "Unexpected access", sentinel.calls)
        except PermissionError:
            st.session_state.denial_result = (choice, sentinel.calls == 0, "Access denied", sentinel.calls)
        except Exception as err:
            st.session_state.denial_result = (choice, False, type(err).__name__, sentinel.calls)
    res = st.session_state.denial_result
    if res and res[0] == choice:
        (st.success if res[1] else st.error)(f"{res[0]} · {res[2]} · upstream calls: {res[3]}")
    st.subheader("Access activity")
    events = audit_events()
    cols = st.columns(4)
    for col, stat in zip(cols, ["ALLOWED", "VERIFIED", "DENIED", "ERROR"]):
        col.metric(label(stat), sum(e.get("status") == stat for e in events))
    stat = st.selectbox("Filter access activity", ["ALL", "ALLOWED", "VERIFIED", "DENIED", "ERROR"], format_func=lambda x: "All activity" if x == "ALL" else label(x))
    rows = [e for e in reversed(events) if stat == "ALL" or e.get("status") == stat]
    if rows:
        from datetime import datetime, timedelta, timezone
        def local_time(raw):
            try: return datetime.fromisoformat(raw).astimezone(timezone(timedelta(hours=5, minutes=30))).strftime("%d %b %Y · %H:%M:%S")
            except (TypeError, ValueError): return raw
        names = {"artifact_get":"Retrieve record", "artifact_put":"Store evidence", "conversation_create":"Create conversation", "memory_search":"Recall previous review", "memory_add":"Save review", "conversation_add_message":"Record activity", "decision_handoff":"Share decision"}
        st.dataframe([{"Time (IST)":local_time(e.get("timestamp")), "Agent":label(e.get("role")), "Record type":label(e.get("datapack")), "Activity":names.get(e.get("tool"),label(e.get("tool"))), "Status":label(e.get("status")), "Reason":e.get("reason")} for e in rows[:100]], use_container_width=True, hide_index=True)
        with st.expander("Technical audit details · original event IDs"):
            st.dataframe(rows[:100], use_container_width=True, hide_index=True)
        st.download_button("Download filtered audit events", data=json.dumps(rows,indent=2), file_name="audit_events.json",mime="application/json", use_container_width=True)
    else:
        st.caption("No matching audit events.")
    st.caption("Audit counts include test and live entries. ALLOWED means authorization, not successful retrieval. VERIFIED means artifact verification succeeded. Independent agent credentials are not configured.")

elif page == "Evidence Explorer":
    heading("Trust / Provenance", "Supporting evidence", "See the information used in your most recent review.")
    scope = st.radio("Evidence scope", ["Clinical review", "Billing only"], horizontal=True)
    report = st.session_state.clinical_result if scope == "Clinical review" else st.session_state.billing_result
    if report:
        st.subheader(f"Patient {report['patient_id']}")
        if scope == "Clinical review":
            care = report.get("care_plan", {})
            show_sources(care.get("sources", []))
            with st.expander("Source conversation IDs"):
                show_details({"Conversation ID": care.get("source_conversations", [])}, {"Conversation ID":"Conversation ID"})
        else:
            show_sources(report.get("billing_report", {}).get("sources", []))
    else:
        st.info("Run the corresponding workflow to populate its evidence.")
    st.caption("References are from the last successful report in this session; no new verification is performed by opening this page.")

elif page == "Performance Analytics":
    heading("Research / Evaluation", "Performance analytics", "Measured synthetic-data results and the engineering improvement from exact retrieval.")
    before, after = benchmark_pair()
    if before and after:
        b, a = before[1]["summary"], after[1]["summary"]
        st.subheader("Benchmark comparison")
        cols = st.columns(3)
        cols[0].metric("Original first run", f'{b["patient_pass_rate"]:g}%')
        cols[1].metric("Improved first run", f'{a["patient_pass_rate"]:g}%')
        cols[2].metric("Change", f'{a["patient_pass_rate"]-b["patient_pass_rate"]:+g} points')
        bar("Original search-based test", b["patient_pass_rate"])
        bar("Improved record retrieval test", a["patient_pass_rate"])
        st.caption("These tests measure synthetic record retrieval and review checks, not clinical accuracy. The evidence-check criteria changed between versions.")
        with st.expander("Benchmark methodology and source reports"):
            st.write(f"Original: {before[0].name} · Improved: {after[0].name}. Not a controlled clinical or latency trial.")
        metrics = []
        for k, av in a.get("metrics", {}).items():
            bv = b.get("metrics", {}).get(k, {})
            metrics.append({"Check":label(k), "Original (%)":bv.get("accuracy_percent"), "Artifact (%)":av.get("accuracy_percent")})
        if metrics:
            st.dataframe(metrics, hide_index=True, use_container_width=True)
    else:
        st.info("Both saved full benchmark reports are needed to show the comparison.")
    if after:
        rows = after[1]["patient_results"]
        failed = {r.get("patient_id") for r in rows if r.get("status") != "PASS"}
        first_ids = {r.get("patient_id") for r in rows if r.get("status") == "PASS"}
        retry_data = read_json(EVAL / RETRY)
        if after[0].name == FINAL and isinstance(retry_data, list):
            recovered = {r.get("patient_id") for r in retry_data if r.get("status") == "PASS" and r.get("retrieval_mode") == "artifact" and isinstance(r.get("checks"), dict) and len(r["checks"]) == 19 and all(v is True for v in r["checks"].values())} & failed
            total = after[1]["summary"].get("total_patients", 0)
            if total:
                st.subheader("Retry outcome (reported separately)")
                st.metric("Cumulative patients passed", f"{len(first_ids | recovered)}/{total}")
                st.write("Recovered on individual retry:", ", ".join(sorted(recovered)) or "None")
                st.caption("The original first-run result remains unchanged.")
                with st.expander("Retry report reference"):
                    st.write(RETRY)
    st.subheader("Evaluation reports")
    files = sorted(EVAL.glob("evaluation_*.json"), reverse=True)
    if files:
        report_names = {BASELINE:"Original baseline benchmark",FINAL:"Final record retrieval benchmark"}
        selected = st.selectbox("Select report", files, index=next((i for i,p in enumerate(files) if p.name==FINAL),0), format_func=lambda p: report_names.get(p.name, ("Pilot test · "+p.stem.replace("evaluation_pilot_", "")) if p.name.startswith("evaluation_pilot_") else p.name))
        data = read_json(selected)
        if isinstance(data, dict) and isinstance(data.get("summary"), dict):
            summary = data["summary"]
            rows = data.get("patient_results", [])
            cols = st.columns(4)
            cols[0].metric("Evaluated", summary.get("total_patients", 0))
            cols[1].metric("Passed", summary.get("fully_passed_patients", 0))
            cols[2].metric("Failed / error", summary.get("failed_or_error_patients", 0))
            cols[3].metric("Mean completed time", f'{summary.get("average_completed_workflow_seconds", "—")} s')
            with st.expander("Test configuration"):
                st.caption(f"Retrieval: {summary.get('retrieval_mode','Legacy / not recorded')} · Source traceability version: {summary.get('source_traceability_version',1)}")
            filt = st.selectbox("Patient results", ["All", "Failed / error only"])
            table = [{"Patient":r.get("patient_id"), "Status":r.get("status"), "Failed checks":", ".join(label(x) for x in r.get("failed_checks", [])), "Error":r.get("error_type"), "Time (s)":r.get("execution_time_seconds")} for r in rows if filt == "All" or r.get("status") != "PASS"]
            if table:
                st.dataframe(table, hide_index=True, use_container_width=True)
            else:
                st.caption("No matching patient results.")
            with st.expander("Meko evaluation trace"):
                show_details(data.get("meko_trace", {}), {"conversation_id":"Conversation ID", "message_id":"Message ID", "trace_response":"Trace response"})
            st.download_button("Download original report", data=selected.read_bytes(), file_name=selected.name, mime="application/json", use_container_width=True)
        elif isinstance(data, list):
            st.info(f"Intermediate report: {len(data)} patient results. No final benchmark summary yet.")
        else:
            st.warning("Report unavailable or still being written.")
    else:
        st.info("No evaluation reports found.")

elif page == "User Manual":
    heading("Help / Getting started", "How can we help?", "Learn how to use MedGuardian, one step at a time.")
    st.info("This website uses fictional patient records for demonstration. Do not use it to make medical decisions.")
    st.subheader("Find your way around")
    guide = [
        ("01 · Find a patient", "Patient Workspace", "Open Patients, enter a patient ID such as P010 and select View patient record. You can view the medical history, medication list and any information that needs attention. Try P005 for a review with no flags or P077 for missing lab information."),
        ("02 · See how a review changes", "Decision Evolution", "Start a new P010 case. Choose a simulated review action, confirm the demonstration checkbox and save the review. Select a change to the patient information, then create the next record. Compare Previous record and Current record. Save a new review after checking which earlier decisions need attention."),
        ("03 · See earlier reviews", "Memory Timeline", "First open a patient record. Then open Review History to see previous verified reviews. For a saved Decision Evolution case, open that case again to view its timeline."),
        ("04 · Share a review safely", "Decision Evolution", "After saving a review, test sharing with the Clinical agent. Only a limited verified summary can be shared. Try the Billing agent to see a blocked request."),
        ("05 · Check billing information", "Restricted Billing", "Open Billing, enter a patient ID such as P002 and select View billing record. You will see payment and insurance information, not medical history."),
        ("06 · Understand privacy", "Governance Lab", "Open Privacy & Access. Select an access request and test it. The result shows whether the application blocks the request. You can also inspect recent access activity."),
        ("07 · Understand the supporting information", "Evidence Explorer", "After viewing a patient or billing record, open Evidence to see the information used in the review. Verification refers to the retrieved record, not whether its medical contents are correct."),
        ("08 · Understand the test results", "Performance Analytics", "Open Analytics to compare the original and improved synthetic-data tests. First-run results are shown separately from results after retrying. These numbers do not measure medical accuracy."),
    ]
    for title, target, body in guide:
        with st.expander(title, expanded=title.startswith("02")):
            st.write(body)
            st.button(f"Open {NAV_LABELS[target]}", use_container_width=True, on_click=navigate_to, args=(target,), key=f"manual_{title[:2]}")
    st.subheader("Try these record changes")
    st.table([
        {"Change":"Additional reported allergy", "Review needing attention":"Medication review"},
        {"Change":"HbA1c result becomes unavailable", "Review needing attention":"Lab information"},
        {"Change":"Administrative note correction", "Review needing attention":"None of the tracked reviews"},
    ])
    st.caption("A change may require a new review. It does not authorize a treatment change.")
    st.subheader("Common questions")
    with st.expander("What does Review required mean?"):
        st.write("The system found information that needs attention under its limited review rules. It is not a diagnosis or treatment recommendation. No review flags does not mean the patient is clinically safe.")
    with st.expander("What if a record or review does not load?"):
        st.write("Check that you entered the correct patient ID (P002–P101). If a saved review fails, reload the saved case before trying again. Ask the person managing the demonstration for help if the problem continues.")
    with st.expander("Can I clear the information on my screen?"):
        st.write("Use Session controls below to clear displayed results. This does not delete saved records or reviews.")

elif page == "About":
    heading("About / Our purpose", "About MedGuardian AI", "ContextCon Challenge 06 · Patient Context, Governed")
    st.write("MedGuardian brings patient information and past reviews together so changes are easier to notice, important reviews can be reconsidered, and access restrictions remain visible. It is a research demonstration using fictional records.")
    st.subheader("How the system works")
    for n, body in [("01 · Access gateway", "Fixed application roles authorize clinical, pharmacy, care-plan and billing operations."),("02 · Structured retrieval", "A local reference registry maps patient IDs to Meko artifacts. Retrieved bytes are checked for identity, integrity and record structure."),("03 · Agent coordination", "Deterministic clinical and pharmacy agents feed a rule-based care-plan agent. Billing runs separately."),("04 · Persistent memory", "Historical simulated decisions are retrieved and checked against their stored evidence; current review is independent."),("05 · Evidence-aware decision evolution", "Separate synthetic P010 snapshots compare rule dependencies, preserve earlier reviews and test verified limited memory handoffs."),("06 · Evaluation", "Saved reports measure defined checks on synthetic data. The first-run benchmark and individual retry are reported separately.")]:
        panel(n, body)
    st.subheader("Limitations")
    st.write("Synthetic records only. Not clinical decision software. No independent agent authentication, no comprehensive medication safety assessment and no real-world clinical validation. Navigation is not authentication. Knowledge-base search remains a selectable backend mode; the active mode is shown in Session controls below.")

with st.expander("Session controls"):
    st.caption(f"Retrieval mode · {MODE} | Local prototype · Navigation is not authentication.")
    a,b = st.columns(2)
    if a.button("Refresh local files", use_container_width=True, key="site_refresh"):
        st.rerun()
    if b.button("Clear displayed workspace", use_container_width=True, key="site_clear"):
        for key in ("clinical_result", "billing_result", "denial_result", "ev_case", "ev_view", "ev_handoff", "ev_restore_attempt"):
            st.session_state[key] = None
        if "case" in st.query_params:
            del st.query_params["case"]
        st.rerun()
    st.caption("Clearing displayed results does not delete patient artifacts, saved cases, audit entries or benchmark reports.")
render_site_footer()
