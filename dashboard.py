#!/usr/bin/env python3
"""ADA local responsive dashboard. Standard-library only; no external dependencies."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import signal
import socket
import subprocess
import sys
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse
from voice import settings as ADA_SETTINGS

ROOT = Path(__file__).resolve().parent
HOST = os.environ.get("ADA_DASHBOARD_HOST", "0.0.0.0")
PORT = int(os.environ.get("ADA_DASHBOARD_PORT", "8765"))
STATE_DIR = Path(os.environ.get("ADA_STATE_DIR", Path.home() / ".local/state/ada"))
CONFIG_DIR = Path.home() / ".config/ada"
AUTH_FILE = CONFIG_DIR / "dashboard-auth.json"
AUTH_LOCK = threading.RLock()
MAX_BODY = 4096

HTML = r"""<!doctype html>
<html lang="fa" dir="rtl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#090e1b">
<title>ADA | مرکز کنترل</title>
<style>
:root{color-scheme:dark;--bg:#090e1b;--panel:#111a2b;--panel2:#151f33;--line:#25324a;--muted:#91a0b8;--text:#eef4ff;--cyan:#5eead4;--blue:#60a5fa;--red:#fb7185;--amber:#fbbf24;--green:#34d399}
*{box-sizing:border-box}body{margin:0;background:radial-gradient(ellipse at 82% -15%,#18304a 0,transparent 42%),var(--bg);color:var(--text);font-family:Tahoma,"Vazirmatn",system-ui,sans-serif;min-height:100vh}
button,input{font:inherit}.shell{max-width:1180px;margin:auto;padding:22px 24px 44px}.top{display:flex;align-items:center;justify-content:space-between;gap:14px;margin-bottom:26px}.brand{display:flex;align-items:center;gap:13px}.logo{width:48px;height:48px;border-radius:16px;background:linear-gradient(145deg,#5eead4,#3b82f6);display:grid;place-items:center;color:#071321;font-size:25px;font-weight:900;box-shadow:0 8px 30px #38bdf833}.brand h1{font-size:20px;margin:0 0 4px;letter-spacing:.3px}.brand p{margin:0;color:var(--muted);font-size:12px}.top-right{display:flex;align-items:center;gap:10px}.pill{border:1px solid var(--line);background:#101a2b;border-radius:999px;padding:8px 12px;color:var(--muted);font-size:12px;display:flex;align-items:center;gap:8px}.dot{width:8px;height:8px;border-radius:50%;background:#64748b}.dot.on{background:var(--green);box-shadow:0 0 12px #34d39988}.hero{display:grid;grid-template-columns:1.35fr .65fr;gap:16px;margin-bottom:16px}.panel{background:linear-gradient(150deg,#141f33,#0f1728);border:1px solid var(--line);border-radius:22px;padding:20px;box-shadow:0 16px 40px #0002}.hero-main{min-height:220px;display:flex;flex-direction:column;justify-content:space-between;position:relative;overflow:hidden}.hero-main:after{content:"";position:absolute;width:220px;height:220px;border-radius:50%;border:1px solid #5eead41c;box-shadow:0 0 0 25px #5eead409,0 0 0 50px #5eead406;left:-65px;top:15px;pointer-events:none}.eyebrow{font-size:12px;color:var(--muted);display:flex;gap:8px;align-items:center}.hero-title{font-size:clamp(23px,3vw,34px);font-weight:750;margin:14px 0 7px}.hero-sub{font-size:13px;color:var(--muted);margin:0}.hero-actions{display:flex;gap:10px;margin-top:22px;position:relative;z-index:1}.btn{border:0;border-radius:12px;padding:11px 17px;font-weight:700;cursor:pointer;transition:.18s}.btn:active{transform:scale(.97)}.primary{background:linear-gradient(135deg,#5eead4,#60a5fa);color:#071321}.secondary{background:#202d43;color:var(--text);border:1px solid #34445e}.danger{background:#3a1c2a;color:#fecdd3;border:1px solid #713047}.btn:disabled{opacity:.4;cursor:not-allowed}.uptime{display:flex;flex-direction:column;justify-content:space-between}.uptime strong{font-size:26px;direction:ltr;text-align:right}.uptime small{color:var(--muted);font-size:12px}.metric-grid{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin:0 0 16px}.metric{padding:16px}.metric-head{display:flex;align-items:center;justify-content:space-between;color:var(--muted);font-size:12px}.metric-icon{width:34px;height:34px;border-radius:11px;background:#1e3048;display:grid;place-items:center;color:var(--cyan);font-size:16px}.metric-value{font-size:16px;font-weight:700;margin-top:14px}.metric-note{font-size:11px;color:var(--muted);margin-top:5px}.content{display:grid;grid-template-columns:1.05fr .95fr;gap:16px}.section-title{display:flex;align-items:center;justify-content:space-between;margin-bottom:16px}.section-title h2{font-size:14px;margin:0}.section-title span{font-size:11px;color:var(--muted)}.steps{display:grid;gap:12px}.step{display:flex;align-items:center;gap:12px;padding:11px 12px;background:#0d1626;border:1px solid #202d43;border-radius:13px}.step-icon{width:35px;height:35px;display:grid;place-items:center;border-radius:11px;background:#1b2b40;color:var(--blue)}.step-copy{flex:1;min-width:0}.step-copy b{font-size:12px;display:block}.step-copy small{font-size:10px;color:var(--muted)}.state{font-size:10px;color:var(--muted);white-space:nowrap}.state.good{color:var(--green)}.state.warn{color:var(--amber)}.log{height:245px;overflow:auto;background:#080e19;border:1px solid #202d43;border-radius:13px;padding:10px;direction:rtl}.logline{font:11px/1.8 ui-monospace,monospace;color:#b8c5d9;border-bottom:1px solid #182235;padding:4px 2px;overflow-wrap:anywhere}.logline:last-child{border:0}.empty{color:var(--muted);font-size:12px;text-align:center;padding:35px 5px}.footer{display:flex;justify-content:space-between;gap:12px;color:#71819b;font-size:10px;padding:17px 3px}.toast{position:fixed;bottom:22px;left:50%;transform:translateX(-50%);background:#1d2c43;border:1px solid #3b506c;border-radius:12px;padding:11px 16px;font-size:12px;opacity:0;pointer-events:none;transition:.2s;z-index:10}.toast.show{opacity:1}.auth{position:fixed;inset:0;background:#050914eF;display:grid;place-items:center;padding:20px;z-index:20}.auth-card{width:min(390px,100%);background:#111b2d;border:1px solid var(--line);border-radius:20px;padding:24px}.auth-card h2{margin:0 0 8px;font-size:19px}.auth-card p{color:var(--muted);font-size:12px;line-height:1.8}.auth-card input{width:100%;padding:13px;border:1px solid #34445e;border-radius:11px;background:#081120;color:white;direction:ltr;margin:8px 0 12px}.settings-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}.setting{background:#0d1626;border:1px solid #202d43;border-radius:13px;padding:13px;min-width:0}.setting label{display:flex;justify-content:space-between;align-items:center;gap:10px;font-size:12px;font-weight:700}.setting small{display:block;color:var(--muted);font-size:10px;line-height:1.7;margin-top:6px}.setting input[type=range]{width:100%;accent-color:var(--cyan);margin-top:12px}.setting select{width:100%;margin-top:10px;background:#081120;color:white;border:1px solid #34445e;border-radius:9px;padding:10px}.setting input[type=checkbox]{width:19px;height:19px;accent-color:var(--cyan)}.setting-value{direction:ltr;color:var(--cyan);font-variant-numeric:tabular-nums}.settings-actions{display:flex;align-items:center;gap:12px;margin-top:14px}.warning-note{color:var(--amber);font-size:11px;line-height:1.8;margin-top:12px}@media(max-width:760px){.settings-grid{grid-template-columns:1fr}}.guide-tools{display:flex;gap:10px;align-items:center;margin:0 0 14px}.guide-search{flex:1;min-width:0;background:#081120;color:var(--text);border:1px solid #34445e;border-radius:11px;padding:12px;font:inherit}.guide-count{font-size:11px;color:var(--muted);white-space:nowrap}.guide-group{border:1px solid #25324a;border-radius:14px;background:#0d1626;margin-top:10px;overflow:hidden}.guide-group summary{cursor:pointer;padding:14px 15px;font-size:13px;font-weight:700;list-style:none}.guide-group summary::-webkit-details-marker{display:none}.guide-group summary:after{content:'＋';float:left;color:var(--cyan)}.guide-group[open] summary:after{content:'−'}.guide-items{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:9px;padding:0 12px 12px}.guide-command{padding:11px 12px;background:#111d30;border:1px solid #263650;border-radius:11px;min-width:0}.guide-command b{display:block;font-size:12px;margin-bottom:5px;color:#eaf3ff}.guide-command span{display:block;font-size:11px;color:var(--muted);line-height:1.8}.guide-note{font-size:11px;color:var(--amber);line-height:1.9;margin-top:12px}.guide-empty{display:none;color:var(--muted);font-size:12px;text-align:center;padding:20px}@media(max-width:760px){.guide-items{grid-template-columns:1fr}.guide-tools{align-items:stretch;flex-direction:column}.guide-count{text-align:left}}.hidden{display:none!important}
@media(max-width:760px){.shell{padding:15px 13px 30px}.top{align-items:flex-start;margin-bottom:17px}.brand h1{font-size:17px}.brand p{font-size:10px}.logo{width:42px;height:42px}.top-right .pill{padding:7px 9px;font-size:10px}.hero{grid-template-columns:1fr}.hero-main{min-height:205px}.uptime{min-height:105px;display:grid;grid-template-columns:1fr 1fr;align-items:center}.uptime strong{font-size:22px}.metric-grid{grid-template-columns:repeat(2,1fr);gap:9px}.metric{padding:13px}.content{grid-template-columns:1fr;gap:12px}.panel{padding:16px;border-radius:18px}.log{height:210px}.hero-actions .btn{flex:1;padding:12px 8px;font-size:12px}.footer{font-size:9px}}
</style>
</head>
<body>
<div class="shell">
<header class="top">
 <div class="brand"><div class="logo">A</div><div><h1>ADA <span style="color:#5eead4">/</span> مرکز کنترل</h1><p>دستیار صوتی هوشمند · پنل مدیریت محلی</p></div></div>
 <div class="top-right"><div class="pill"><i class="dot" id="liveDot"></i><span id="topStatus">در حال بررسی</span></div></div>
</header>
<section class="hero">
 <div class="panel hero-main">
  <div><div class="eyebrow"><span class="dot" id="heroDot"></span><span id="heroEyebrow">وضعیت دستیار</span></div><div class="hero-title" id="heroTitle">در حال بررسی وضعیت آدا...</div><p class="hero-sub" id="heroSub">اتصال به سرویس محلی</p></div>
  <div class="hero-actions"><button class="btn primary" id="startBtn" onclick="action('start')">▶ شروع آدا</button><button class="btn danger" id="stopBtn" onclick="action('stop')">■ توقف</button><button class="btn secondary" id="restartBtn" onclick="action('restart')">↻ راه‌اندازی مجدد</button></div>
 </div>
 <div class="panel uptime"><div><div class="eyebrow">زمان فعالیت این نشست</div><strong id="uptime">۰۰:۰۰:۰۰</strong></div><div><small>آخرین رویداد</small><div class="metric-value" id="lastEvent">هنوز رویدادی ثبت نشده</div></div></div>
</section>
<section class="metric-grid">
 <div class="panel metric"><div class="metric-head"><span>حالت شنود</span><span class="metric-icon">◉</span></div><div class="metric-value" id="modeValue">نامشخص</div><div class="metric-note" id="modeNote">منتظر اتصال</div></div>
 <div class="panel metric"><div class="metric-head"><span>تشخیص گفتار</span><span class="metric-icon">波</span></div><div class="metric-value" id="asrValue">آماده‌سازی</div><div class="metric-note">TinyASR · فارسی</div></div>
 <div class="panel metric"><div class="metric-head"><span>تأیید هویت صوتی</span><span class="metric-icon">⌁</span></div><div class="metric-value" id="identityValue">محافظت فعال</div><div class="metric-note">اجرای فرمان فقط پس از تأیید</div></div>
 <div class="panel metric"><div class="metric-head"><span>پاسخ صوتی</span><span class="metric-icon">♫</span></div><div class="metric-value" id="ttsValue">آماده‌سازی</div><div class="metric-note">Tiny-Ava · خروجی صدا</div></div>
</section>
<section class="content">
 <div class="panel"><div class="section-title"><h2>وضعیت اجزای آدا</h2><span>به‌روزرسانی خودکار</span></div><div class="steps">
  <div class="step"><div class="step-icon">🎙</div><div class="step-copy"><b>میکروفون و شنود</b><small>ورودی زنده از PipeWire</small></div><span class="state" id="micState">نامشخص</span></div>
  <div class="step"><div class="step-icon">◌</div><div class="step-copy"><b>تشخیص بیدارباش</b><small>عبارت «آدا»</small></div><span class="state" id="wakeState">نامشخص</span></div>
  <div class="step"><div class="step-icon">⌘</div><div class="step-copy"><b>موتور تشخیص گفتار</b><small>پردازش محلی فارسی</small></div><span class="state" id="asrState">نامشخص</span></div>
  <div class="step"><div class="step-icon">◈</div><div class="step-copy"><b>تشخیص هویت گوینده</b><small>کنترل دسترسی فرمان‌ها</small></div><span class="state good" id="idState">محافظت فعال</span></div>
  <div class="step"><div class="step-icon">♫</div><div class="step-copy"><b>موتور پاسخ صوتی</b><small>تولید و پخش گفتار</small></div><span class="state" id="ttsState">نامشخص</span></div>
 </div></div>
 <div class="panel"><div class="section-title"><h2>گزارش زنده فعالیت</h2><span id="logCount">۰ رویداد</span></div><div class="log" id="log"><div class="empty">هنوز گزارشی دریافت نشده است.</div></div></div>
</section>
<section class="panel" id="commandGuide" style="margin-top:16px">
 <div class="section-title"><h2>راهنمای کامل فرمان‌های آدا</h2><span>نمونه‌های قابل گفتن</span></div>
 <div class="guide-tools"><input id="guideSearch" class="guide-search" type="search" placeholder="جست‌وجوی فرمان یا موضوع…" oninput="filterGuide()"><span class="guide-count" id="guideCount">۳۵ نمونه فرمان</span></div>
 <details class="guide-group" open><summary>فرمان‌های عمومی و اطلاعات دستگاه</summary><div class="guide-items">
  <div class="guide-command" data-search="وضعیت سیستم حال سیستم وضعیت رزبری مشخصات سیستم دمای cpu دمای پردازنده"><b>وضعیت سیستم</b><span>«وضعیت سیستم»، «دمای پردازنده» یا «مشخصات سیستم»</span></div>
  <div class="guide-command" data-search="اینترنت اتصال شبکه پینگ"><b>وضعیت اینترنت و شبکه</b><span>«اینترنت وصله؟»، «وضعیت اتصال شبکه» یا «پینگ»</span></div>
  <div class="guide-command" data-search="آب و هوا هواشناسی دمای هوا شهر"><b>آب‌وهوا</b><span>«هوا چطوره؟»، «آب و هوای سنندج» یا «دمای هوای تهران»</span></div>
  <div class="guide-command" data-search="ساعت زمان تاریخ امروز"><b>ساعت و تاریخ</b><span>«ساعت چنده؟»، «ساعت الان» یا «امروز چندمه؟»</span></div>
  <div class="guide-command" data-search="اسم دستگاه نام دستگاه مدل رزبری سیستم عامل نسخه سیستم"><b>مشخصات دستگاه</b><span>«اسم دستگاه چیه؟»، «مدل رزبری» یا «سیستم عامل چیه؟»</span></div>
  <div class="guide-command" data-search="عدد تصادفی یه عدد یک عدد"><b>عدد تصادفی</b><span>«یه عدد تصادفی بگو»</span></div>
  <div class="guide-command" data-search="تست صدا صداتو تست کن"><b>آزمایش صدای آدا</b><span>«صداتو تست کن» یا «تست صدا»</span></div>
  <div class="guide-command" data-search="شوخی جوک"><b>شوخی و جوک</b><span>«یه جوک بگو» یا «شوخی کن»</span></div>
  <div class="guide-command" data-search="ترمینال خط فرمان باز کن"><b>باز کردن ترمینال</b><span>«ترمینال رو باز کن» یا «خط فرمان رو باز کن»</span></div>
  <div class="guide-command" data-search="خروج تمام پایان خاموش"><b>پایان کار آدا</b><span>«خروج»، «تمام» یا «پایان»</span></div>
 </div></details>
 <details class="guide-group"><summary>موسیقی و پخش فایل‌ها</summary><div class="guide-items">
  <div class="guide-command" data-search="آهنگ موسیقی موزیک پخش"><b>پخش موسیقی</b><span>«آهنگ پخش کن»، «موسیقی پخش کن» یا «آهنگ تصادفی پخش کن»</span></div>
  <div class="guide-command" data-search="شاد غمگین احساسی آهنگ"><b>انتخاب حال‌وهوای موسیقی</b><span>«آهنگ شاد پخش کن» یا «آهنگ غمگین پخش کن»؛ بر اساس نام فایل و پوشه</span></div>
  <div class="guide-command" data-search="خواننده هنرمند نام آهنگ عنوان آهنگ"><b>پخش خواننده یا آهنگ مشخص</b><span>«یه آهنگ از [نام خواننده] پخش کن» یا «[نام آهنگ] رو پخش کن»</span></div>
  <div class="guide-command" data-search="پلی لیست لیست پخش پوشه"><b>پخش پلی‌لیست یا پوشه</b><span>«پلی‌لیست [نام] رو پخش کن» یا «از پوشه [نام] آهنگ پخش کن»</span></div>
  <div class="guide-command" data-search="فلش usb حافظه"><b>پخش از فلش</b><span>«از فلش آهنگ پخش کن»؛ اگر چند حافظه باشد، شماره فلش را انتخاب کن.</span></div>
  <div class="guide-command" data-search="مکث توقف موسیقی نگه دار"><b>مکث موسیقی</b><span>«مکث کن»، «موسیقی رو متوقف کن» یا «آهنگ رو نگه دار»</span></div>
  <div class="guide-command" data-search="ادامه پخش آهنگ"><b>ادامه پخش</b><span>«ادامه بده» یا «پخش رو ادامه بده»</span></div>
  <div class="guide-command" data-search="آهنگ بعدی قبلی"><b>رفتن به آهنگ بعدی یا قبلی</b><span>«آهنگ بعدی» یا «آهنگ قبلی»</span></div>
  <div class="guide-command" data-search="صدا زیاد کم بلندتر آرام تر"><b>تنظیم بلندی موسیقی</b><span>«صدا رو زیاد کن»، «صدا رو کم کن» یا «بلندتر»</span></div>
  <div class="guide-command" data-search="بی صدا قطع وصل صدا"><b>قطع و وصل صدای موسیقی</b><span>«صدا رو قطع کن» یا «صدا رو وصل کن»</span></div>
  <div class="guide-command" data-search="اسم آهنگ نام آهنگ چه آهنگی پخش"><b>نام آهنگ در حال پخش</b><span>«اسم آهنگ چیه؟» یا «چه آهنگی پخش می‌شه؟»</span></div>
  <div class="guide-command" data-search="بستن پخش کننده موسیقی"><b>بستن پخش‌کننده</b><span>«موسیقی رو ببند» یا «پخش‌کننده رو ببند»</span></div>
 </div></details>
 <details class="guide-group"><summary>خودرو (حالت شبیه‌سازی)</summary><div class="guide-items">
  <div class="guide-command" data-search="همه شیشه ها پایین بالا باز ببند"><b>همه شیشه‌ها</b><span>«همه شیشه‌ها رو پایین بده» یا «همه شیشه‌ها رو ببند»</span></div>
  <div class="guide-command" data-search="شیشه راننده شاگرد عقب چپ عقب راست"><b>شیشهٔ هر سمت</b><span>«شیشه راننده رو پایین بده»، «شیشه شاگرد رو ببند»، «شیشه عقب چپ رو باز کن»</span></div>
  <div class="guide-command" data-search="چراغ کابین چراغ داخل چراغ سقف روشن خاموش"><b>چراغ کابین</b><span>«چراغ کابین رو روشن کن» یا «چراغ داخل رو خاموش کن»</span></div>
  <div class="guide-command" data-search="برق تجهیزات لوازم وصل قطع"><b>برق تجهیزات جانبی</b><span>«برق تجهیزات رو وصل کن» یا «برق لوازم رو قطع کن»</span></div>
  <div class="guide-command" data-search="تست رله"><b>تست رله</b><span>«رله‌ها رو تست کن»</span></div>
  <div class="guide-command" data-search="وضعیت خودرو شیشه تجهیزات رله"><b>گزارش وضعیت شبیه‌ساز</b><span>«وضعیت خودرو»، «وضعیت شیشه‌ها» یا «وضعیت تجهیزات خودرو»</span></div>
 </div><p class="guide-note">این فرمان‌ها فقط وضعیت یک شبیه‌ساز نرم‌افزاری را تغییر می‌دهند؛ به شیشه، چراغ، رله یا سخت‌افزار واقعی خودرو متصل نیستند.</p></details>
 <details class="guide-group"><summary>یادداشت، یادآوری و برنامه روزانه</summary><div class="guide-items">
  <div class="guide-command" data-search="یادداشت جدید یادداشت کن ثبت یادداشت"><b>ثبت یادداشت</b><span>«یادداشت کن [متن یادداشت]» یا «یادداشت جدید [متن]»</span></div>
  <div class="guide-command" data-search="آخرین یادداشت یادداشتم رو بخون یادداشت هام"><b>خواندن یادداشت‌ها</b><span>«آخرین یادداشتم رو بخون» یا «یادداشت‌هام»</span></div>
  <div class="guide-command" data-search="یادآوری دقیقه بعد از"><b>یادآوری پس از چند دقیقه</b><span>«یادآوری کن [متن] در ۵ دقیقه»</span></div>
  <div class="guide-command" data-search="یادآوری ساعت"><b>یادآوری در ساعت مشخص</b><span>«یادآوری کن [متن] ساعت ۱۸:۳۰»</span></div>
  <div class="guide-command" data-search="یادآوری های من چه یادآوری"><b>فهرست یادآوری‌ها</b><span>«یادآوری‌های من» یا «چه یادآوری دارم؟»</span></div>
  <div class="guide-command" data-search="قرار ثبت کن ساعت برنامه امروز قرارهای امروز"><b>ثبت قرار</b><span>«قرار ثبت کن [عنوان قرار] ساعت ۱۸:۳۰»</span></div>
  <div class="guide-command" data-search="برنامه امروز قرارهای امروز امروز چه برنامه"><b>برنامه امروز</b><span>«امروز چه برنامه‌ای دارم؟» یا «قرارهای امروز»</span></div>
 </div></details>
 <details class="guide-group"><summary>ایمیل</summary><div class="guide-items">
  <div class="guide-command" data-search="ایمیل جدید چک بررسی صندوق ایمیل"><b>بررسی صندوق ورودی</b><span>«ایمیل جدید دارم؟»، «ایمیل‌هام رو چک کن» یا «صندوق ایمیل»</span></div>
  <div class="guide-command" data-search="ایمیل جستجو درباره حاوی عبارت"><b>جست‌وجوی ایمیل</b><span>«ایمیل‌های درباره [عبارت] رو پیدا کن» یا «ایمیل حاوی [عبارت]»</span></div>
  <div class="guide-command" data-search="همه ایمیل خوانده شده علامت بزن تایید لغو"><b>علامت‌گذاری ایمیل‌های خوانده‌نشده</b><span>«همه ایمیل‌ها رو خوانده‌شده کن»؛ آدا برای تأیید می‌پرسد، سپس بگو «بله» یا «لغو».</span></div>
 </div><p class="guide-note">فرمان‌های ایمیل به تنظیم اتصال IMAP در فایل credentials.env نیاز دارند. بررسی و جست‌وجو فقط صندوق ورودی را می‌خوانند؛ علامت‌گذاری همه ایمیل‌ها وضعیت پیام‌ها را تغییر می‌دهد و نیازمند تأیید است.</p></details>
 <div class="guide-empty" id="guideEmpty">فرمانی با این عبارت پیدا نشد.</div>
 <p class="guide-note">روش استفاده: ابتدا بگو «آدا»، منتظر پاسخ بیدارباش بمان و سپس فرمان را بگو. بعضی فرمان‌ها به نصب برنامه‌های جانبی، فایل موسیقی، اینترنت یا تنظیم حساب ایمیل نیاز دارند.</p>
</section>
<section class="panel" style="margin-top:16px">
 <div class="section-title"><h2>تنظیمات آدا</h2><span>ذخیره روی رزبری‌پای</span></div>
 <div class="settings-grid">
  <div class="setting"><label for="speakerVerification">تأیید هویت گوینده <input id="speakerVerification" type="checkbox"></label><small>در حالت خاموش، هر فردی که صدایش به میکروفون برسد می‌تواند فرمان بدهد و محدودیت مجوز پروفایل‌ها اعمال نمی‌شود.</small></div>
  <div class="setting"><label for="ttsEnabled">پاسخ صوتی آدا <input id="ttsEnabled" type="checkbox"></label><small>خاموش کردن این گزینه فقط صدای پاسخ را غیرفعال می‌کند؛ پاسخ‌ها در گزارش متنی باقی می‌مانند.</small></div>
  <div class="setting"><label for="speakerThreshold">آستانه تطبیق هویت <span class="setting-value" id="speakerThresholdValue"></span></label><input id="speakerThreshold" type="range" min="0.40" max="0.90" step="0.01"><small>مقدار بالاتر سخت‌گیری تشخیص صاحب صدا را بیشتر می‌کند.</small></div>
  <div class="setting"><label for="speakerMargin">فاصله اطمینان بین گویندگان <span class="setting-value" id="speakerMarginValue"></span></label><input id="speakerMargin" type="range" min="0" max="0.20" step="0.01"><small>برای جلوگیری از اشتباه گرفتن دو پروفایل صوتی.</small></div>
  <div class="setting"><label for="wakeThreshold">حساسیت شنیدن «آدا» <span class="setting-value" id="wakeThresholdValue"></span></label><input id="wakeThreshold" type="range" min="0.50" max="0.98" step="0.01"><small>مقدار کمتر حساس‌تر است و احتمال بیدارباش اشتباه را افزایش می‌دهد.</small></div>
  <div class="setting"><label for="wakeTimeout">مهلت گفتن فرمان (ثانیه) <span class="setting-value" id="wakeTimeoutValue"></span></label><input id="wakeTimeout" type="range" min="3" max="30" step="1"></div>
  <div class="setting"><label for="ttsVoice">صدای گوینده</label><select id="ttsVoice"><option value="mana">مانا</option><option value="parisa">پریسا</option></select><small>صداهای داخلی مدل Tiny-Ava؛ صدای دلخواه جدید نیازمند مدل جداگانه است.</small></div>
  <div class="setting"><label for="ttsPlayer">خروجی پخش صدا</label><select id="ttsPlayer"><option value="mpv">MPV</option><option value="pw-play">PipeWire</option></select></div>
  <div class="setting"><label for="ttsSpeed">سرعت گفتار <span class="setting-value" id="ttsSpeedValue"></span></label><input id="ttsSpeed" type="range" min="0.75" max="1.35" step="0.05"></div>
  <div class="setting"><label for="ttsPitchShift">زیر و بمی صدا <span class="setting-value" id="ttsPitchShiftValue"></span></label><input id="ttsPitchShift" type="range" min="-4" max="4" step="0.5"></div>
  <div class="setting"><label for="ttsPitchRange">دامنه زیر و بمی <span class="setting-value" id="ttsPitchRangeValue"></span></label><input id="ttsPitchRange" type="range" min="0.70" max="1.50" step="0.05"></div>
  <div class="setting"><label for="ttsVolume">بلندی صدای پاسخ <span class="setting-value" id="ttsVolumeValue"></span></label><input id="ttsVolume" type="range" min="0.20" max="1.50" step="0.05"></div>
  <div class="setting"><label for="ttsGuard">مکث پس از پاسخ (ثانیه) <span class="setting-value" id="ttsGuardValue"></span></label><input id="ttsGuard" type="range" min="0.10" max="2" step="0.05"></div>
 </div>
 <div class="setting" style="margin-top:12px"><label for="wakePhrase">عبارت بیدارباش جدید</label><input id="wakePhrase" type="text" maxlength="32" value="آدا" style="width:100%;margin-top:10px;background:#081120;color:white;border:1px solid #34445e;border-radius:9px;padding:10px"><small>برای ثبت نمونه جدید، چند بار این عبارت را در ۷ ثانیه تکرار کن. ضبط از میکروفون خود رزبری‌پای انجام می‌شود؛ هنگام ضبط، آدا موقتاً متوقف می‌شود.</small><button class="btn secondary" style="margin-top:10px" onclick="enrollWakePhrase()">ضبط و ثبت عبارت بیدارباش</button></div>
 <div class="warning-note">تغییر تنظیمات هنگام اجرای آدا باعث راه‌اندازی مجدد سرویس می‌شود تا همه گزینه‌ها اعمال شوند. خاموش کردن تأیید هویت، امنیت فرمان‌های صوتی را کاهش می‌دهد.</div>
 <div class="settings-actions"><button class="btn primary" onclick="saveSettings()">ذخیره و اعمال تنظیمات</button><button class="btn secondary" onclick="loadSettings()">بازخوانی</button></div>
</section>
<footer class="footer"><span>ADA · Local-first voice assistant</span><span>اتصال امن محلی · بدون ارسال داده به فضای ابری</span></footer>
</div>
<div class="toast" id="toast"></div>
<div class="auth" id="auth"><div class="auth-card"><h2 id="authTitle">تنظیم رمز آدا</h2><p id="authDescription">در اولین اتصال، رمز دلخواهت را تعیین کن.</p><input id="passwordInput" type="password" placeholder="رمز دلخواه" autocomplete="current-password"><button class="btn primary" style="width:100%" onclick="login()">ثبت رمز و ورود</button></div></div>
<script>
let password=window.ADAConfig?.loadPassword?.()||localStorage.getItem('ada-dashboard-password')||'',lastLogs='',polling=false,authConfigured=false;
const $=id=>document.getElementById(id);
function toast(t){$('toast').textContent=t;$('toast').classList.add('show');setTimeout(()=>$('toast').classList.remove('show'),2300)}
async function api(path,method='GET',body=null){const r=await fetch(path,{method,body:body===null?undefined:JSON.stringify(body),headers:{'X-ADA-Password':password,'Content-Type':'application/json'}});if(r.status===401)throw Error('رمز واردشده درست نیست');const d=await r.json();if(!r.ok)throw Error(d.error||'خطای ارتباط');return d}
async function login(){password=$('passwordInput').value.trim();if(password.length<6){toast('رمز باید حداقل ۶ نویسه داشته باشد.');return}try{if(!authConfigured){const r=await fetch('/api/auth/setup',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({password})});const d=await r.json();if(!r.ok)throw Error(d.error||'ثبت رمز ناموفق بود');authConfigured=true}await refresh();await loadSettings();window.ADAConfig?.savePassword?.(password);localStorage.setItem('ada-dashboard-password',password);$('auth').classList.add('hidden');toast('رمز آدا ثبت شد')}catch(e){password='';toast(e.message)}}
async function initializeAuth(){const r=await fetch('/api/auth/status');const d=await r.json();authConfigured=!!d.configured;$('authTitle').textContent=authConfigured?'ورود به مرکز کنترل':'انتخاب رمز برای آدا';$('authDescription').textContent=authConfigured?'رمز دسترسی آدا را وارد کن.':'هنوز رمزی تنظیم نشده؛ رمز دلخواهت را بساز.';if(password&&authConfigured){try{await refresh();$('auth').classList.add('hidden');return}catch(_){password='';window.ADAConfig?.clearPassword?.();localStorage.removeItem('ada-dashboard-password')}}$('auth').classList.remove('hidden')}
function faNum(v){return String(v).replace(/\d/g,d=>'۰۱۲۳۴۵۶۷۸۹'[+d])}
function setState(id,t,good=false){$(id).textContent=t;$(id).className='state'+(good?' good':'')}
function render(s){const running=s.running,mode=s.mode||'stopped';const verification=s.settings?.speaker_verification_enabled!==false;$('identityValue').textContent=verification?'محافظت فعال':'تأیید هویت خاموش';setState('idState',verification?'محافظت فعال':'بدون تأیید هویت',verification);$('liveDot').className='dot'+(running?' on':'');$('heroDot').className='dot'+(running?' on':'');$('topStatus').textContent=running?'آدا فعال است':'آدا متوقف است';$('heroEyebrow').textContent=running?'دستیار در حال اجرا':'دستیار خاموش است';$('heroTitle').textContent=running?(mode==='command'?'در حال شنیدن فرمان':mode==='mute'?'در حال پاسخ‌گویی':'منتظر عبارت بیدارباش'):'آدا در حالت توقف است';$('heroSub').textContent=running?'سرویس صوتی روی رزبری‌پای فعال است':'برای فعال‌کردن شنود، دکمه شروع را بزن';$('startBtn').disabled=running;$('stopBtn').disabled=!running;$('restartBtn').disabled=!running;$('uptime').textContent=s.uptime||'۰۰:۰۰:۰۰';$('lastEvent').textContent=s.last_event||'هنوز رویدادی ثبت نشده';$('modeValue').textContent=mode==='command'?'دریافت فرمان':mode==='mute'?'پخش پاسخ':mode==='wake'?'انتظار بیدارباش':'متوقف';$('modeNote').textContent=mode==='command'?'پنجره فرمان باز است':mode==='mute'?'میکروفون موقتاً بی‌صداست':mode==='wake'?'در انتظار «آدا»':'دستیار اجرا نیست';$('asrValue').textContent=running?'فعال':'خاموش';$('identityValue').textContent=verification?'محافظت فعال':'تأیید هویت خاموش';$('ttsValue').textContent=running?'فعال':'خاموش';setState('micState',running?(mode==='mute'?'موقتاً بی‌صدا':'در حال دریافت'):'خاموش',running);setState('wakeState',running?'فعال':'متوقف',running);setState('asrState',running?'فعال':'متوقف',running);setState('ttsState',running?'آماده':'متوقف',running);setState('idState',verification?'محافظت فعال':'بدون تأیید هویت',verification);const lines=s.logs||[];const key=lines.join('\n');if(key!==lastLogs){lastLogs=key;$('log').innerHTML=lines.length?lines.map(x=>'<div class="logline">'+escapeHtml(x)+'</div>').join(''):'<div class="empty">هنوز گزارشی دریافت نشده است.</div>';$('log').scrollTop=$('log').scrollHeight}$('logCount').textContent=faNum(lines.length)+' رویداد'}
function escapeHtml(s){return String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
async function refresh(){if(polling)return;polling=true;try{const s=await api('/api/status');render(s);$('auth').classList.add('hidden')}finally{polling=false}}
async function action(name){try{const r=await api('/api/'+name,'POST');toast(r.message);await refresh()}catch(e){toast(e.message)}}
const settingFields={speakerThreshold:['speaker_threshold','speakerThresholdValue'],speakerMargin:['speaker_margin','speakerMarginValue'],wakeThreshold:['wake_threshold','wakeThresholdValue'],wakeTimeout:['wake_timeout','wakeTimeoutValue'],ttsSpeed:['tts_speed','ttsSpeedValue'],ttsPitchShift:['tts_pitch_shift','ttsPitchShiftValue'],ttsPitchRange:['tts_pitch_range','ttsPitchRangeValue'],ttsVolume:['tts_volume','ttsVolumeValue'],ttsGuard:['tts_guard','ttsGuardValue']};
function updateSettingLabels(){for(const [id,entry] of Object.entries(settingFields))$(entry[1]).textContent=$(id).value}
for(const id of Object.keys(settingFields))$(id).addEventListener('input',updateSettingLabels);
async function loadSettings(){try{const data=await api('/api/settings');const x=data.settings;$('speakerVerification').checked=x.speaker_verification_enabled;$('ttsEnabled').checked=x.tts_enabled;$('ttsVoice').value=x.tts_voice;$('ttsPlayer').value=x.tts_player;for(const [id,entry] of Object.entries(settingFields))$(id).value=x[entry[0]];updateSettingLabels()}catch(e){toast(e.message)}}
async function saveSettings(){const data={speaker_verification_enabled:$('speakerVerification').checked,tts_enabled:$('ttsEnabled').checked,tts_voice:$('ttsVoice').value,tts_player:$('ttsPlayer').value};for(const [id,entry] of Object.entries(settingFields))data[entry[0]]=Number($(id).value);try{const result=await api('/api/settings','POST',data);toast(result.message);await refresh();await loadSettings()}catch(e){toast(e.message)}}
async function enrollWakePhrase(){const phrase=$('wakePhrase').value.trim();if(!phrase||phrase.length>32){toast('عبارت باید بین ۱ تا ۳۲ نویسه باشد.');return}if(!confirm('آدا موقتاً متوقف می‌شود و میکروفون رزبری‌پای ۷ ثانیه ضبط می‌کند. آماده‌ای؟'))return;try{const result=await api('/api/wakeword/enroll','POST',{phrase});toast(result.message);await refresh()}catch(e){toast(e.message)}}
function filterGuide(){const q=$('guideSearch').value.trim().toLocaleLowerCase();let visible=0;document.querySelectorAll('.guide-group').forEach(group=>{let count=0;group.querySelectorAll('.guide-command').forEach(item=>{const match=!q||(item.innerText+' '+(item.dataset.search||'')).toLocaleLowerCase().includes(q);item.style.display=match?'':'none';if(match){count++;visible++}});group.style.display=count?'':'none';if(q&&count)group.open=true});$('guideEmpty').style.display=visible?'none':'block';$('guideCount').textContent=visible+' نمونه فرمان';}
initializeAuth().then(()=>{if(password)loadSettings()}).catch(e=>toast(e.message));
setInterval(()=>{if(password)refresh().catch(e=>{if(e.message.includes('رمز')){$('auth').classList.remove('hidden');password='';localStorage.removeItem('ada-dashboard-password')}})},1500);
</script>
</body></html>"""


def load_auth() -> dict | None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    try:
        data = json.loads(AUTH_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("salt") and data.get("hash"):
            return data
    except (OSError, ValueError, TypeError):
        pass
    return None


def save_password(password: str) -> None:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 310_000)
    payload = {"algorithm": "pbkdf2_sha256", "iterations": 310_000, "salt": salt.hex(), "hash": digest.hex()}
    temporary = AUTH_FILE.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload), encoding="utf-8")
    try:
        temporary.chmod(0o600)
    except OSError:
        pass
    os.replace(temporary, AUTH_FILE)
    try:
        AUTH_FILE.chmod(0o600)
    except OSError:
        pass


def verify_password(password: str) -> bool:
    config = load_auth()
    if not config:
        return False
    try:
        salt = bytes.fromhex(config["salt"])
        expected = bytes.fromhex(config["hash"])
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, int(config.get("iterations", 310_000)))
        return hmac.compare_digest(actual, expected)
    except (ValueError, KeyError, TypeError):
        return False

class AssistantController:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.process: subprocess.Popen[str] | None = None
        self.started_at = 0.0
        self.mode = "stopped"
        self.last_event = ""
        self.logs: deque[str] = deque(maxlen=100)
        self.reader: threading.Thread | None = None

    def _log(self, line: str) -> None:
        line = line.strip()
        if not line:
            return
        with self.lock:
            self.logs.append(time.strftime("%H:%M:%S") + "  " + line[:500])
            self.last_event = line[:100]
            if "capture mode -> " in line:
                mode = line.rsplit("capture mode -> ", 1)[1].strip()
                if mode in {"wake", "command", "mute"}:
                    self.mode = mode

    def _read_output(self, proc: subprocess.Popen[str]) -> None:
        assert proc.stdout is not None
        for line in proc.stdout:
            self._log(line)
        with self.lock:
            if self.process is proc:
                self.mode = "stopped"
                self._log("فرایند آدا متوقف شد.")

    def start(self) -> tuple[bool, str]:
        with self.lock:
            if self.process is not None and self.process.poll() is None:
                return False, "آدا از قبل در حال اجراست."
            env = os.environ.copy()
            env["ADA_FLOW_DEBUG"] = "1"
            env["ADA_ASR_DEBUG"] = "1"
            try:
                proc = subprocess.Popen(
                    [sys.executable, "-u", str(ROOT / "voice.py")],
                    cwd=str(ROOT), env=env, stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    text=True, encoding="utf-8", errors="replace", bufsize=1,
                    start_new_session=True,
                )
            except OSError as exc:
                return False, f"اجرای آدا ناموفق بود: {exc}"
            self.process = proc
            self.started_at = time.monotonic()
            self.mode = "wake"
            self._log("درخواست راه‌اندازی آدا ارسال شد.")
            self.reader = threading.Thread(target=self._read_output, args=(proc,), daemon=True)
            self.reader.start()
            return True, "آدا راه‌اندازی شد."

    def stop(self) -> tuple[bool, str]:
        with self.lock:
            proc = self.process
            if proc is None or proc.poll() is not None:
                self.mode = "stopped"
                return False, "آدا در حال اجرا نیست."
        try:
            os.killpg(proc.pid, signal.SIGTERM)
            proc.wait(timeout=5)
        except ProcessLookupError:
            pass
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.wait(timeout=2)
        with self.lock:
            self.mode = "stopped"
        return True, "آدا متوقف شد."

    def status(self) -> dict:
        with self.lock:
            running = self.process is not None and self.process.poll() is None
            elapsed = int(time.monotonic() - self.started_at) if running else 0
            h, rem = divmod(elapsed, 3600)
            m, s = divmod(rem, 60)
            uptime = f"{h:02d}:{m:02d}:{s:02d}" if running else "۰۰:۰۰:۰۰"
            return {"running": running, "mode": self.mode if running else "stopped",
                    "uptime": uptime, "last_event": self.last_event,
                    "logs": list(self.logs)[-60:]}


CONTROLLER = AssistantController()


class Handler(BaseHTTPRequestHandler):
    server_version = "ADA-Dashboard/1.0"

    def log_message(self, fmt: str, *args) -> None:
        print("ADA dashboard:", fmt % args)

    def _json(self, status: int, data: dict) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict:
        try:
            length = min(int(self.headers.get("Content-Length", "0")), MAX_BODY)
            data = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
            return data if isinstance(data, dict) else {}
        except (ValueError, UnicodeDecodeError):
            return {}

    def _authorized(self) -> bool:
        supplied = self.headers.get("X-ADA-Password", "")
        if not load_auth() or not verify_password(supplied):
            self._json(401, {"error": "رمز دسترسی نامعتبر است."})
            return False
        return True

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/":
            body = HTML.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        if path == "/api/auth/status":
            self._json(200, {"configured": load_auth() is not None})
            return
        if path == "/api/status":
            if self._authorized():
                status = CONTROLLER.status()
                status["settings"] = ADA_SETTINGS.load_settings()
                self._json(200, status)
            return
        if path == "/api/settings":
            if self._authorized():
                self._json(200, {"settings": ADA_SETTINGS.load_settings()})
            return
        self._json(404, {"error": "مسیر پیدا نشد."})

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/auth/setup":
            password = str(self._read_json().get("password", ""))
            if len(password) < 6 or len(password) > 256:
                self._json(400, {"error": "رمز باید بین ۶ تا ۲۵۶ نویسه باشد."})
                return
            with AUTH_LOCK:
                if load_auth() is not None:
                    self._json(409, {"error": "رمز قبلاً تنظیم شده است؛ با همان رمز وارد شو."})
                    return
                save_password(password)
            self._json(200, {"ok": True, "message": "رمز ثبت شد."})
            return
        if not self._authorized():
            return
        if path == "/api/wakeword/enroll":
            phrase = str(self._read_json().get("phrase", "آدا")).strip()
            if not phrase or len(phrase) > 32:
                self._json(400, {"error": "عبارت بیدارباش باید بین ۱ تا ۳۲ نویسه باشد."})
                return
            was_running = CONTROLLER.status()["running"]
            if was_running:
                CONTROLLER.stop()
            python = ROOT / ".venv/bin/python"
            executable = str(python if python.is_file() else Path(sys.executable))
            try:
                result = subprocess.run(
                    [executable, str(ROOT / "voice/wakeword.py"), "enroll", "--seconds", "7", "--phrase", phrase],
                    cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
                )
                if result.returncode != 0:
                    detail = (result.stderr or result.stdout or "ضبط نمونه ناموفق بود.").strip()[-700:]
                    self._json(500, {"error": detail})
                    return
                message = "نمونه عبارت بیدارباش ثبت شد."
            except (OSError, subprocess.TimeoutExpired) as exc:
                self._json(500, {"error": "ضبط نمونه ناموفق بود: " + str(exc)})
                return
            finally:
                if was_running:
                    CONTROLLER.start()
            self._json(200, {"ok": True, "message": message, "output": result.stdout[-700:]})
            return
        if path == "/api/settings":
            try:
                changes = self._read_json()
                settings = ADA_SETTINGS.save_settings(changes)
                was_running = CONTROLLER.status()["running"]
                restarted = False
                if was_running:
                    CONTROLLER.stop()
                    ok, message = CONTROLLER.start()
                    restarted = bool(ok)
                    if not ok:
                        self._json(409, {"error": "تنظیمات ذخیره شد اما راه‌اندازی مجدد ناموفق بود: " + message, "settings": settings})
                        return
                self._json(200, {"ok": True, "restarted": restarted, "settings": settings,
                                 "message": "تنظیمات ذخیره و اعمال شد." if restarted else "تنظیمات ذخیره شد؛ با شروع بعدی آدا اعمال می‌شود."})
            except (ValueError, OSError) as exc:
                self._json(400, {"error": str(exc)})
            return
        if path == "/api/start":
            ok, message = CONTROLLER.start()
        elif path == "/api/stop":
            ok, message = CONTROLLER.stop()
        elif path == "/api/restart":
            CONTROLLER.stop()
            ok, message = CONTROLLER.start()
        else:
            self._json(404, {"error": "مسیر پیدا نشد."})
            return
        self._json(200 if ok else 409, {"ok": ok, "message": message})


class PhoneAudioRelay:
    """Authenticate the phone, then relay raw audio to voice.py on loopback."""

    def __init__(self, host: str = "0.0.0.0", port: int = 8766) -> None:
        self.host, self.port = host, port
        self.stop_event = threading.Event()
        self.server: socket.socket | None = None
        self.thread: threading.Thread | None = None

    def start(self) -> None:
        self.thread = threading.Thread(target=self._serve, name="ada-phone-relay", daemon=True)
        self.thread.start()

    def _serve(self) -> None:
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            server.bind((self.host, self.port))
            server.listen(2)
            server.settimeout(1.0)
            self.server = server
            print(f"Phone microphone relay port: {self.port}")
            while not self.stop_event.is_set():
                try:
                    client, address = server.accept()
                except socket.timeout:
                    continue
                except OSError:
                    break
                threading.Thread(target=self._handle, args=(client, address), daemon=True).start()
        except OSError as exc:
            print(f"ADA phone audio relay unavailable: {exc}", file=sys.stderr)
        finally:
            try:
                server.close()
            except OSError:
                pass

    def _handle(self, client: socket.socket, address) -> None:
        upstream = None
        try:
            client.settimeout(5.0)
            credential = bytearray()
            while len(credential) <= 257 and b"\n" not in credential:
                part = client.recv(1)
                if not part:
                    return
                credential.extend(part)
            if len(credential) > 257 or b"\n" not in credential:
                return
            password = bytes(credential).split(b"\n", 1)[0].decode("utf-8", errors="strict")
            if not verify_password(password):
                return
            upstream = socket.create_connection(("127.0.0.1", 8767), timeout=3.0)
            client.sendall(b"OK\n")
            client.settimeout(None)
            upstream.settimeout(None)
            print(f"ADA phone microphone connected: {address[0]}", flush=True)
            import select
            peers = (client, upstream)
            while not self.stop_event.is_set():
                readable, _, exceptional = select.select(peers, [], peers, 1.0)
                if exceptional:
                    break
                for source in readable:
                    data = source.recv(8192)
                    if not data:
                        return
                    target = upstream if source is client else client
                    target.sendall(data)
        except (OSError, UnicodeDecodeError, ValueError):
            pass
        finally:
            for item in (client, upstream):
                if item is not None:
                    try:
                        item.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
                    try:
                        item.close()
                    except OSError:
                        pass
            print(f"ADA phone microphone disconnected: {address[0]}", flush=True)

    def stop(self) -> None:
        self.stop_event.set()
        if self.server is not None:
            try:
                self.server.close()
            except OSError:
                pass
        if self.thread is not None:
            self.thread.join(timeout=2)


def local_addresses() -> list[str]:
    found = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            address = info[4][0]
            if not address.startswith("127."):
                found.add(address)
    except OSError:
        pass
    return sorted(found)


def main() -> int:
    if not (ROOT / "voice.py").is_file():
        print("ADA dashboard: voice.py پیدا نشد.", file=sys.stderr)
        return 2
    phone_relay = PhoneAudioRelay()
    phone_relay.start()
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print("╭────────────────────────────────────────────╮")
    print("│          ADA · مرکز کنترل محلی             │")
    print("╰────────────────────────────────────────────╯")
    print(f"Dashboard port: {PORT}")
    for address in local_addresses():
        print(f"Open on phone: http://{address}:{PORT}")
    if not local_addresses():
        print(f"Open on LAN: http://<RASPBERRY-PI-IP>:{PORT}")
    print("Password:", "configured" if load_auth() else "not set; set on first connection")
    print(f"Auth config: {AUTH_FILE}")
    print("Dashboard server ready. Press Ctrl+C to stop.")
    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        print("\nADA dashboard: shutting down...")
    finally:
        CONTROLLER.stop()
        phone_relay.stop()
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
