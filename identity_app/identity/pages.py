"""The identity service's pages: sign-in, set a password, no access, the person's home, change password and the Director's
access screen. Brand and layout follow the approved previews of 23-Dec-2026."""
from __future__ import annotations

from html import escape

from ._logo import LOGO_DATA_URI as LOGO

CSS = """
:root{--navy:#07234a;--blue:#035fff;--orange:#f45e1e;--mut:#52627a;--line:#dfe5ee;--bg:#f3f6fb}
*{box-sizing:border-box}body{margin:0;font-family:Inter,"Segoe UI",system-ui,sans-serif;color:var(--navy);background:var(--bg)}
button,input,select{font:inherit}a{color:var(--blue)}
.btn{display:inline-flex;align-items:center;justify-content:center;border:1px solid #c5d0e0;border-radius:8px;background:#fff;color:var(--navy);padding:8px 14px;font-size:13px;font-weight:600;cursor:pointer;text-decoration:none}
.btn:hover{background:#f1f6ff}.btn.pri{background:var(--blue);border-color:var(--blue);color:#fff}.btn.pri:hover{background:#0450d6}
.btn:focus-visible,input:focus-visible,select:focus-visible{outline:3px solid #9cc0ff;outline-offset:1px}
.fld{margin-top:18px}.fld label{display:block;font-size:13px;font-weight:600;margin-bottom:6px}
.fld input{width:100%;height:46px;border:1px solid #b7c4d8;border-radius:8px;padding:0 14px;font-size:15px;background:#fff;color:var(--navy)}
.err{margin-top:14px;color:#a3260a;font-size:14px;min-height:20px}.mut{color:var(--mut)}
.top{height:56px;display:flex;align-items:center;gap:14px;padding:0 24px;background:#fff;border-bottom:1px solid var(--line)}
.top img{height:26px}.sep{width:1px;height:26px;background:#c5d0e0}.grow{flex:1}
.chip{display:flex;align-items:center;gap:9px}.av{width:30px;height:30px;border-radius:50%;background:var(--navy);color:#fff;font-size:12px;font-weight:700;display:flex;align-items:center;justify-content:center}
.card{background:#fff;border:1px solid var(--line);border-radius:12px;padding:30px 32px}
.bn i{font-style:normal;color:var(--blue)}.bn b{font-weight:inherit;color:var(--orange)}
"""

APPDESC = {"sales": "Leads, follow-ups and admissions", "hr": "People, leave and attendance",
           "ops": "Batches, trainers and attendance", "placement": "Planned. Appears when granted"}


def _bn(name: str) -> str:
    return f'<span class="bn"><i>{escape(name[:-5])}</i><b>Intel</b></span>' if name.endswith("Intel") else escape(name)


def shell(title: str, body: str, extra_head: str = "") -> str:
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{escape(title)}</title><style>{CSS}</style>{extra_head}</head><body>{body}</body></html>')


