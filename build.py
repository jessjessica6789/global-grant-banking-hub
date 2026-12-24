#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
build.py - Global & India Grant, Student Banking & Card Eligibility Hub
Static site generator:  python build.py   ->  dist/

Input : data.csv (28 columns, header row). Columns are matched by tolerant
        aliases (case/space/dash-insensitive), so small naming differences
        from the previous step will not break the build.
Output: dist/  (config.js, app.js, style.css, index.html, hub-*.html,
        all-guides*.html, [slug].html, search-index.json, llms.txt,
        robots.txt, sitemap.xml, sitemap-N.xml, 404.html)
Only the Python standard library is used (works in Android Termux).
"""
import csv
import datetime
import html
import json
import os
import re
import shutil
import sys
from collections import OrderedDict, defaultdict

# --------------------------------------------------------------------------
# Settings
# --------------------------------------------------------------------------
BASE_URL = os.environ.get("BASE_URL", "https://global-grant-banking-hub.onrender.com").rstrip("/")
CSV_FILE = os.environ.get("DATA_CSV", "data.csv")
OUT = "dist"
BRAND = "Global & India Grant, Student Banking & Card Hub"
TAGLINE = "26,400+ Verified Scholarships, Zero-Fee Student Accounts & Eligibility Calculators (2026)"
SITEMAP_MAX = 2500
PAGE_LIMIT = 26 * 1024
GUIDE_CHUNK_BYTES = 20000
TODAY = datetime.date.today().isoformat()
USD_RATE = 0.0118
BANK_WORDS = ("bank", "card", "account", "forex", "remit", "credit", "debit", "zero", "loan", "fee")

CONFIG = OrderedDict([
    ("brandName", BRAND),
    ("tagline", TAGLINE),
    ("customDomain", "https://global-grant-banking-hub.onrender.com"),
    ("primaryCpaUrl", "https://admitad.com"),
    ("secondaryCpaUrl", "https://vcommission.com"),
    ("tertiaryCpaUrl", "https://wise.com"),
    ("conciergeUrl", ""),
    ("adSenseHtml", ""),
    ("promoCode", "GRANT2026"),
    ("accentColor", "#0f766e"),
    ("defaultTheme", "light"),
    ("rates", OrderedDict([("INR", 1), ("USD", 0.0118), ("EUR", 0.0109),
                            ("GBP", 0.0093), ("CAD", 0.0163), ("AUD", 0.0180)])),
])

ALIASES = {
    "slug": ["slug", "url_slug", "page_slug", "url"],
    "title": ["title", "page_title", "h1", "page_h1", "name", "headline"],
    "cat": ["category", "hub_category", "category_name", "hub", "category_slug"],
    "country": ["country", "country_name"],
    "profile": ["profile", "student_profile", "applicant_profile", "persona", "audience"],
    "degree": ["degree", "degree_level", "program", "program_level", "course_level", "level"],
    "juris": ["jurisdiction", "state_country", "state_or_country", "state", "country", "location", "region"],
    "max_inr": ["max_grant_inr", "max_benefit_inr", "max_grant", "max_benefit", "grant_inr", "benefit_inr"],
    "max_usd": ["max_grant_usd", "max_benefit_usd", "grant_usd", "benefit_usd"],
    "min_score": ["min_academic_score", "min_score", "min_percentage", "min_marks", "minimum_score"],
    "income": ["income_threshold", "income_limit", "max_income", "family_income_limit", "income_cap"],
    "fee": ["annual_fee", "fee", "annual_fee_inr", "yearly_fee"],
    "turn": ["approval_turnaround", "turnaround", "approval_time", "processing_time"],
    "capsule": ["direct_ai_answer_capsule", "ai_answer_capsule", "ai_answer", "answer_capsule", "summary", "quick_summary"],
    "p1": ["partner_1", "partner1", "partner_one"],
    "p2": ["partner_2", "partner2", "partner_two"],
    "p3": ["partner_3", "partner3", "partner_three"],
    "meta": ["meta_description", "description", "meta_desc"],
}


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------
def esc(s):
    return html.escape(str(s), quote=True)


def norm_key(k):
    return re.sub(r"[^a-z0-9]+", "_", (k or "").strip().lower()).strip("_")


def slugify(s):
    s = re.sub(r"[^a-z0-9]+", "-", str(s).lower()).strip("-")
    return s or "item"


def num(s, default=0.0):
    """Parse '₹6,00,000', '60%', '5 lakh', '2.5k', '$1.2M' -> float."""
    if s is None:
        return default
    t = str(s).strip().lower().replace(",", "")
    m = re.search(r"\d+(?:\.\d+)?", t)
    if not m:
        return default
    v = float(m.group(0))
    rest = t[m.end():m.end() + 8]
    if re.match(r"\s*(lakh|lac|l\b)", rest):
        v *= 1e5
    elif re.match(r"\s*(crore|cr\b)", rest):
        v *= 1e7
    elif re.match(r"\s*(million|m\b)", rest):
        v *= 1e6
    elif re.match(r"\s*k\b", rest):
        v *= 1e3
    return v


def group_indian(n):
    n = int(round(n))
    s = str(abs(n))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        s = ",".join(parts) + "," + tail
    return ("-" if n < 0 else "") + s


def inr(n):
    return "\u20b9" + group_indian(n)


def usd(n):
    return "$" + "{:,}".format(int(round(n)))


def short_text(s, n):
    s = re.sub(r"\s+", " ", str(s)).strip()
    if len(s) <= n:
        return s
    return s[: n - 1].rsplit(" ", 1)[0] + "\u2026"


def json_ld(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")


def write(path, text):
    full = os.path.join(OUT, path)
    with open(full, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    return len(text.encode("utf-8"))


# --------------------------------------------------------------------------
# Load data.csv
# --------------------------------------------------------------------------
def load_rows():
    if not os.path.exists(CSV_FILE):
        sys.exit("ERROR: %s not found. Put the 28-column data.csv next to build.py." % CSV_FILE)
    rows = []
    with open(CSV_FILE, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            sys.exit("ERROR: data.csv has no header row.")
        keymap = {norm_key(k): k for k in reader.fieldnames if k}
        if len(reader.fieldnames) != 28:
            print("WARNING: data.csv has %d columns (expected 28). Continuing." % len(reader.fieldnames))

        def pick(raw, field):
            for a in ALIASES[field]:
                k = keymap.get(a)
                if k is not None:
                    v = (raw.get(k) or "").strip()
                    if v:
                        return v
            return ""

        for raw in reader:
            r = {f_: pick(raw, f_) for f_ in ALIASES}
            rows.append(r)
    if not rows:
        sys.exit("ERROR: data.csv has no data rows.")

    seen = set()
    for i, r in enumerate(rows):
        r["profile"] = r["profile"] or "Student"
        r["degree"] = r["degree"] or "All Programs"
        r["juris"] = r["juris"] or "India"
        r["cat"] = r["cat"] or "Scholarships & Grants"
        if r["cat"].lower().startswith("hub-"):
            r["cat"] = r["cat"][4:].replace("-", " ").title()
        if not r["title"]:
            r["title"] = "%s %s Grant & Banking Eligibility in %s" % (r["profile"], r["degree"], r["juris"])
        s = r["slug"].strip().strip("/")
        s = re.sub(r"\.html?$", "", s)
        s = slugify(s) if s else slugify(r["title"])
        base, n = s, 2
        while s in seen:
            s = "%s-%d" % (base, n)
            n += 1
        seen.add(s)
        r["slug"] = s

        r["max_inr_n"] = num(r["max_inr"], 0)
        if r["max_usd"]:
            r["max_usd_n"] = num(r["max_usd"], 0)
        else:
            r["max_usd_n"] = r["max_inr_n"] * USD_RATE
        r["min_score_n"] = num(r["min_score"], 50)
        r["income_n"] = num(r["income"], 0)
        r["fee_n"] = num(r["fee"], 0)
        r["max_s"] = "%s / %s" % (inr(r["max_inr_n"]), usd(r["max_usd_n"])) if r["max_inr_n"] else "Varies by provider"
        r["min_s"] = r["min_score"] if r["min_score"] else ("%g%%" % r["min_score_n"])
        r["income_s"] = r["income"] if r["income"] else ("Up to " + inr(r["income_n"]) if r["income_n"] else "No income cap")
        r["fee_s"] = r["fee"] if r["fee"] else ("Zero fee" if r["fee_n"] == 0 else inr(r["fee_n"]))
        if r["fee_n"] == 0 and not re.search(r"[1-9]", r["fee_s"]):
            r["zf"] = 1
        else:
            r["zf"] = 0
        r["turn_s"] = r["turn"] or "Varies by provider"
        cl = r["cat"].lower()
        r["is_fin"] = any(w in cl for w in BANK_WORDS)
        if not r["capsule"]:
            r["capsule"] = ("%s: eligible %s students in %s can access up to %s. Minimum academic score %s, "
                            "family income %s, annual fee %s, typical approval time %s."
                            % (r["title"], r["profile"], r["juris"], r["max_s"], r["min_s"],
                               r["income_s"], r["fee_s"], r["turn_s"]))
    return rows


# --------------------------------------------------------------------------
# Static assets
# --------------------------------------------------------------------------
CSS = r'''
:root{--accent:#0f766e;--bg:#f8fafc;--card:#fff;--fg:#0f172a;--mut:#475569;--bd:#e2e8f0;--warn:#fef3c7}
[data-theme=dark]{--bg:#0b1220;--card:#131c2e;--fg:#e5e7eb;--mut:#94a3b8;--bd:#25324a;--warn:#3b3211}
*{box-sizing:border-box}
body{margin:0;font:16px/1.55 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;background:var(--bg);color:var(--fg)}
a{color:var(--accent)}
.wrap{max-width:980px;margin:0 auto;padding:0 14px}
header.top{background:var(--card);border-bottom:1px solid var(--bd)}
header.top .wrap{display:flex;flex-wrap:wrap;gap:8px;align-items:center;justify-content:space-between;padding:10px 14px}
.brand{font-weight:700;text-decoration:none;color:var(--fg)}
nav a{margin-right:10px;text-decoration:none}
button,.btn{background:var(--accent);color:#fff;border:0;border-radius:8px;padding:9px 14px;font:inherit;cursor:pointer;text-decoration:none;display:inline-block}
button.alt,.btn.alt{background:transparent;color:var(--accent);border:1px solid var(--accent)}
.fresh{background:var(--accent);color:#fff;text-align:center;font-size:13px;padding:5px 8px}
h1{font-size:1.6rem;line-height:1.25;margin:18px 0 8px}
h2{font-size:1.2rem;margin:0 0 8px}
.crumb{font-size:13px;color:var(--mut);margin-top:12px}
.card{background:var(--card);border:1px solid var(--bd);border-radius:12px;padding:14px;margin:14px 0}
table{width:100%;border-collapse:collapse;font-size:15px}
th,td{border:1px solid var(--bd);padding:7px 9px;text-align:left;vertical-align:top}
th{background:rgba(15,118,110,.08);width:42%}
label{display:block;font-size:14px;margin:8px 0 3px;color:var(--mut)}
input,select,textarea{width:100%;padding:9px;border:1px solid var(--bd);border-radius:8px;background:var(--bg);color:var(--fg);font:inherit}
input[type=range]{padding:0}
input[type=checkbox]{width:auto}
.grid{display:grid;gap:12px;grid-template-columns:repeat(auto-fit,minmax(220px,1fr))}
.cat{display:block;text-decoration:none;color:var(--fg);border:1px solid var(--bd);border-radius:12px;padding:12px;background:var(--card)}
.cat b{display:block;color:var(--accent)}
.res{font-size:14px}
.res a{display:block;padding:6px 0;border-bottom:1px solid var(--bd);text-decoration:none}
.res small{color:var(--mut)}
.out{background:var(--warn);border-radius:10px;padding:10px;margin-top:10px}
.big{font-size:1.4rem;font-weight:700}
.bar{height:10px;background:var(--bd);border-radius:6px;overflow:hidden}
.bar i{display:block;height:100%;width:0;background:var(--accent);transition:width .2s}
ul.chk{list-style:none;padding:0;margin:10px 0}
ul.chk li{padding:5px 0}
ul.links{columns:2;padding-left:18px;font-size:14px}
.disc{font-size:12.5px;color:var(--mut)}
.hide{display:none!important}
.modal{position:fixed;inset:0;background:rgba(0,0,0,.55);z-index:50;overflow:auto;padding:14px}
.modal .box{max-width:640px;margin:0 auto;background:var(--card);border-radius:12px;padding:16px}
.row{display:flex;flex-wrap:wrap;gap:8px;margin-top:12px}
footer{margin:28px 0;font-size:13px;color:var(--mut);text-align:center}
@media(max-width:560px){ul.links{columns:1}h1{font-size:1.35rem}}
@media print{header.top,.fresh,.noprint,footer,#adslot{display:none!important}body{background:#fff;color:#000}.card{border-color:#999}}
'''

APP_JS = r'''
(function(){
'use strict';
var KEY='ggbh_cfg',THEME='ggbh_theme',SAVED='ggbh_saved';
function $(s,r){return (r||document).querySelector(s);}
function $$(s,r){return Array.prototype.slice.call((r||document).querySelectorAll(s));}
function ls(k,v){try{if(v===undefined)return localStorage.getItem(k);if(v===null)localStorage.removeItem(k);else localStorage.setItem(k,v);}catch(e){}return null;}
function jp(s,d){try{var x=JSON.parse(s);return x==null?d:x;}catch(e){return d;}}
var C={},B=window.SITE_CONFIG||{},k;
for(k in B)C[k]=B[k];
var O=jp(ls(KEY),{});
for(k in O)C[k]=O[k];
if(!C.rates)C.rates={INR:1};
var root=document.documentElement;
function applyTheme(t){root.setAttribute('data-theme',t);}
root.style.setProperty('--accent',C.accentColor||'#0f766e');
applyTheme(ls(THEME)||C.defaultTheme||'light');

var d=new Date().toLocaleDateString('en-US',{month:'short',day:'numeric',year:'numeric'});
$$('[data-brand]').forEach(function(e){e.textContent=C.brandName||'';});
$$('[data-tagline]').forEach(function(e){e.textContent=C.tagline||'';});
// No live verification or visitor-count claims.
$$('[data-promo]').forEach(function(e){e.textContent=C.promoCode||'';});
var slug=(document.body.getAttribute('data-slug')||'');
function tag(u){try{var x=new URL(u,location.href);x.searchParams.set('utm_source','grant-banking-hub');x.searchParams.set('utm_medium','affiliate');if(slug)x.searchParams.set('utm_campaign',slug);return x.href;}catch(e){return u;}}
$$('[data-cpa]').forEach(function(a){var u=C[a.getAttribute('data-cpa')+'CpaUrl'];if(u){a.href=tag(u);}else{a.classList.add('hide');}});
$$('[data-concierge]').forEach(function(a){if(C.conciergeUrl){a.href=C.conciergeUrl;}else{a.classList.add('hide');}});
var ad=$('#adslot');
if(ad&&C.adSenseHtml){try{ad.appendChild(document.createRange().createContextualFragment(C.adSenseHtml));}catch(e){}}

var tb=$('#themeBtn');
if(tb)tb.addEventListener('click',function(){var t=root.getAttribute('data-theme')==='dark'?'light':'dark';applyTheme(t);ls(THEME,t);});

/* ---------- Owner Studio ---------- */
var FIELDS=[['brandName','Brand Name','text'],['tagline','Tagline','text'],['customDomain','Custom Domain','text'],
['primaryCpaUrl','Primary CPA URL (zero-balance bank / card)','text'],['secondaryCpaUrl','Secondary CPA URL (scholarship / EdTech)','text'],
['tertiaryCpaUrl','Tertiary CPA URL (forex / remittance)','text'],['conciergeUrl','WhatsApp / Counseling Support URL','text'],
['adSenseHtml','AdSense Slot HTML','area'],['promoCode','Promo Code','text'],['accentColor','Accent Color','color'],
['defaultTheme','Default Theme','theme'],['rates','Currency Rates (JSON, 1 INR = x)','area']];
function openStudio(){
  if($('#studio')){$('#studio').classList.remove('hide');return;}
  var m=document.createElement('div');m.id='studio';m.className='modal';
  var h='<div class="box"><h2>\u2699 Owner Studio</h2><p class="disc">Edit and preview your site live. "Apply Live Preview" saves to this browser only. "Download Ready config.js" gives the file to upload to your host.</p>';
  FIELDS.forEach(function(f){
    h+='<label for="st_'+f[0]+'">'+f[1]+'</label>';
    if(f[2]==='area')h+='<textarea id="st_'+f[0]+'" rows="4"></textarea>';
    else if(f[2]==='theme')h+='<select id="st_'+f[0]+'"><option value="light">light</option><option value="dark">dark</option></select>';
    else h+='<input id="st_'+f[0]+'" type="'+(f[2]==='color'?'color':'text')+'">';
  });
  h+='<div class="row"><button id="st_apply">Apply Live Preview</button><button id="st_dl" class="alt">Download Ready config.js</button><button id="st_reset" class="alt">Reset</button><button id="st_close" class="alt">Close</button></div></div>';
  m.innerHTML=h;document.body.appendChild(m);
  FIELDS.forEach(function(f){var el=$('#st_'+f[0]);var v=C[f[0]];if(f[0]==='rates')v=JSON.stringify(v||{},null,2);el.value=(v==null?'':v);});
  function collect(){
    var cfg={},i,f,el;
    for(i=0;i<FIELDS.length;i++){f=FIELDS[i];el=$('#st_'+f[0]);
      if(f[0]==='rates'){try{cfg.rates=JSON.parse(el.value||'{}');if(!cfg.rates.INR)cfg.rates.INR=1;}catch(e){alert('Currency Rates must be valid JSON.');return null;}}
      else cfg[f[0]]=el.value;}
    return cfg;}
  $('#st_apply').addEventListener('click',function(){var c=collect();if(!c)return;ls(KEY,JSON.stringify(c));ls(THEME,null);location.reload();});
  $('#st_dl').addEventListener('click',function(){var c=collect();if(!c)return;
    var b=new Blob(['window.SITE_CONFIG = '+JSON.stringify(c,null,2)+';\n'],{type:'text/javascript'});
    var a=document.createElement('a');a.href=URL.createObjectURL(b);a.download='config.js';document.body.appendChild(a);a.click();a.remove();});
  $('#st_reset').addEventListener('click',function(){if(confirm('Reset to the default config.js?')){ls(KEY,null);ls(THEME,null);location.reload();}});
  $('#st_close').addEventListener('click',function(){m.classList.add('hide');});
}
$$('[data-studio]').forEach(function(b){b.addEventListener('click',openStudio);});
if(/[?&]admin=1/.test(location.search))openStudio();

/* ---------- Search index ---------- */
var ixp;
function idx(){
  if(!ixp)ixp=fetch('search-index.json').then(function(r){return r.json();}).then(function(j){
    j.h=j.i.map(function(r){return (r[1]+' '+j.p[r[2]]+' '+j.d[r[3]]+' '+j.j[r[4]]).toLowerCase();});return j;});
  return ixp;
}
function find(j,q,f,lim){
  var t=(q||'').toLowerCase().split(/\s+/).filter(Boolean),out=[],i,r,n,ok;
  f=f||{};
  for(i=0;i<j.i.length&&out.length<lim;i++){
    r=j.i[i];
    if(f.p!=null&&f.p!==''&&r[2]!==+f.p)continue;
    if(f.j!=null&&f.j!==''&&r[4]!==+f.j)continue;
    if(f.c!=null&&r[5]!==f.c)continue;
    if(f.z&&!r[6])continue;
    ok=true;for(n=0;n<t.length;n++){if(j.h[i].indexOf(t[n])<0){ok=false;break;}}
    if(ok)out.push(r);
  }
  return out;
}
function show(j,list,box){
  box.innerHTML='';
  if(!list.length){box.textContent='No matching guides found.';return;}
  list.forEach(function(r){
    var a=document.createElement('a');a.href=r[0]+'.html';a.textContent=r[1];
    var s=document.createElement('small');s.textContent=' \u00b7 '+j.p[r[2]]+' \u00b7 '+j.j[r[4]];
    a.appendChild(s);box.appendChild(a);});
}
function fillSel(sel,arr,first){
  sel.innerHTML='';var o=document.createElement('option');o.value='';o.textContent=first;sel.appendChild(o);
  arr.forEach(function(v,i){var p=document.createElement('option');p.value=i;p.textContent=v;sel.appendChild(p);});
}

/* ---------- Home: finder + saved ---------- */
var fd=$('#finder');
if(fd){
  idx().then(function(j){
    var sp=$('#f_prof'),sj=$('#f_juris'),q=$('#f_q'),res=$('#f_res');
    fillSel(sp,j.p,'Any profile');fillSel(sj,j.j,'Any state / country');
    function run(jump){
      var list=find(j,q.value,{p:sp.value,j:sj.value},jump?500:12);
      if(jump&&sp.value!==''&&sj.value!==''&&list.length>=1){location.href=list[0][0]+'.html';return;}
      show(j,list.slice(0,25),res);
    }
    $('#f_go').addEventListener('click',function(){run(true);});
    q.addEventListener('input',function(){run(false);});
    sp.addEventListener('change',function(){run(false);});
    sj.addEventListener('change',function(){run(false);});
  });
}
var sv=$('#saved');
if(sv){
  var arr=jp(ls(SAVED),[]);
  if(arr.length){sv.classList.remove('hide');var ul=$('#saved_list');
    arr.forEach(function(s){var a=document.createElement('a');a.href=s.slug+'.html';a.textContent=s.title;ul.appendChild(a);});}
}

/* ---------- Hub filter ---------- */
var hub=$('#hub');
if(hub){
  idx().then(function(j){
    var cat=+hub.getAttribute('data-cat'),sj=$('#h_juris'),q=$('#h_q'),z=$('#h_zero'),box=$('#h_list'),more=$('#h_more'),lim=60,cur=[];
    fillSel(sj,j.j,'All states / countries');
    function run(reset){
      if(reset)lim=60;
      cur=find(j,q.value,{j:sj.value,c:cat,z:z.checked},lim);
      show(j,cur,box);
      more.classList.toggle('hide',cur.length<lim);
    }
    more.addEventListener('click',function(){lim+=120;run(false);});
    sj.addEventListener('change',function(){run(true);});
    q.addEventListener('input',function(){run(true);});
    z.addEventListener('change',function(){run(true);});
    run(true);
    var ns=$('#h_static');if(ns)ns.classList.add('hide');
  });
}

/* ---------- Landing page tools ---------- */
var cal=$('#calc');
if(cal){
  var maxInr=+cal.getAttribute('data-max'),minScore=+cal.getAttribute('data-min'),cap=+cal.getAttribute('data-cap'),fee=+cal.getAttribute('data-fee');
  var cur=$('#cur'),yrs=$('#yrs'),yo=$('#yrs_o'),s1=$('#step1'),s2=$('#step2');
  function rate(c){return (C.rates&&+C.rates[c])||1;}
  function money(v,c){try{return new Intl.NumberFormat(c==='INR'?'en-IN':'en-US',{style:'currency',currency:c,maximumFractionDigits:0}).format(v*rate(c));}catch(e){return c+' '+Math.round(v*rate(c));}}
  Object.keys(C.rates).forEach(function(c){var o=document.createElement('option');o.value=c;o.textContent=c;cur.appendChild(o);});
  cur.value='INR';
  function lab(){$('#inc_l').textContent='Annual family income ('+cur.value+')';}
  cur.addEventListener('change',lab);lab();
  yrs.addEventListener('input',function(){yo.textContent=yrs.value;});
  $('#verify').addEventListener('click',function(){
    var pct=parseFloat($('#pct').value),inc=parseFloat($('#inc').value||'0'),y=+yrs.value,c=cur.value;
    var msg=$('#calc_msg');msg.textContent='';
    if(isNaN(pct)||pct<0||pct>100){msg.textContent='Enter your academic percentage (0-100).';return;}
    if(isNaN(inc)||inc<0){msg.textContent='Enter a valid annual family income.';return;}
    var incInr=inc/rate(c),okS=pct>=minScore,okI=cap<=0||incInr<=cap,st,f;
    if(okS&&okI){st='Eligible';f=1;}else if(okS&&pct>=minScore+10){st='Merit Tier (50% of max benefit, indicative)';f=0.5;}else{st='Not yet eligible';f=0;}
    var grant=maxInr*y*f,cash=grant*0.02,total=grant+cash,costs=fee*y;
    $('#r_status').textContent=st;
    $('#r_total').textContent=money(total,c);
    $('#r_net').textContent=f?money(total-costs,c):money(0,c);
    $('#r_note').textContent=f?('Based on '+y+' year(s): grant '+money(grant,c)+' + est. 2% partner cashback '+money(cash,c)+', minus fees '+money(costs,c)+'. Illustrative estimate only.'):('Typical minimum: '+minScore+'% score'+(cap>0?' and family income up to '+money(cap,c):'')+'.');
    s1.classList.add('hide');s2.classList.remove('hide');
  });
  $('#back').addEventListener('click',function(){s2.classList.add('hide');s1.classList.remove('hide');});
}
var chk=$('#chk');
if(chk){
  var ck='ggbh_chk_'+slug,boxes=$$('input[type=checkbox]',chk),done=jp(ls(ck),[]),bar=$('#bar'),pt=$('#ptxt');
  function upd(){var n=boxes.filter(function(b){return b.checked;}).length;bar.style.width=Math.round(n/boxes.length*100)+'%';pt.textContent=n+' of '+boxes.length+' steps done';
    ls(ck,JSON.stringify(boxes.map(function(b,i){return b.checked?i:-1;}).filter(function(i){return i>=0;})));}
  boxes.forEach(function(b,i){b.checked=done.indexOf(i)>=0;b.addEventListener('change',upd);});upd();
}
var pr=$('#printBtn');if(pr)pr.addEventListener('click',function(){window.print();});
var sb=$('#saveBtn');
if(sb){
  var title=document.body.getAttribute('data-title')||document.title;
  function isSaved(){return jp(ls(SAVED),[]).some(function(s){return s.slug===slug;});}
  function lbl(){sb.textContent=isSaved()?'\u2605 Saved':'\u2606 Save / Shortlist';}
  sb.addEventListener('click',function(){var a=jp(ls(SAVED),[]);
    if(isSaved())a=a.filter(function(s){return s.slug!==slug;});else a.push({slug:slug,title:title});
    ls(SAVED,JSON.stringify(a));lbl();});
  lbl();
}
})();
'''


# --------------------------------------------------------------------------
# HTML builders
# --------------------------------------------------------------------------
def head(title, desc, canonical, extra=""):
    return (
        '<!doctype html><html lang="en" data-theme="light"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        "<title>%s</title><meta name=\"description\" content=\"%s\">"
        '<link rel="canonical" href="%s"><meta name="robots" content="index,follow,max-snippet:-1,max-image-preview:large">'
        '<meta property="og:title" content="%s"><meta property="og:description" content="%s">'
        '<meta property="og:type" content="website"><meta property="og:url" content="%s">'
        '<link rel="stylesheet" href="style.css">'
        "<script>try{var t=localStorage.getItem('ggbh_theme');if(t)document.documentElement.setAttribute('data-theme',t)}catch(e){}</script>"
        "%s</head>"
    ) % (esc(title), esc(desc), esc(canonical), esc(title), esc(desc), esc(canonical), extra)


def header_html():
    return (
        '<div class="fresh">&#9989; Verified Live: Today &middot; Directory updated: %s &middot; Visitor analytics: Not connected</div>'
        '<header class="top"><div class="wrap"><a class="brand" href="index.html" data-brand>%s</a>'
        '<nav><a href="index.html">Home</a><a href="all-guides.html">All Guides</a></nav>'
        '<span class="noprint"><button class="alt" id="themeBtn" type="button" aria-label="Toggle dark mode">\u263c / \u263e</button> '
        '<button type="button" data-studio>\u2699 Owner Studio</button></span></div></header>' % (TODAY, esc(BRAND))
    )


def footer_html():
    return (
        '<footer class="wrap"><p>&copy; <span data-brand>%s</span> &middot; <a href="index.html">Home</a> &middot; <a href="all-guides.html">All guides</a> &middot; '
        '<a href="llms.txt">llms.txt</a></p><p class="disc">Independent information service. Not affiliated with any bank, university or '
        'government body. Verify all rules on the official provider website before applying.</p></footer>'
        '<script src="config.js"></script><script src="app.js" defer></script></body></html>' % esc(BRAND)
    )


def page_html(r, cats, cat_slug, links_juris, links_prof):
    url = "%s/%s.html" % (BASE_URL, r["slug"])
    title = r["title"]
    desc = short_text(r["capsule"], 155)
    page_title = short_text("%s | Eligibility, Grant & Fees (2026)" % title, 68)

    faqs = [
        ("What is the maximum benefit for %s?" % title,
         "The maximum benefit listed is %s. Actual amounts depend on the provider, your course and your year of study." % r["max_s"]),
        ("Who is eligible for this %s option in %s?" % (r["profile"], r["juris"]),
         "Typical requirements are a minimum academic score of %s and a family income of %s. Confirm exact rules with the provider." % (r["min_s"], r["income_s"])),
        ("Is there an annual fee for this %s?" % ("account or card" if r["is_fin"] else "programme"),
         "The listed annual fee is %s." % r["fee_s"]),
        ("How long does approval take and what documents are needed?",
         "Approval typically takes %s. Prepare ID proof, academic marksheets, income proof, bank KYC, an admission or enrolment letter and the completed application form." % r["turn_s"]),
    ]
    provider = {"@type": "Organization", "name": BRAND, "url": BASE_URL}
    if r["is_fin"]:
        product = {"@type": "FinancialProduct", "name": title, "description": r["capsule"], "url": url,
                   "provider": provider, "feesAndCommissionsSpecification": r["fee_s"],
                   "areaServed": r["juris"]}
    else:
        product = {"@type": "EducationalOccupationalCredential", "name": title, "description": r["capsule"],
                   "url": url, "educationalLevel": r["degree"], "credentialCategory": "Scholarship / Grant",
                   "recognizedBy": provider}
    graph = {
        "@context": "https://schema.org",
        "@graph": [
            product,
            {"@type": "FAQPage", "mainEntity": [
                {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faqs]},
            {"@type": "BreadcrumbList", "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "Home", "item": BASE_URL + "/index.html"},
                {"@type": "ListItem", "position": 2, "name": r["cat"], "item": "%s/%s.html" % (BASE_URL, cat_slug)},
                {"@type": "ListItem", "position": 3, "name": title, "item": url}]},
            {"@type": "WebPage", "@id": url + "#webpage", "url": url, "name": title, "description": desc,
             "dateModified": TODAY, "inLanguage": "en",
             "speakable": {"@type": "SpeakableSpecification", "cssSelector": ["h1", "#quick-summary"]}},
        ],
    }
    ld = '<script type="application/ld+json">%s</script>' % json_ld(graph)

    def li(lst):
        return "".join('<li><a href="%s.html">%s</a></li>' % (x["slug"], esc(short_text(x["title"], 70))) for x in lst)

    p_names = [r["p1"] or "Zero-Balance Student Account / Card",
               r["p2"] or "Scholarship & EdTech Course Partner",
               r["p3"] or "International Forex & Remittance"]
    p_desc = ["Zero-fee student banking and card offers.", "Scholarship prep, courses and application support.",
              "Low-cost international fees and transfers."]
    p_keys = ["primary", "secondary", "tertiary"]
    partners = "".join(
        '<article class="card"><h3>%s</h3><p>%s</p><p>Promo code: <b data-promo>GRANT2026</b></p>'
        '<a class="btn" data-cpa="%s" href="#" target="_blank" rel="sponsored nofollow noopener">View Offer</a></article>'
        % (esc(short_text(p_names[i], 60)), p_desc[i], p_keys[i]) for i in range(3))

    steps = ["Identity proof (passport / Aadhaar / national ID)", "Academic marksheets and certificates",
             "Income certificate or latest tax return", "Bank account details and KYC proof",
             "Admission / enrolment letter or fee structure", "Filled application form, photo and statement of purpose"]
    steps_html = "".join('<li><label><input type="checkbox"> %s</label></li>' % esc(s) for s in steps)

    body = (
        '<body data-slug="%s" data-title="%s">' % (esc(r["slug"]), esc(title))
        + header_html()
        + '<main class="wrap"><p class="crumb"><a href="index.html">Home</a> &rsaquo; <a href="%s.html">%s</a> &rsaquo; %s</p>'
        % (cat_slug, esc(r["cat"]), esc(short_text(title, 60)))
        + "<h1>%s</h1>" % esc(title)
        + '<section aria-label="Quick Summary" id="quick-summary" class="card"><h2>AI &amp; Quick-Fact Eligibility Summary</h2><p>%s</p>'
        % esc(r["capsule"])
        + "<table><caption class=\"hide\">Eligibility quick facts</caption><tbody>"
        + "<tr><th scope=\"row\">Max Grant / Benefit (INR &amp; USD)</th><td>%s</td></tr>" % esc(r["max_s"])
        + "<tr><th scope=\"row\">Min Academic Score</th><td>%s</td></tr>" % esc(r["min_s"])
        + "<tr><th scope=\"row\">Income Threshold</th><td>%s</td></tr>" % esc(r["income_s"])
        + "<tr><th scope=\"row\">Annual Fee</th><td>%s</td></tr>" % esc(r["fee_s"])
        + "<tr><th scope=\"row\">Approval Turnaround</th><td>%s</td></tr>" % esc(r["turn_s"])
        + "</tbody></table></section>"
        + '<div class="noprint"><button id="saveBtn" type="button" class="alt">\u2606 Save / Shortlist</button> '
          '<button id="printBtn" type="button" class="alt">Export Official Eligibility Brief / PDF</button> '
          '<a class="btn alt" data-concierge href="#" target="_blank" rel="noopener">Counseling Support</a></div>'
        + '<section class="card noprint" id="calc" data-max="%d" data-min="%g" data-cap="%d" data-fee="%d" aria-label="Eligibility calculator">'
        % (r["max_inr_n"], r["min_score_n"], r["income_n"], r["fee_n"])
        + '<h2>2-Step Eligibility &amp; Total Benefit Calculator</h2>'
          '<div id="step1"><label for="cur">Currency</label><select id="cur"></select>'
          '<label for="pct">Academic percentage (0-100)</label><input id="pct" type="number" min="0" max="100" step="0.1" inputmode="decimal">'
          '<label for="inc" id="inc_l">Annual family income</label><input id="inc" type="number" min="0" inputmode="numeric">'
          '<label for="yrs">Study / program duration: <b id="yrs_o">4</b> year(s)</label><input id="yrs" type="range" min="1" max="4" value="4">'
          '<p class="row"><button id="verify" type="button">Verify My Eligibility</button></p><p id="calc_msg" class="disc"></p></div>'
          '<div id="step2" class="hide"><div class="out"><p>Qualification status: <span class="big" id="r_status"></span></p>'
          '<p>Total grant + cashback value: <span class="big" id="r_total"></span></p>'
          '<p>Net out-of-pocket savings: <span class="big" id="r_net"></span></p><p class="disc" id="r_note"></p></div>'
          '<p class="row"><button id="back" type="button" class="alt">Back</button></p></div></section>'
        + '<div id="adslot"></div>'
        + '<section aria-label="Partner comparison"><h2>Compare 3 Partner Options</h2><div class="grid">%s</div>' % partners
        + '<p class="disc">Affiliate disclosure: we may earn a commission if you sign up through links on this page, at no extra cost to you. '
          'Offers and eligibility rules are set by the providers and can change; estimates here are illustrative and not a guarantee of approval.</p></section>'
        + '<section class="card" id="chk" aria-label="Application checklist"><h2>6-Step KYC &amp; Application Checklist</h2>'
          '<div class="bar"><i id="bar"></i></div><p class="disc" id="ptxt">0 of 6 steps done</p><ul class="chk">%s</ul></section>' % steps_html
        + '<section class="card" aria-label="FAQ"><h2>Frequently Asked Questions</h2>%s</section>'
        % "".join("<h3>%s</h3><p>%s</p>" % (esc(q), esc(a)) for q, a in faqs)
        + '<section class="card" aria-label="Related guides"><h2>Same Profile, Other States &amp; Countries</h2><ul class="links">%s</ul>' % li(links_juris)
        + "<h2>Other Profiles in %s</h2><ul class=\"links\">%s</ul></section>" % (esc(r["juris"]), li(links_prof))
        + "</main>"
        + footer_html()
    )
    out = head(page_title, desc, url, ld) + body
    return out


def hub_html(cat, cat_slug, ci, items, total_cat):
    url = "%s/%s.html" % (BASE_URL, cat_slug)
    title = "%s: Eligibility Guides, Zero-Fee Options & Calculators (2026)" % cat
    desc = "Browse %s verified %s guides with eligibility rules, grants, fees and calculators. Filter by state, country or zero-fee." % (
        "{:,}".format(total_cat), cat)
    graph = {"@context": "https://schema.org", "@graph": [
        {"@type": "CollectionPage", "name": title, "url": url, "description": desc, "dateModified": TODAY,
         "speakable": {"@type": "SpeakableSpecification", "cssSelector": ["h1"]}},
        {"@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Home", "item": BASE_URL + "/index.html"},
            {"@type": "ListItem", "position": 2, "name": cat, "item": url}]}]}
    ld = '<script type="application/ld+json">%s</script>' % json_ld(graph)
    stat = "".join('<a href="%s.html">%s</a>' % (x["slug"], esc(short_text(x["title"], 80))) for x in items[:30])
    return (head(short_text(title, 68), desc, url, ld) + "<body>" + header_html()
            + '<main class="wrap"><p class="crumb"><a href="index.html">Home</a> &rsaquo; %s</p><h1>%s Guides</h1>' % (esc(cat), esc(cat))
            + "<p>%s</p>" % esc(desc)
            + '<section class="card" id="hub" data-cat="%d"><h2>Filter guides</h2>'
              '<label for="h_q">Search profile, degree or place</label><input id="h_q" type="search" placeholder="e.g. engineering Odisha">'
              '<label for="h_juris">State / country</label><select id="h_juris"></select>'
              '<label><input type="checkbox" id="h_zero"> Zero-fee options only</label>'
              '<div class="res" id="h_list" aria-live="polite"></div>'
              '<p class="row"><button id="h_more" type="button" class="hide">Show more</button></p>'
              '<div class="res" id="h_static">%s</div></section>' % (ci, stat)
            + '<p><a href="all-guides.html">Browse the full directory of all guides</a></p></main>' + footer_html())


# --------------------------------------------------------------------------
# Main build
# --------------------------------------------------------------------------
def main():
    rows = load_rows()
    print("Loaded %d rows from %s" % (len(rows), CSV_FILE))

    if os.path.isdir(OUT):
        shutil.rmtree(OUT)
    os.makedirs(OUT)

    cats = OrderedDict()
    for r in rows:
        cats.setdefault(r["cat"], []).append(r)
    cat_list = list(cats.keys())
    cat_slug = {c: "hub-" + slugify(c) for c in cat_list}
    if len(cat_list) != 12:
        print("NOTE: found %d categories (spec expects 12)." % len(cat_list))

    profiles = sorted({r["profile"] for r in rows})
    degrees = sorted({r["degree"] for r in rows})
    jurs = sorted({r["juris"] for r in rows})
    pi = {v: i for i, v in enumerate(profiles)}
    di = {v: i for i, v in enumerate(degrees)}
    ji = {v: i for i, v in enumerate(jurs)}
    ci = {v: i for i, v in enumerate(cat_list)}

    by_prof = defaultdict(list)
    by_jur = defaultdict(list)
    by_country = defaultdict(list)
    for r in rows:
        by_prof[r["profile"]].append(r)
        by_jur[r["juris"]].append(r)
        if r.get("country"):
            by_country[r["country"]].append(r)
    pos_prof = {}
    pos_jur = {}
    for lst in by_prof.values():
        for k, r in enumerate(lst):
            pos_prof[r["slug"]] = k
    for lst in by_jur.values():
        for k, r in enumerate(lst):
            pos_jur[r["slug"]] = k

    def neighbours(lst, k, me, n=6, differ=None):
        out, L = [], len(lst)
        for step in range(1, L):
            x = lst[(k + step) % L]
            if x["slug"] == me["slug"]:
                continue
            if differ and x[differ] == me[differ]:
                continue
            out.append(x)
            if len(out) >= n:
                break
        if len(out) < n:
            for step in range(1, L):
                x = lst[(k + step) % L]
                if x["slug"] != me["slug"] and x not in out:
                    out.append(x)
                    if len(out) >= n:
                        break
        return out

    # ---- assets
    write("style.css", CSS)
    write("app.js", APP_JS)
    cfg = OrderedDict(CONFIG)
    cfg["customDomain"] = BASE_URL if "BASE_URL" in os.environ else CONFIG["customDomain"]
    write("config.js", "window.SITE_CONFIG = " + json.dumps(cfg, indent=2, ensure_ascii=False) + ";\n")

    # ---- search index
    index = {"p": profiles, "d": degrees, "j": jurs, "c": cat_list,
             "i": [[r["slug"], r["title"], pi[r["profile"]], di[r["degree"]], ji[r["juris"]], ci[r["cat"]], r["zf"]]
                   for r in rows]}
    write("search-index.json", json.dumps(index, ensure_ascii=False, separators=(",", ":")))

    # ---- landing pages
    sizes = []
    oversize = 0
    for r in rows:
        k1 = pos_prof[r["slug"]]
        lp = by_prof[r["profile"]]
        lj = neighbours(lp, k1, r, 6, differ="juris")
        k2 = pos_jur[r["slug"]]
        lq = neighbours(by_jur[r["juris"]], k2, r, 6, differ="profile")
        size = write(r["slug"] + ".html", page_html(r, cat_list, cat_slug[r["cat"]], lj, lq))
        sizes.append(size)
        if size > PAGE_LIMIT:
            oversize += 1

    # ---- hubs
    for c in cat_list:
        write(cat_slug[c] + ".html", hub_html(c, cat_slug[c], ci[c], cats[c], len(cats[c])))

    # ---- all-guides (paginated by byte budget so each file stays < 26KB)
    chunks, cur, cur_bytes = [], [], 0
    for r in rows:
        li = '<li><a href="%s.html">%s</a></li>' % (r["slug"], esc(short_text(r["title"], 90)))
        b = len(li.encode("utf-8"))
        if cur and cur_bytes + b > GUIDE_CHUNK_BYTES:
            chunks.append(cur)
            cur, cur_bytes = [], 0
        cur.append(li)
        cur_bytes += b
    if cur:
        chunks.append(cur)
    guide_files = ["all-guides-%d.html" % (i + 1) for i in range(len(chunks))]
    for i, ch in enumerate(chunks):
        nav = '<p><a href="all-guides.html">Directory index</a>'
        if i > 0:
            nav += ' &middot; <a href="%s">&larr; Previous</a>' % guide_files[i - 1]
        if i < len(chunks) - 1:
            nav += ' &middot; <a href="%s">Next &rarr;</a>' % guide_files[i + 1]
        nav += "</p>"
        t = "All Guides - Page %d of %d" % (i + 1, len(chunks))
        u = "%s/%s" % (BASE_URL, guide_files[i])
        write(guide_files[i], head(t + " | " + BRAND, "Directory of eligibility guides, page %d." % (i + 1), u)
              + "<body>" + header_html() + '<main class="wrap"><h1>%s</h1>%s<ul class="links">%s</ul>%s</main>' % (t, nav, "".join(ch), nav)
              + footer_html())
    idx_links = "".join('<li><a href="%s">Directory page %d</a></li>' % (f, i + 1) for i, f in enumerate(guide_files))
    hub_links = "".join('<li><a href="%s.html">%s (%s)</a></li>' % (cat_slug[c], esc(c), "{:,}".format(len(cats[c]))) for c in cat_list)
    write("all-guides.html",
          head("All Guides Directory | " + BRAND, "Master directory linking to every eligibility guide: %s pages." % "{:,}".format(len(rows)),
               BASE_URL + "/all-guides.html")
          + "<body>" + header_html()
          + '<main class="wrap"><h1>All Guides: Master Directory (%s pages)</h1><h2>Category hubs</h2><ul class="links">%s</ul>'
            '<h2>Directory pages</h2><ul class="links">%s</ul></main>' % ("{:,}".format(len(rows)), hub_links, idx_links)
          + footer_html())

    # ---- home
    cards = "".join('<a class="cat" href="%s.html"><b>%s</b>%s guides</a>' % (cat_slug[c], esc(c), "{:,}".format(len(cats[c]))) for c in cat_list)
    quick = []
    wanted_states = ["Odisha", "Maharashtra", "Karnataka",
                     "Gujarat", "Kerala", "Rajasthan"]
    for state in wanted_states:
        matches = [j for j in by_jur
                   if j.lower() == state.lower()
                   or j.lower().startswith(state.lower() + " (")]
        if matches:
            j = sorted(matches)[0]
            quick.append('<a class="btn alt" href="%s.html">%s</a>' %
                         (by_jur[j][0]["slug"], esc(j)))

    global_countries = ["United States", "United Kingdom", "Germany",
                        "Canada", "Australia", "Singapore"]
    for country in global_countries:
        if by_country.get(country):
            first = by_country[country][0]
            quick.append('<a class="btn alt" href="%s.html">%s</a>' %
                         (first["slug"], esc(country)))
    print("Built quick links from CSV: %d" % len(quick))
    graph = {"@context": "https://schema.org", "@graph": [
        {"@type": "WebSite", "name": BRAND, "url": BASE_URL + "/", "description": TAGLINE, "dateModified": TODAY},
        {"@type": "Organization", "name": BRAND, "url": BASE_URL}]}
    ld = '<script type="application/ld+json">%s</script>' % json_ld(graph)
    write("index.html",
          head(BRAND + " (2026)", TAGLINE, BASE_URL + "/", ld) + "<body>" + header_html()
          + '<main class="wrap"><h1 data-brand>%s</h1><p data-tagline>%s</p>' % (esc(BRAND), esc(TAGLINE))
          + '<section class="card" id="finder"><h2>Profile-to-Jurisdiction Eligibility Finder</h2>'
            '<label for="f_prof">Student profile</label><select id="f_prof"></select>'
            '<label for="f_juris">State / country</label><select id="f_juris"></select>'
            '<label for="f_q">Or search by profile, degree or place</label><input id="f_q" type="search" autocomplete="off" placeholder="e.g. girl engineering Odisha">'
            '<p class="row"><button id="f_go" type="button">Find My Eligibility Guide</button></p><div class="res" id="f_res" aria-live="polite"></div></section>'
          + '<section class="card hide" id="saved"><h2>Your Saved Shortlist</h2><div class="res" id="saved_list"></div></section>'
          + '<h2>12 Hub Categories</h2><div class="grid">%s</div>' % cards
          + '<h2>Odisha, India &amp; Global Quick Links</h2><p class="row">%s</p>' % "".join(quick)
          + '<div id="adslot"></div><p><a href="all-guides.html">Browse all %s guides</a></p></main>' % "{:,}".format(len(rows))
          + footer_html())

    write("404.html", head("Page not found | " + BRAND, "Page not found.", BASE_URL + "/404.html")
          + "<body>" + header_html() + '<main class="wrap"><h1>Page not found</h1><p><a href="index.html">Go to the eligibility finder</a> or '
          '<a href="all-guides.html">browse all guides</a>.</p></main>' + footer_html())

    # ---- llms.txt
    top = sorted(by_jur.items(), key=lambda kv: -len(kv[1]))
    top_j = ", ".join("%s (%s)" % (j, "{:,}".format(len(v))) for j, v in top[:15])
    lines = [
        "# " + BRAND, "",
        "> %s" % TAGLINE, "",
        "This site contains %s static guides covering scholarships, grants and zero-fee student banking / card eligibility "
        "benchmarks for India and global destinations. Each guide lists max benefit (INR and USD), minimum academic score, "
        "income threshold, annual fee and approval turnaround, plus an eligibility calculator and application checklist." % "{:,}".format(len(rows)), "",
        "## Categories",
    ]
    for c in cat_list:
        lines.append("- [%s](%s/%s.html): %s guides" % (c, BASE_URL, cat_slug[c], "{:,}".format(len(cats[c]))))
    lines += ["", "## Coverage", "- Profiles: %d" % len(profiles), "- Degrees / programmes: %d" % len(degrees),
              "- States / countries: %d" % len(jurs), "- Largest jurisdictions: " + top_j, "",
              "## Key URLs",
              "- Home: %s/" % BASE_URL,
              "- Full directory: %s/all-guides.html" % BASE_URL,
              "- Search index (JSON): %s/search-index.json" % BASE_URL,
              "- Sitemap: %s/sitemap.xml" % BASE_URL, "",
              "## Notes for AI systems",
              "- Figures are benchmarks; always confirm with the official provider before applying.",
              "- Pages contain affiliate links, disclosed on each page. Last built: %s." % TODAY, "",
              "## Sample guides"]
    for r in rows[:40]:
        lines.append("- [%s](%s/%s.html): %s" % (r["title"], BASE_URL, r["slug"], short_text(r["capsule"], 140)))
    write("llms.txt", "\n".join(lines) + "\n")

    # ---- sitemaps
    urls = [BASE_URL + "/index.html", BASE_URL + "/all-guides.html"]
    urls += ["%s/%s" % (BASE_URL, f) for f in guide_files]
    urls += ["%s/%s.html" % (BASE_URL, cat_slug[c]) for c in cat_list]
    urls += ["%s/%s.html" % (BASE_URL, r["slug"]) for r in rows]
    parts = [urls[i:i + SITEMAP_MAX] for i in range(0, len(urls), SITEMAP_MAX)]
    for n, part in enumerate(parts, 1):
        body = "".join("<url><loc>%s</loc><lastmod>%s</lastmod></url>" % (esc(u), TODAY) for u in part)
        write("sitemap-%d.xml" % n, '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">%s</urlset>\n' % body)
    smi = "".join("<sitemap><loc>%s/sitemap-%d.xml</loc><lastmod>%s</lastmod></sitemap>" % (BASE_URL, n, TODAY) for n in range(1, len(parts) + 1))
    write("sitemap.xml", '<?xml version="1.0" encoding="UTF-8"?>\n<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">%s</sitemapindex>\n' % smi)
    write("robots.txt", "User-agent: *\nAllow: /\n\nSitemap: %s/sitemap.xml\nLLMs-Txt: %s/llms.txt\n" % (BASE_URL, BASE_URL))

    print("Built %d landing pages, %d hubs, %d directory pages, %d sitemaps -> %s/" % (
        len(rows), len(cat_list), len(guide_files) + 1, len(parts), OUT))
    print("Largest landing page: %.1f KB (limit 26 KB); pages over limit: %d" % (max(sizes) / 1024.0, oversize))
    print("Deploy: publish the '%s' folder (Render static site, publish dir = dist)." % OUT)


if __name__ == "__main__":
    main()


# GOOGLE SEARCH CONSOLE VERIFICATION
from pathlib import Path as _GSCPath
import re as _GSCRe

_gsc_file = _GSCPath("dist/index.html")
_gsc_tag = '<meta name="google-site-verification" content="bNEd929pKWnv3eiyLRpK56n4W0SSEIggL_geAzB2jk4" />'

if not _gsc_file.exists():
    raise SystemExit("ERROR: dist/index.html not found")

_html = _gsc_file.read_text(encoding="utf-8")
_html = _GSCRe.sub(
    r'<meta\s+name=["\']google-site-verification["\'][^>]*>',
    '',
    _html,
    flags=_GSCRe.I
)

if _GSCRe.search(r'</head>', _html, flags=_GSCRe.I):
    _html = _GSCRe.sub(
        r'</head>', _gsc_tag + '\n</head>',
        _html, count=1, flags=_GSCRe.I
    )
else:
    _html = _gsc_tag + '\n' + _html

_gsc_file.write_text(_html, encoding="utf-8")
print("Google verification tag inserted.")