def login_page(apps: dict, app: str = "", state: str = "", notice: str = "") -> str:
    tiles = "".join(f'<div style="background:#fff;border:{"1.5px dashed #9fb4d6" if k == "placement" else "1px solid #c9d8f0"};border-radius:12px;padding:16px 18px">'
                    f'<div style="font-size:19px;font-weight:700">{_bn(a.name)}</div><div class="mut" style="font-size:13px;margin-top:4px">{APPDESC.get(k, "")}</div></div>'
                    for k, a in apps.items())
    note = f'<div class="mut" style="margin-top:12px;font-size:14px;color:#0b6b3a">{escape(notice)}</div>' if notice else ""
    return shell("IntelliBI | Sign in", f'''
<div style="display:flex;min-height:100vh;flex-wrap:wrap">
<div style="flex:1 1 420px;background:#eaf1ff;padding:56px 64px;display:flex;flex-direction:column">
<img src="{LOGO}" alt="IntelliBI" style="height:36px;align-self:flex-start">
<h1 style="margin:96px 0 0;font-size:36px;line-height:1.15;letter-spacing:-.8px">One sign-in for every IntelliBI application</h1>
<p class="mut" style="margin:14px 0 0;font-size:16px;line-height:1.5;max-width:440px">Sign in once, then move between your applications from the header. You will only see the ones assigned to you.</p>
<div style="margin-top:40px;display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;max-width:540px">{tiles}</div></div>
<div style="flex:1 1 420px;background:#fff;display:flex;align-items:center;justify-content:center;padding:32px">
<form id="f" style="width:100%;max-width:400px" autocomplete="on">
<div style="width:40px;height:4px;border-radius:2px;background:var(--orange)"></div>
<h2 style="margin:18px 0 0;font-size:28px;letter-spacing:-.5px">Sign in</h2>
<div class="mut" style="margin-top:6px;font-size:15px">Use your IntelliBI work e-mail and password.</div>{note}
<div class="fld"><label for="e">Work e-mail</label><input id="e" name="email" type="email" autocomplete="username" required></div>
<div class="fld"><label for="p">Password</label><input id="p" name="password" type="password" autocomplete="current-password" required></div>
<div class="err" id="m" role="alert"></div>
<button class="btn pri" id="go" style="width:100%;height:48px;font-size:16px;margin-top:4px" type="submit">Sign in</button>
<div class="mut" style="margin-top:18px;font-size:13px;line-height:1.5">First time, or forgot your password? Use the setup link sent by the Director, or ask the Director to send a new one.</div>
<div class="mut" style="margin-top:40px;padding-top:16px;border-top:1px solid var(--line);font-size:12px">Secure connection</div>
</form></div></div>
<script>
var APP={app!r},STATE={state!r};
document.getElementById('f').addEventListener('submit',function(ev){{ev.preventDefault();var b=document.getElementById('go'),m=document.getElementById('m');b.disabled=true;m.textContent='';
fetch('/api/login',{{method:'POST',headers:{{'Content-Type':'application/json','X-IBI':'1'}},credentials:'same-origin',body:JSON.stringify({{email:document.getElementById('e').value,password:document.getElementById('p').value,app:APP,state:STATE}})}})
.then(function(r){{return r.json().then(function(j){{return [r.ok,j];}});}}).then(function(x){{if(x[0]){{location.href=x[1].redirect;}}else{{m.textContent=x[1].error||'Sign-in failed.';b.disabled=false;}}}})
.catch(function(){{m.textContent='The sign-in service did not answer. Please try again.';b.disabled=false;}});}});
</script>''')


def message_page(title: str, text: str, buttons: str = "", user: str = "", logout: bool = True) -> str:
    right = ""
    if user:
        right = (f'<div class="chip"><div class="av">{escape("".join(w[0] for w in user.split()[:2]).upper())}</div>'
                 f'<div style="font-size:13px;font-weight:600">{escape(user)}</div></div>' + ('<a class="btn" href="/logout">Logout</a>' if logout else ""))
    return shell(title, f'''<div class="top"><a href="/" title="Home" aria-label="IntelliBI: Home" style="display:flex"><img src="{LOGO}" alt="IntelliBI"></a><div class="grow"></div>{right}</div>
<div style="display:flex;justify-content:center;padding:64px 16px"><div class="card" style="max-width:480px;text-align:center">
<div style="width:48px;height:48px;border-radius:50%;background:#eaf1ff;display:inline-flex;align-items:center;justify-content:center"><svg width="24" height="24" viewBox="0 0 24 24" aria-hidden="true"><rect x="4" y="10" width="16" height="10" rx="2" fill="none" stroke="#035fff" stroke-width="2"/><path d="M8 10V7a4 4 0 018 0v3" fill="none" stroke="#035fff" stroke-width="2"/></svg></div>
<h1 style="font-size:20px;margin:16px 0 8px">{escape(title)}</h1><p class="mut" style="margin:0;font-size:14px;line-height:1.55">{escape(text)}</p>
<div style="margin-top:22px;display:flex;gap:10px;justify-content:center;flex-wrap:wrap">{buttons}</div></div></div>''')


def setup_page(name: str, token: str, email_local: str) -> str:
    return shell("Set your password", f'''<div class="top"><img src="{LOGO}" alt="IntelliBI"></div>
<div style="display:flex;justify-content:center;padding:48px 16px"><form id="f" class="card" style="width:100%;max-width:440px">
<h1 style="margin:0;font-size:22px">Set your password</h1><p class="mut" style="font-size:14px;line-height:1.5">Hello {escape(name)}. Choose a password for all IntelliBI applications: at least 8 characters with a letter and a number.</p>
<div class="fld"><label for="n">New password</label><input id="n" type="password" autocomplete="new-password" required></div>
<div class="fld"><label for="c">Repeat password</label><input id="c" type="password" autocomplete="new-password" required></div>
<div class="err" id="m" role="alert"></div><button class="btn pri" style="width:100%;height:46px;font-size:15px" type="submit">Save password</button></form></div>
<script>var T={token!r};document.getElementById('f').addEventListener('submit',function(e){{e.preventDefault();var m=document.getElementById('m');m.textContent='';
fetch('/api/setup',{{method:'POST',headers:{{'Content-Type':'application/json','X-IBI':'1'}},body:JSON.stringify({{token:T,new:document.getElementById('n').value,confirm:document.getElementById('c').value}})}})
.then(function(r){{return r.json().then(function(j){{return [r.ok,j];}});}}).then(function(x){{if(x[0]){{location.href='/login?done=1';}}else{{m.textContent=x[1].error;}}}});}});</script>''')


def home_page(name: str, apps: list, default: str, admin: bool) -> str:
    cards = "".join(f'<a class="card" style="display:block;text-decoration:none;color:inherit;padding:18px 20px" href="{escape(a["url"])}/sso/login?next=%2F">'
                    f'<div style="font-size:19px;font-weight:700">{_bn(a["name"])}{" <span class=mut style=font-size:12px>(default)</span>" if a["key"] == default else ""}</div>'
                    f'<div class="mut" style="font-size:13px;margin-top:4px">{APPDESC.get(a["key"], "")}</div></a>' for a in apps)
    adm = '<a class="btn" href="/admin">Manage access</a>' if admin else ""
    return shell("IntelliBI | Your applications", f'''<div class="top"><a href="/" title="Home" aria-label="IntelliBI: Home" style="display:flex"><img src="{LOGO}" alt="IntelliBI"></a><div class="grow"></div>{adm}<a class="btn" href="/account">Change password</a>
<div class="chip"><div class="av">{escape("".join(w[0] for w in name.split()[:2]).upper())}</div><div style="font-size:13px;font-weight:600">{escape(name)}</div></div><a class="btn" href="/logout">Logout</a></div>
<div style="max-width:720px;margin:48px auto;padding:0 16px"><h1 style="margin:0 0 6px;font-size:26px;letter-spacing:-.5px">Your applications</h1><p class="mut" style="margin:0 0 22px">Choose where to go.</p>
<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:14px">{cards}</div></div>''')


def account_page(name: str) -> str:
    return shell("Change password", f'''<div class="top"><a href="/" title="Home" aria-label="IntelliBI: Home" style="display:flex"><img src="{LOGO}" alt="IntelliBI"></a><div class="grow"></div><a class="btn" href="/">Back</a></div>
<div style="display:flex;justify-content:center;padding:48px 16px"><form id="f" class="card" style="width:100%;max-width:440px"><h1 style="margin:0;font-size:22px">Change password</h1>
<p class="mut" style="font-size:14px">{escape(name)}. The new password applies to every IntelliBI application.</p>
<div class="fld"><label for="o">Current password</label><input id="o" type="password" autocomplete="current-password" required></div>
<div class="fld"><label for="n">New password</label><input id="n" type="password" autocomplete="new-password" required></div>
<div class="fld"><label for="c">Repeat new password</label><input id="c" type="password" autocomplete="new-password" required></div>
<div class="err" id="m" role="alert"></div><button class="btn pri" style="width:100%;height:46px;font-size:15px" type="submit">Save password</button></form></div>
<script>document.getElementById('f').addEventListener('submit',function(e){{e.preventDefault();var m=document.getElementById('m');m.style.color='';m.textContent='';
fetch('/api/account/password',{{method:'POST',headers:{{'Content-Type':'application/json','X-IBI':'1'}},body:JSON.stringify({{current:document.getElementById('o').value,new:document.getElementById('n').value,confirm:document.getElementById('c').value}})}})
.then(function(r){{return r.json().then(function(j){{return [r.ok,j];}});}}).then(function(x){{if(x[0]){{m.style.color='#0b6b3a';m.textContent='Password changed.';}}else{{m.textContent=x[1].error;}}}});}});</script>''')


ADMIN_JS = r"""
var APPS=%APPS%, ORDER=['sales','hr','ops','placement'], ME=%ME%;
function api(p,b){return fetch(p,{method:b?'POST':'GET',headers:{'Content-Type':'application/json','X-IBI':'1'},credentials:'same-origin',body:b?JSON.stringify(b):undefined}).then(function(r){return r.json().then(function(j){if(!r.ok)throw new Error(j.error||'Failed');return j;});});}
function esc(s){return String(s==null?'':s).replace(/[&<>"]/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c];});}
function toast(t,bad){var e=document.getElementById('toast');e.textContent=t;e.style.background=bad?'#a3260a':'#07234a';e.style.display='block';clearTimeout(window._t);window._t=setTimeout(function(){e.style.display='none';},3500);}
var DATA=[],FILTER='all',Q='';
function load(){return api('/api/admin/matrix').then(function(j){DATA=j.people;draw();}).then(hist);}
function draw(){
  var rows=DATA.filter(function(p){var q=Q.toLowerCase();if(q&&(p.name+' '+p.emp_id).toLowerCase().indexOf(q)<0)return false;return FILTER==='all'||p.live_apps.length===0;});
  document.getElementById('cAll').textContent='All '+DATA.length;
  document.getElementById('cNone').textContent='No application '+DATA.filter(function(p){return !p.live_apps.length;}).length;
  document.getElementById('rows').innerHTML=rows.map(function(p){
    var none=!p.live_apps.length;
    var tg=ORDER.map(function(a){var on=p.access[a],dis=!APPS[a];return '<div><button class="tg'+(on?' on':'')+'" '+(dis?'disabled title="Not available yet" ':'')+'role="switch" aria-checked="'+on+'" aria-label="'+esc(APPS[a]||a)+' for '+esc(p.name)+'" data-e="'+p.emp_id+'" data-a="'+a+'"><span></span></button></div>';}).join('');
    var opts=p.live_apps.map(function(a){return '<option value="'+a+'"'+(a===p.default_app?' selected':'')+'>'+esc(APPS[a])+'</option>';}).join('')||'<option value="">None</option>';
    var st=p.suspended?'<span class="pill bad">Suspended</span>':(p.hr_status==='Relieved'?'<span class="pill bad">Relieved</span>':'<span class="pill ok">'+esc(p.hr_status==='Probation'?'Active':p.hr_status)+'</span>');
    return '<div class="row"><div><b>'+esc(p.name)+'</b>'+(none?' <span class="tag">No applications</span>':'')+(p.has_password?'':' <span class="tag">No password yet</span>')+'<div class="mut s">'+esc(p.hr_status)+'</div></div><div class="mut s">'+p.emp_id+'</div>'+tg+
      '<div><button class="tg'+(p.chat?' on':'')+'" role="switch" aria-checked="'+p.chat+'" aria-label="Chat for '+esc(p.name)+'" data-chat="'+p.emp_id+'"><span></span></button></div>'+
      '<div><select data-d="'+p.emp_id+'" aria-label="Default application for '+esc(p.name)+'"'+(none?' disabled':'')+'>'+opts+'</select></div><div>'+st+'</div>'+
      '<div><select class="act" data-x="'+p.emp_id+'" aria-label="Actions for '+esc(p.name)+'"><option value="">Actions</option><option value="setup">Send setup link</option><option value="reset">Reset password</option><option value="signout">Sign out everywhere</option><option value="'+(p.suspended?'unsuspend':'suspend')+'">'+(p.suspended?'Reinstate':'Suspend')+'</option></select></div></div>';}).join('');
}
function who(id){var p=DATA.filter(function(x){return x.emp_id===id;})[0];return p?p.name:(id||'');}
function phrase(r){var n=who(r.emp_id),a=APPS[r.detail]||r.detail;
  switch(r.action){case 'access.granted':return 'granted '+a+' to '+n;case 'access.revoked':return 'removed '+a+' from '+n;case 'chat.allowed':return 'switched chat on for '+n;case 'chat.blocked':return 'switched chat off for '+n;case 'default.set':return 'set the default application of '+n+' to '+(a||'none');
  case 'person.suspended':return 'suspended '+n;case 'person.reinstated':return 'reinstated '+n;case 'person.added':return 'added '+n+' from the Employee Master';
  case 'password.setup_link':return 'created a setup link for '+n+(r.detail?' ('+r.detail+')':'');case 'password.setup_link.refused':return 'was refused a setup link for '+n+(r.detail?' ('+r.detail+')':'');case 'password.set':return n+' set a password';case 'password.changed':return n+' changed the password';
  case 'sessions.ended':return 'ended all sessions of '+n+(r.detail?' ('+r.detail+')':'');default:return r.action+' '+n;}}
function hist(){return api('/api/admin/audit').then(function(j){document.getElementById('hist').innerHTML=j.rows.map(function(r){var d=new Date(r.ts*1000);return '<div class="h"><span class="mut">'+d.toLocaleString([], {day:'2-digit',month:'short',year:'numeric',hour:'2-digit',minute:'2-digit'})+'</span><b>'+esc(r.actor===ME?'You':who(r.actor)||r.actor)+'</b><span>'+esc(phrase(r))+'</span></div>';}).join('')||'<div class="h mut">No changes yet.</div>';});}
document.addEventListener('click',function(e){var b=e.target.closest('button.tg');if(b&&b.dataset.chat){var cn=b.getAttribute('aria-checked')!=='true';if(!cn&&!confirm('Remove chat from '+who(b.dataset.chat)+'? They will not see or send messages until it is switched on again.'))return;
  api('/api/admin/chat-access',{emp_id:b.dataset.chat,allowed:cn}).then(function(){toast('Saved');return load();}).catch(function(x){toast(x.message,1);});return;}
  if(b){var on=b.getAttribute('aria-checked')!=='true';
  if(!on&&!confirm('Remove '+(APPS[b.dataset.a])+' from '+b.dataset.e+'?'))return;
  api('/api/admin/access',{emp_id:b.dataset.e,app:b.dataset.a,enabled:on}).then(function(){toast('Saved');return load();}).catch(function(x){toast(x.message,1);});}
  var f=e.target.closest('[data-f]');if(f){FILTER=f.dataset.f;document.querySelectorAll('[data-f]').forEach(function(c){c.classList.toggle('sel',c===f);});draw();}});
document.addEventListener('change',function(e){var s=e.target;
  if(s.dataset.d){api('/api/admin/default',{emp_id:s.dataset.d,app:s.value}).then(function(){toast('Default saved');return load();}).catch(function(x){toast(x.message,1);});}
  if(s.dataset.x&&s.value){var emp=s.dataset.x,v=s.value;s.value='';
    if(v==='setup'||v==='reset'){api('/api/admin/setup-link',{emp_id:emp,reset:v==='reset'}).then(function(j){var url=location.origin+'/setup?token='+j.token;document.getElementById('lnk').value=url;document.getElementById('dlg').showModal();load();}).catch(function(x){toast(x.message,1);});}
    else if(v==='signout'){api('/api/admin/signout',{emp_id:emp}).then(function(){toast('Signed out everywhere');load();});}
    else{api('/api/admin/suspend',{emp_id:emp,suspended:v==='suspend'}).then(function(){toast(v==='suspend'?'Suspended':'Reinstated');load();}).catch(function(x){toast(x.message,1);});}}});
document.getElementById('q').addEventListener('input',function(e){Q=e.target.value;draw();});
document.getElementById('sync').addEventListener('click',function(){api('/api/admin/sync',{}).then(function(j){toast('Employee Master read: '+j.added+' added, '+j.changed+' changed');load();}).catch(function(x){toast(x.message,1);});});
document.getElementById('cp').addEventListener('click',function(){var i=document.getElementById('lnk');i.select();document.execCommand&&document.execCommand('copy');});
load();
"""


def admin_page(name: str, me: str, apps: dict) -> str:
    import json
    labels = {k: a.name for k, a in apps.items() if a.enabled}
    js = ADMIN_JS.replace("%APPS%", json.dumps(labels)).replace("%ME%", json.dumps(me))
    cols = "230px 80px 84px 84px 134px 120px 62px 160px 100px minmax(120px,1fr)"
    th = "".join(f'<div>{escape(t)}</div>' for t in ["Employee", "ID", "SalesIntel", "HRIntel", "OperationsIntel", "PlacementIntel", "Chat", "Default application", "Status", "Actions"])
    css = f'''.row,.thead{{display:grid;grid-template-columns:{cols};column-gap:12px;align-items:center;padding:0 20px;border-top:1px solid var(--line);min-height:54px}}
.thead{{background:#f7f9fc;border-top:0;min-height:42px;font-size:12px;font-weight:700;letter-spacing:.3px;text-transform:uppercase;color:var(--mut)}}
.s{{font-size:12px}}.tg{{width:42px;height:24px;border-radius:12px;border:0;background:#c3cddb;position:relative;cursor:pointer;padding:0}}
.tg span{{position:absolute;top:2px;left:2px;width:20px;height:20px;border-radius:50%;background:#fff;transition:left .12s}}.tg.on{{background:var(--blue)}}.tg.on span{{left:20px}}.tg:disabled{{opacity:.45;cursor:not-allowed}}
.tg:focus-visible{{outline:3px solid #9cc0ff;outline-offset:2px}}
select{{border:1px solid #c5d0e0;border-radius:8px;padding:5px 8px;font-size:13px;background:#fff;color:var(--navy);max-width:100%}}
.pill{{display:inline-block;border-radius:999px;padding:3px 10px;font-size:12px;font-weight:600}}.pill.ok{{background:#e0f3f7;color:#00586d}}.pill.bad{{background:#fde8e1;color:#a3260a}}
.tag{{margin-left:6px;border-radius:6px;background:#fff1ea;color:#a33a0c;padding:2px 7px;font-size:11px;font-weight:600}}
.h{{display:flex;gap:16px;padding:9px 20px;border-top:1px solid var(--line);font-size:13px}}.h span:first-child{{width:170px}}.h b{{width:90px}}
.chipf{{border-radius:999px;border:1px solid #c5d0e0;background:#fff;padding:7px 14px;font-size:13px;font-weight:600;cursor:pointer}}.chipf.sel{{background:var(--navy);color:#fff;border-color:var(--navy)}}
#toast{{position:fixed;bottom:24px;left:50%;transform:translateX(-50%);color:#fff;border-radius:8px;padding:10px 18px;font-size:14px;display:none;z-index:10}}
dialog{{border:1px solid var(--line);border-radius:12px;padding:24px;max-width:520px;width:92%}}'''
    return shell("IntelliBI | Application access", f'''<style>{css}</style>
<div class="top"><a href="/" title="Home" aria-label="IntelliBI: Home" style="display:flex"><img src="{LOGO}" alt="IntelliBI"></a><div class="sep"></div><b style="font-size:17px">Identity</b><span class="mut" style="font-size:14px">Access management</span><div class="grow"></div>
<a class="btn" style="border:0;color:var(--blue)" href="/admin/cards">Daily cards</a><a class="btn" style="border:0;color:var(--blue)" href="/">Your applications</a><div class="chip"><div class="av">{escape("".join(w[0] for w in name.split()[:2]).upper())}</div><div style="font-size:13px;font-weight:600">{escape(name)}</div></div><a class="btn" href="/logout">Logout</a></div>
<div style="padding:28px 40px;max-width:1500px"><h1 style="margin:0;font-size:26px;letter-spacing:-.5px">Application access</h1>
<p class="mut" style="margin:6px 0 0;font-size:15px">A change applies to the person's next request; an open session follows within about a minute. People are added or relieved in HRIntel.</p>
<div style="display:flex;gap:12px;align-items:center;margin-top:20px;flex-wrap:wrap"><input id="q" placeholder="Search employee or ID" aria-label="Search employee or ID" style="width:300px;height:38px;border:1px solid #b7c4d8;border-radius:8px;padding:0 12px;font-size:14px">
<button class="chipf sel" data-f="all" id="cAll">All</button><button class="chipf" data-f="none" id="cNone">No application</button><div class="grow"></div><button class="btn" id="sync">Read Employee Master</button></div>
<div style="margin-top:16px;background:#fff;border:1px solid var(--line);border-radius:10px;overflow:auto"><div style="min-width:1330px"><div class="thead">{th}</div><div id="rows"></div></div></div>
<div style="margin-top:22px;background:#fff;border:1px solid var(--line);border-radius:10px;overflow:hidden"><div style="padding:11px 20px;font-size:14px;font-weight:700">Recent changes</div><div id="hist"></div></div></div>
<dialog id="dlg"><h2 style="margin:0 0 8px;font-size:18px">Setup link</h2><p class="mut" style="font-size:14px;line-height:1.5">Give this link to the person. It works once, for 48 hours, and is shown only now. Nothing has been e-mailed.</p>
<input id="lnk" readonly style="width:100%;height:42px;border:1px solid #b7c4d8;border-radius:8px;padding:0 10px;font-size:13px"><div style="margin-top:14px;display:flex;gap:10px;justify-content:flex-end"><button class="btn" id="cp">Select link</button><form method="dialog"><button class="btn pri">Close</button></form></div></dialog>
<div id="toast" role="status"></div><script>{js}</script>''')


CARDS_ADMIN_JS = r"""
function api(p,b){return fetch(p,{method:b?'POST':'GET',headers:{'Content-Type':'application/json','X-IBI':'1'},credentials:'same-origin',body:b?JSON.stringify(b):undefined}).then(function(r){return r.json().then(function(j){if(!r.ok)throw new Error(j.error||'Failed');return j;});});}
function esc(s){return String(s==null?'':s).replace(/[&<>"]/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c];});}
function toast(t,bad){var e=document.getElementById('toast');e.textContent=t;e.style.background=bad?'#a3260a':'#07234a';e.style.display='block';clearTimeout(window._t);window._t=setTimeout(function(){e.style.display='none';},3500);}
var PREFS=[];
function drawSet(s){document.getElementById('s_fx').checked=!!s.fx;document.getElementById('s_sound').checked=!!s.sound;document.getElementById('s_sound').disabled=!s.fx;document.getElementById('s_level').value=s.level;document.getElementById('s_level').disabled=!s.fx||!s.sound;document.getElementById('s_alert').checked=!!s.alert;}
function setIt(k,v){api('/api/admin/cards/setting',{key:k,value:v}).then(function(){toast('Saved');return load();}).catch(function(x){toast(x.message,1);load();});}
document.addEventListener('change',function(e){var t=e.target;if(t.id==='s_fx')setIt('fx',t.checked?'on':'off');else if(t.id==='s_sound')setIt('sound',t.checked?'on':'off');else if(t.id==='s_level')setIt('level',t.value);else if(t.id==='s_alert')setIt('alert',t.checked?'on':'off');});
function draw(){
  document.getElementById('who').innerHTML=PREFS.map(function(p){return '<option value="'+esc(p.emp_id)+'">'+esc(p.name)+'</option>';}).join('');
  document.getElementById('prefs').innerHTML=PREFS.map(function(p){return '<div class="pr"><b>'+esc(p.name)+'</b>'+
   '<input data-n="'+esc(p.emp_id)+'" value="'+esc(p.nick)+'" maxlength="30" placeholder="Preferred first name" aria-label="Preferred first name for '+esc(p.name)+'">'+
   '<label><input type="checkbox" data-b="'+esc(p.emp_id)+'"'+(p.hide_bday?' checked':'')+'> Hide birthday</label>'+
   '<label><input type="checkbox" data-a="'+esc(p.emp_id)+'"'+(p.hide_anniv?' checked':'')+'> Hide anniversary</label>'+
   '<label><input type="checkbox" data-q="'+esc(p.emp_id)+'"'+(p.quiet?' checked':'')+'> Festival cards off</label>'+
   '<button class="btn" data-s="'+esc(p.emp_id)+'">Save</button></div>';}).join('');
}
function load(){return api('/api/admin/cards/info').then(function(j){PREFS=j.prefs;draw();drawSet(j.settings);
  var w=j.health.warnings;document.getElementById('health').innerHTML=(w.length?w.map(function(x){return '<div class="warn">'+esc(x)+'</div>';}).join(''):'<div class="okk">The festival calendar is up to date.</div>')+
   (j.health.tentative&&j.health.tentative.length?'<div class="warn">Tentative dates to confirm (moon-sighted festivals): '+j.health.tentative.map(esc).join('; ')+'.</div>':'')+'<div class="mut s">Occasion kits loaded: '+(j.health.kits||0)+'. </div><div class="mut s">Festival calendar entries by year: '+(Object.keys(j.health.calendar_years).map(function(y){return y+': '+j.health.calendar_years[y];}).join(', ')||'none')+'. HR holidays: '+(Object.keys(j.health.holidays).map(function(y){return y+': '+j.health.holidays[y];}).join(', ')||'none')+'.</div>';
  document.getElementById('gaps').innerHTML=j.gaps.length?j.gaps.map(function(g){return '<div class="pr"><b>'+esc(g.name)+'</b><span class="mut">'+esc(g.emp_id)+'</span><span>Missing: '+esc(g.missing.join(', '))+'</span></div>';}).join(''):'<div class="okk">Nothing is missing.</div>';});}
document.getElementById('go').addEventListener('click',function(){
  var q='emp_id='+encodeURIComponent(document.getElementById('who').value)+'&day='+encodeURIComponent(document.getElementById('day').value)+'&kind='+document.getElementById('kind').value+'&seen='+document.getElementById('seen').value;
  api('/api/admin/cards/preview?'+q).then(function(j){
    document.getElementById('why').innerHTML=j.why.map(function(x){return '<li>'+esc(x)+'</li>';}).join('');
    var kind=document.getElementById('kind').value==='end'?'reminder':'welcome';
    window.__ibiCards.show(j.card,kind);
    var off=document.querySelector('#ibi-card-reminder .off');if(off){var c=off.cloneNode(true);c.addEventListener('click',function(e){e.preventDefault();});off.parentNode.replaceChild(c,off);}
  }).catch(function(x){toast(x.message,1);});});
document.addEventListener('click',function(e){var b=e.target.closest('[data-s]');if(!b)return;var id=b.dataset.s,g=function(a){return document.querySelector('['+a+'="'+id+'"]');};
  api('/api/admin/cards/pref',{emp_id:id,nick:g('data-n').value,hide_bday:g('data-b').checked,hide_anniv:g('data-a').checked,quiet:g('data-q').checked}).then(function(){toast('Saved');}).catch(function(x){toast(x.message,1);});});
document.getElementById('day').value=new Date().toISOString().slice(0,10);
load();
"""

CARDS_ADMIN_CSS = """.sec{margin-top:22px;background:#fff;border:1px solid var(--line);border-radius:10px;padding:18px 22px}.sec h2{margin:0 0 6px;font-size:17px}
.f{display:flex;gap:14px;flex-wrap:wrap;align-items:flex-end;margin-top:12px}.f label{display:block;font-size:12px;font-weight:600;margin-bottom:4px;color:var(--mut)}
select,input[type=date],.pr input:not([type=checkbox]){border:1px solid #c5d0e0;border-radius:8px;padding:7px 9px;font-size:13px;background:#fff;color:var(--navy)}
.pr{display:flex;gap:14px;align-items:center;padding:7px 0;border-top:1px solid var(--line);font-size:13px}.pr b{width:190px}.pr label{display:flex;gap:6px;align-items:center}
.s{font-size:12px;margin-top:8px}.f label.ck{display:flex;gap:8px;align-items:center;font-size:13px;color:var(--navy)!important;font-weight:600}.warn{background:#fff1ea;color:#a33a0c;border-radius:8px;padding:8px 12px;margin:6px 0;font-size:13px}.okk{color:#0b6b3a;font-size:13px;margin:6px 0}
#toast{position:fixed;bottom:24px;left:50%;transform:translateX(-50%);color:#fff;border-radius:8px;padding:10px 18px;font-size:14px;display:none;z-index:10}"""


def cards_admin_page(name: str) -> str:
    ini = escape("".join(w[0] for w in name.split()[:2]).upper())
    body = f"""<style>{CARDS_ADMIN_CSS}</style>
<div class="top"><a href="/" title="Home" aria-label="IntelliBI: Home" style="display:flex"><img src="{LOGO}" alt="IntelliBI"></a><div class="sep"></div><b style="font-size:17px">Identity</b><span class="mut" style="font-size:14px">Daily cards</span><div class="grow"></div>
<a class="btn" style="border:0;color:var(--blue)" href="/admin">Application access</a><div class="chip"><div class="av">{ini}</div><div style="font-size:13px;font-weight:600">{escape(name)}</div></div><a class="btn" href="/logout">Logout</a></div>
<div style="padding:28px 40px;max-width:1100px"><h1 style="margin:0;font-size:26px;letter-spacing:-.5px">Daily cards</h1>
<p class="mut" style="margin:6px 0 0;font-size:15px">Check what a person would see on any date, keep the festival calendar healthy, and honour preferences. Nothing here changes what people have already seen.</p>
<div class="sec"><h2>Preview as a person</h2><div class="mut s" style="margin-top:0">Shows the real card for that person and date, including festival, birthday and remembrance rules. Nothing is stored or marked as seen.</div>
<div class="f"><div><label for="who">Person</label><select id="who" style="min-width:220px"></select></div><div><label for="day">Date</label><input type="date" id="day"></div>
<div><label for="kind">Card</label><select id="kind"><option value="start">Welcome (start of day)</option><option value="end">Reminder (before logoff)</option></select></div>
<div><label for="seen">A missed wish</label><select id="seen"><option value="0">Not yet shown</option><option value="1">Already shown</option></select></div><button class="btn pri" id="go">Show card</button></div>
<ul id="why" style="margin:14px 0 0;padding-left:20px;font-size:13px"></ul></div>
<div class="sec"><h2>Logoff alert</h2><div class="mut s" style="margin-top:0">Five minutes before logoff, and once more at one minute, a person who is working in another browser tab gets a system notification and the IntelliBI tab title flashes. Nothing logs anyone off; the reminder card waits for them. Each person's browser asks for permission once, after they press a button on their first card.</div><div class="f"><label class="ck"><input type="checkbox" id="s_alert"> Alert people who are in another tab</label></div></div>
<div class="sec"><h2>Celebration</h2><div class="mut s" style="margin-top:0">On birthday, anniversary and festival welcome cards: confetti, balloons or fireworks for about four seconds, and, if you switch it on, a short celebration sound. Never on the reminder, never on solemn days, never in a background tab. Each person can mute the sound on the card.</div><div class="f" id="cset"><label class="ck"><input type="checkbox" id="s_fx"> Show the celebration</label><label class="ck"><input type="checkbox" id="s_sound"> Play the celebration sound</label><div><label for="s_level">Sound level</label><select id="s_level"><option value="soft">Soft</option><option value="normal">Normal</option><option value="lively">Lively</option></select></div></div><div class="mut s">Browsers may refuse to play sound by themselves on the first card after sign-in; the card then shows &ldquo;Tap anywhere to hear the celebration&rdquo;. Use Preview above to try it.</div></div>
<div class="sec"><h2>Festival calendar</h2><div id="health"></div></div>
<div class="sec"><h2>Missing in the Employee Master</h2><div class="mut s" style="margin-top:0">Fix these in HRIntel and the cards improve the next day.</div><div id="gaps"></div></div>
<div class="sec"><h2>Preferences</h2><div class="mut s" style="margin-top:0">A preferred first name is used in the greeting. Hiding a birthday or anniversary removes it from that person's card and from everyone's strip. Only day and month of a birthday are ever used.</div><div id="prefs"></div></div></div>
<div id="toast" role="status"></div><script src="/static/ibi-cards.js"></script><script>{CARDS_ADMIN_JS}</script>"""
    return shell("IntelliBI | Daily cards", body)
