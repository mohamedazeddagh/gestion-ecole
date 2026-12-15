const $=id=>document.getElementById(id), money=n=>Number(n||0).toLocaleString('fr-FR')+' DH', esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let classes=[],students=[];
const classLabel=x=>esc((x.class_names&&x.class_names.length?x.class_names:[x.class_name]).filter(Boolean).join(' + '));
const capName=(a,b)=>[a,b].filter(Boolean).join(' ').trim().toLowerCase().replace(/(^|[\s'\u2019-])(\S)/g,(m,p,c)=>p+c.toUpperCase());
const initials=(a,b)=>{const n=capName(a,b).split(/\s+/).filter(Boolean);return ((n[0]||'?')[0]+(n.length>1?n[n.length-1][0]:'')).toUpperCase()};
const avatarHtml=(a,b)=>{const n=capName(a,b);let h=0;for(const c of n)h=(h*31+c.charCodeAt(0))%4;return `<span class="avatar avatar--${h}" aria-hidden="true">${esc(initials(a,b))}</span>`};
const personHtml=(a,b,sub)=>`<span class="person">${avatarHtml(a,b)}<span class="person-meta"><span class="person-name">${esc(capName(a,b))}</span>${sub?`<br><small class="muted">${sub}</small>`:''}</span></span>`;
const eyeSvg='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2.062 12.348a1 1 0 0 1 0-.696 10.75 10.75 0 0 1 19.876 0 1 1 0 0 1 0 .696 10.75 10.75 0 0 1-19.876 0"/><circle cx="12" cy="12" r="3"/></svg>';
const receiptBtn=id=>`<a class="gold receipt-btn" target="_blank" href="/api/payments/${id}/receipt">${eyeSvg}Reçu</a>`;
const methodLabels={especes:'Espèces',virement:'Virement',carte:'Carte',cheque:'Chèque'};
const methodPill=m=>{const k=String(m||'').toLowerCase();return `<span class="method-pill method-pill--${esc(k||'autre')}">${esc(methodLabels[k]||capName(k)||'-')}</span>`};
const kpiIcons={
 users:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/></svg>',
 book:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2 3h6a4 4 0 0 1 4 4v14a3 3 0 0 0-3-3H2z"/><path d="M22 3h-6a4 4 0 0 0-4 4v14a3 3 0 0 1 3-3h7z"/></svg>',
 wallet:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 12V7H5a2 2 0 0 1 0-4h14v4"/><path d="M3 5v14a2 2 0 0 0 2 2h16v-5"/><path d="M18 12a2 2 0 0 0 0 4h4v-4Z"/></svg>',
 receipt:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 2v20l2-1 2 1 2-1 2 1 2-1 2 1 2-1 2 1V2l-2 1-2-1-2 1-2-1-2 1-2-1-2 1Z"/><path d="M14 8H8"/><path d="M16 12H8"/><path d="M13 16H8"/></svg>',
 alert:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="10"/><path d="M12 8v4M12 16h.01"/></svg>'};
const monthNow=new Date().toISOString().slice(0,7), today=new Date().toISOString().slice(0,10);
$('dashMonth').value=monthNow;$('payMonth').value=monthNow;
if(localStorage.theme==='dark')document.body.classList.add('dark');
/* Branding (Réglages): nom du site + nom de l'école + logo, persistés côté serveur */
let branding={app_name:'Gestion École',school_name:'',school_info:'',has_logo:false,logo_url:null};
let pendingLogoRemove=false;
function applyBranding(){
 const appName=(branding.app_name||'Gestion École').trim()||'Gestion École';
 document.title=appName;
 $('appTitle').textContent=appName;$('appTitle').title=appName;
 const sub=[branding.school_name,branding.school_info].filter(Boolean).join(' · ');
 $('schoolSub').textContent=sub||'École privée · Soutien · Taroudant';$('schoolSub').title=$('schoolSub').textContent;
 const logo=$('appLogo');
 if(branding.has_logo&&branding.logo_url){
  logo.innerHTML=`<img src="${esc(branding.logo_url)}" alt="Logo">`;
  const fav=$('favicon');if(fav)fav.href=branding.logo_url;
 }else{
  logo.textContent=(appName.replace(/^Gestion\s+/i,'')[0]||'É').toUpperCase();
 }
 localStorage.setItem('ecole_school_name',branding.school_name||'');
 localStorage.setItem('ecole_school_info',branding.school_info||'');
}
function applySchoolName(){applyBranding()}
async function loadBranding(){
 try{
  branding=await api('/api/settings');
  /* Migration douce: ancien nom/info en localStorage -> serveur si vide */
  const oldName=localStorage.getItem('ecole_school_name')||'',oldInfo=localStorage.getItem('ecole_school_info')||'';
  if(!branding.school_name&&!branding.school_info&&(oldName||oldInfo)){
   branding=await api('/api/settings',{method:'PUT',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({app_name:branding.app_name,school_name:oldName,school_info:oldInfo})});
  }
 }catch(e){console.error(e);
  branding.school_name=localStorage.getItem('ecole_school_name')||'';
  branding.school_info=localStorage.getItem('ecole_school_info')||''}
 applyBranding();
}
function previewLogoFile(input){
 const f=input.files&&input.files[0];if(!f)return;
 if(f.size>2*1024*1024){alert('Logo trop grand (max 2 Mo)');input.value='';return}
 if(!/^image\/(png|jpeg|webp|gif)$/.test(f.type)){alert('Logo: image PNG, JPG, WebP ou GIF uniquement');input.value='';return}
 pendingLogoRemove=false;
 const fn=$('logoFileName');if(fn)fn.textContent=f.name;
 const img=$('logoPreviewImg'),ph=$('logoPreviewPlaceholder');
 if(img){img.src=URL.createObjectURL(f);img.hidden=false}
 if(ph)ph.hidden=true;
}
function removeLogoPreview(){
 pendingLogoRemove=true;
 const input=document.querySelector('input[name="logo_file"]');if(input)input.value='';
 const fn=$('logoFileName');if(fn)fn.textContent='Aucun fichier choisi';
 const img=$('logoPreviewImg'),ph=$('logoPreviewPlaceholder');
 if(img){img.hidden=true;img.removeAttribute('src')}
 if(ph)ph.hidden=false;
}
const readFileDataUrl=f=>new Promise((res,rej)=>{const r=new FileReader();r.onload=()=>res(r.result);r.onerror=rej;r.readAsDataURL(f)});
const waAuto=()=>localStorage.getItem('ecole_wa_auto')!=='0';
/* Intervalle de relance impayés, configurable en Réglages (défaut 2 jours = 48h) */
const reminderHours=()=>{const h=parseFloat(localStorage.getItem('ecole_reminder_hours'));return h>0?h:48};
const reminderMs=()=>reminderHours()*3600*1000;
const fmtInterval=()=>{const h=reminderHours();return h%24===0?`${h/24} jour${h>24?'s':''}`:`${h}h`};
function openSchoolSettings(){const h=reminderHours(),inDays=h%24===0;
 pendingLogoRemove=false;
 const preview=branding.has_logo&&branding.logo_url
  ?`<img id="logoPreviewImg" src="${esc(branding.logo_url)}" alt="Logo actuel"><span id="logoPreviewPlaceholder" class="logo-placeholder" hidden>É</span>`
  :`<img id="logoPreviewImg" alt="Aperçu du logo" hidden><span id="logoPreviewPlaceholder" class="logo-placeholder">É</span>`;
 const section=(icon,title,sub,body)=>`<section class="settings-section"><div class="settings-head"><span class="settings-icon" aria-hidden="true">${icon}</span><div><h4>${title}</h4><p>${sub}</p></div></div>${body}</section>`;
 openModal('Réglages de l\'école',
  section('','Identité','Nom affiché dans l\'application et sur les reçus.',
   `<div class="settings-grid">`
   +`<div class="span-2">${field("Nom du site / application",'app_name',branding.app_name||'Gestion École','text','placeholder="Ex. Gestion École"')}</div>`
   +field("Nom de l'école",'school_name',branding.school_name||'','text','placeholder="Ex. École Al Amal"')
   +field('Adresse / téléphone','school_info',branding.school_info||'','text','placeholder="Ex. Taroudant / 06 00 00 00 00"')
   +`</div>`)
  +section('','Logo',"Logo de l'école, affiché en haut du site et sur les reçus.",
   `<div class="logo-preview"><div class="logo-preview-box">${preview}</div><div class="logo-actions">`
   +`<label class="file-btn">Choisir une image<input type="file" name="logo_file" accept="image/png,image/jpeg,image/webp,image/gif" onchange="previewLogoFile(this)"></label>`
   +`<span id="logoFileName" class="logo-file-name">Aucun fichier choisi</span>`
   +`<small>PNG, JPG, WebP ou GIF · max 2 Mo</small>`
   +`<button type="button" class="ghost logo-remove" onclick="removeLogoPreview()">Supprimer le logo</button>`
   +`</div></div>`)
  +section('','WhatsApp','Envoi direct (Baileys) du reçu au parent et relances des impayés.',
   `<div id="waConnBox" class="wa-conn"><p class="muted">Vérification de la connexion WhatsApp…</p></div>`
   +`<label class="settings-toggle"><input type="checkbox" name="wa_auto" ${waAuto()?'checked':''}><span>Envoyer WhatsApp automatiquement après paiement</span></label>`
   +`<div class="settings-field"><span class="settings-label">Relance impayés WhatsApp — renvoyer après</span><div class="settings-inline"><input name="reminder_value" type="number" min="1" step="1" required value="${inDays?h/24:h}" aria-label="Durée avant relance"><select name="reminder_unit" aria-label="Unité de la durée"><option value="hours" ${inDays?'':'selected'}>heures</option><option value="days" ${inDays?'selected':''}>jours</option></select></div></div>`)
  +section('','Sauvegarde','Sauvegarde automatique quotidienne (30 dernières) + archive Excel mensuelle (élèves, classes, paiements, activité, impayés).',
   `<div class="settings-field"><span class="settings-label">Dossier de sauvegarde</span><input name="backup_dir" type="text" value="${esc(branding.backup_dir||'')}" placeholder="Ex. D:\\Sauvegardes\\Ecole (vide = dossier backups)" aria-label="Dossier de sauvegarde"><small class="muted">Chemin du dossier où sont enregistrées les sauvegardes zip et l'archive Excel mensuelle. Le dossier est créé s'il n'existe pas ; vide = dossier <b>backups</b> par défaut.</small></div>`
   +`<div id="backupBox" class="wa-conn"><p class="muted">Vérification des sauvegardes…</p></div>`
   +`<button type="button" class="ghost" onclick="manualBackup(this)">Sauvegarder maintenant</button>`
   +`<button type="button" class="ghost" onclick="manualMonthlyArchive(this)">Générer l'archive Excel du mois</button>`
   +`<div id="backupListBox" class="wa-conn"><p class="muted">Chargement des sauvegardes…</p></div>`
   +`<p class="muted"><small>Choisissez un dossier sur une clé USB ou un disque externe pour être protégé en cas de panne du PC, sinon copiez le dossier de sauvegarde régulièrement. Restauration : fermer l'application, extraire le zip, remettre <b>ecole.db</b> et <b>whatsapp-service/auth/</b> à leur place, relancer.</small></p>`)
  +section('','Import / Export','Exportez vos données ou importez des élèves depuis Excel/CSV. Un aperçu et une sauvegarde automatique précèdent tout import.',`<div class="settings-actions">
      <a class="ghost" href="/api/export/students?format=xlsx">Élèves Excel</a>
      <a class="ghost" href="/api/export/students?format=csv">Élèves CSV</a>
      <a class="ghost" href="/api/export/payments?format=xlsx">Paiements Excel</a>
      <a class="ghost" href="/api/export/classes?format=csv">Classes CSV</a>
      <a class="ghost" href="/api/export/teachers?format=csv">Enseignants CSV</a>
      <a class="ghost" href="/api/import/students/template?format=xlsx">Modèle d'import Excel</a></div>
      <label>Fichier élèves (.csv ou .xlsx)<input type="file" id="importFile" accept=".csv,.xlsx"></label>
      <label>Doublons<select id="importMode"><option value="skip">Ignorer les doublons</option><option value="update">Mettre à jour les doublons</option></select></label>
      <div class="settings-actions"><button type="button" class="ghost" onclick="previewImport()">Aperçu</button>
      <button type="button" class="primary" onclick="runImport()">Importer</button></div>
      <p class="muted" id="importResult"></p>`)
  +section('','Modules optionnels','Présence désactivée par défaut. Activez-la seulement si l\'école en a besoin.',`<label class="settings-toggle"><input type="checkbox" name="attendance_enabled" id="attendanceToggle"><span>Activer le module Présence</span></label>`)
  +section('','Utilisateurs et permissions','Comptes du personnel. Les permissions sont contrôlées par le serveur.',`<div id="usersBox" class="wa-conn"><p class="muted">Chargement des utilisateurs…</p></div>`),
 async d=>{
  branding=await api('/api/settings',{method:'PUT',headers:{'Content-Type':'application/json'},
   body:JSON.stringify({app_name:(d.app_name||'').trim(),school_name:(d.school_name||'').trim(),school_info:(d.school_info||'').trim(),backup_dir:(d.backup_dir||'').trim()})});
  const f=d.logo_file;
  if(f&&f.size){
   if(f.size>2*1024*1024)throw new Error('Logo trop grand (max 2 Mo)');
   branding=await api('/api/settings/logo',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({data_url:await readFileDataUrl(f)})});
  }else if(pendingLogoRemove&&branding.has_logo){
   branding=await api('/api/settings/logo',{method:'DELETE'});
  }
  pendingLogoRemove=false;
  await api('/api/modules/attendance',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({enabled:!!d.attendance_enabled})}).catch(()=>{});localStorage.setItem('ecole_wa_auto',d.wa_auto?'1':'0');
  const v=Math.max(1,parseFloat(d.reminder_value)||2);
  localStorage.setItem('ecole_reminder_hours',String(d.reminder_unit==='days'?v*24:v));
  applyBranding()},{settings:true});refreshWaSettings();refreshBackupStatus();refreshBackupList();refreshUsers();api('/api/modules').then(m=>{const t=$('attendanceToggle');if(t)t.checked=!!m.attendance_enabled}).catch(()=>{})}
async function refreshBackupStatus(){
 const box=$('backupBox');if(!box)return;
 try{
  const d=await api('/api/system/backup');
  const integ=d.integrity&&d.integrity.ok===true?'Intégrité base : OK ✓':d.integrity&&d.integrity.ok===false?'Intégrité base : PROBLÈME ('+esc(d.integrity.detail||'')+')':'Intégrité base : non vérifiée';
  box.innerHTML=d.last_backup
   ?`<p class="wa-conn-ok">● Dernière sauvegarde : ${esc(fmtDateTime(d.last_backup_at))}</p><p class="muted">${esc(d.last_backup)} · ${d.count}/${d.keep} sauvegardes · ${integ}</p><p class="muted">Archive Excel mensuelle : ${d.last_monthly_archive?esc(d.last_monthly_archive)+' · '+esc(fmtDateTime(d.last_monthly_archive_at)):'aucune pour le moment'}</p><p class="muted"><small>${esc(d.backup_dir)}</small></p>`
   :`<p class="wa-conn-warn">Aucune sauvegarde pour le moment.</p><p class="muted">${integ}</p><p class="muted">Archive Excel mensuelle : ${d.last_monthly_archive?esc(d.last_monthly_archive):'aucune pour le moment'}</p><p class="muted"><small>${esc(d.backup_dir||'')}</small></p>`;
 }catch(e){box.innerHTML='<p class="muted">Statut sauvegarde indisponible.</p>'}}
async function manualBackup(btn){
 btn.disabled=true;btn.textContent='Sauvegarde en cours…';
 try{await api('/api/system/backup',{method:'POST'});toast('Sauvegarde créée ✓')}
 catch(e){alert('Sauvegarde échouée : '+e.message)}
 btn.disabled=false;btn.textContent='Sauvegarder maintenant';refreshBackupStatus()}
async function manualMonthlyArchive(btn){
 btn.disabled=true;btn.textContent='Génération Excel…';
 try{const d=await api('/api/system/monthly-archive',{method:'POST'});toast('Archive Excel créée : '+d.file+' ✓')}
 catch(e){alert('Archive Excel échouée : '+e.message)}
 btn.disabled=false;btn.textContent="Générer l'archive Excel du mois";refreshBackupStatus()}
async function refreshBackupList(){const box=$('backupListBox');if(!box)return;try{const d=await api('/api/system/backups');box.innerHTML=d.backups.length?d.backups.slice(0,10).map(b=>`<div class="backup-row"><span><b>${esc(b.name)}</b><br><small class="muted">${esc(fmtDateTime(b.created_at))} · ${Math.round(b.size/1024)} Ko</small></span><span><button type="button" class="ghost" onclick="verifyBackup('${esc(b.name)}')">Vérifier</button> <button type="button" class="ghost" onclick="restoreBackup('${esc(b.name)}')">Restaurer</button></span></div>`).join(''):'<p class="muted">Aucune sauvegarde.</p>'}catch(e){box.innerHTML='<p class="muted">Liste des sauvegardes indisponible (permission requise).</p>'}}
async function verifyBackup(name){try{const d=await api('/api/system/backups/'+encodeURIComponent(name)+'/verify',{method:'POST'});alert(d.ok?'Sauvegarde valide ✓\n'+name:'Sauvegarde INVALIDE :\n'+(d.errors||[]).join('\n'))}catch(e){alert(e.message)}}
async function restoreBackup(name){if(!confirm('Restaurer '+name+' ?\n\nUne sauvegarde de sécurité de l\'état actuel sera créée d\'abord. La session WhatsApp ne sera pas écrasée.'))return;try{const d=await api('/api/system/backups/restore',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name,restore_whatsapp:false})});alert('Restauration réussie ✓\nRedémarrez l\'application.');loadAll()}catch(e){alert('Restauration échouée : '+e.message)}}
async function refreshUsers(){const box=$('usersBox');if(!box)return;try{const users=await api('/api/auth/users');box.innerHTML=users.map(u=>`<div class="user-row"><span><b>${esc(u.display_name)}</b> <small class="muted">@${esc(u.username)}</small><br><small class="muted">${esc(u.role_label)} · ${u.active?'actif':'désactivé'}</small></span><button type="button" class="ghost" onclick="resetUserPassword(${u.id})">Réinitialiser mot de passe</button></div>`).join('')+`<button type="button" class="primary" onclick="createUserPrompt()">+ Utilisateur</button>`}catch(e){box.innerHTML='<p class="muted">Gestion des utilisateurs réservée aux administrateurs.</p>'}}
async function createUserPrompt(){const username=prompt("Nom d'utilisateur :");if(!username)return;const role=prompt('Rôle (super_admin, director, admin, secretary, accountant, teacher, readonly) :','secretary');if(!role)return;const password=prompt('Mot de passe temporaire (10 caractères minimum) :');if(!password)return;try{await api('/api/auth/users',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({username,password,role,display_name:username})});toast('Utilisateur créé ✓');refreshUsers()}catch(e){alert(e.message)}}
async function resetUserPassword(id){if(!confirm('Réinitialiser le mot de passe de cet utilisateur ?'))return;try{const d=await api('/api/auth/users/'+id+'/reset-password',{method:'POST'});alert('Mot de passe temporaire pour @'+d.username+' :\n\n'+d.temporary_password+'\n\nÀ communiquer en personne. Il devra être changé à la prochaine connexion.')}catch(e){alert(e.message)}}
const syncThemeLabel=()=>{const l=$('themeLabel');if(l)l.textContent=document.body.classList.contains('dark')?'Clair':'Sombre'};syncThemeLabel();
$('theme').onclick=()=>{document.body.classList.toggle('dark');localStorage.theme=document.body.classList.contains('dark')?'dark':'light';syncThemeLabel()};
let csrfToken='',currentUser=null,authMode='login';
async function api(u,o={}){o.headers={...(o.headers||{})};if(csrfToken&&o.method&&o.method!=='GET')o.headers['X-CSRF-Token']=csrfToken;const r=await fetch(u,o);if(r.status===401&&!u.startsWith('/api/auth/')){showAuth('login')}if(!r.ok){const d=(await r.json().catch(()=>({}))).detail;throw new Error(typeof d==='string'?d:(Array.isArray(d)?d.map(x=>x.msg||JSON.stringify(x)).join(' · '):'Erreur '+r.status))}return r.json()}
function showAuth(mode){authMode=mode;$('authOverlay').hidden=false;$('authDisplayWrap').hidden=mode!=='setup';$('authTitle').textContent=mode==='setup'?'Créer le compte administrateur':'Connexion';$('authSub').textContent=mode==='setup'?'Première installation : créez le super administrateur de cette école (mot de passe de 10 caractères minimum).':'Gestion École — accès réservé au personnel autorisé.';$('authSubmit').textContent=mode==='setup'?'Créer et se connecter':'Se connecter';$('authError').hidden=true;setTimeout(()=>$('authUsername').focus(),50)}
async function bootstrapAuth(){try{const st=await api('/api/auth/status');if(!st.auth_enabled){currentUser={username:'system',display_name:'Mode test',role:'super_admin',permissions:[]};return true}if(st.setup_required){showAuth('setup');return false}if(!st.user){showAuth('login');return false}const me=await api('/api/auth/me');currentUser=me.user;csrfToken=me.csrf_token||'';applyCurrentUser();return true}catch(e){console.error(e);showAuth('login');return false}}
function applyCurrentUser(){const box=$('currentUser');if(currentUser&&currentUser.username!=='system'){box.hidden=false;box.innerHTML='<b>'+esc(currentUser.display_name||currentUser.username)+'</b>'+esc(currentUser.role_label||currentUser.role);$('logoutBtn').hidden=false}}
async function logout(){try{await api('/api/auth/logout',{method:'POST'})}catch(e){}csrfToken='';currentUser=null;location.reload()}
document.addEventListener('DOMContentLoaded',()=>{const f=$('authForm');if(!f)return;f.onsubmit=async e=>{e.preventDefault();const err=$('authError');err.hidden=true;try{const payload={username:$('authUsername').value.trim(),password:$('authPassword').value};if(authMode==='setup')payload.display_name=$('authDisplay').value.trim();const r=await fetch(authMode==='setup'?'/api/auth/setup':'/api/auth/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});const d=await r.json().catch(()=>({}));if(!r.ok)throw new Error(d.detail||'Connexion échouée');currentUser=d.user;csrfToken=d.csrf_token||'';$('authOverlay').hidden=true;applyCurrentUser();loadBranding();loadAll()}catch(ex){err.textContent=ex.message;err.hidden=false}}});
async function showArchivedStudents(){try{const list=await api('/api/students/archived');openModal('Élèves archivés',(list.length?list.map(s=>`<div class="backup-row"><span><b>${esc(capName(s.first_name,s.last_name))}</b><br><small class="muted">${classLabel(s)||''}</small></span><button type="button" class="primary" onclick="restoreStudent(${s.id})">Restaurer</button></div>`).join(''):'<p class="muted">Aucun élève archivé.</p>'),async()=>{},{noToast:true})}catch(e){alert(e.message)}}
async function restoreStudent(id){try{await api('/api/students/'+id+'/restore',{method:'POST'});toast('Élève restauré ✓');closeModal();loadAll()}catch(e){alert(e.message)}}
function toast(m,type='success'){const t=$('toast');t.textContent=m;t.className='toast-show toast-'+type;clearTimeout(t._h);t._h=setTimeout(()=>{t.className=''},3200)}
function toggleSidebar(){document.body.classList.toggle('sidebar-collapsed');localStorage.setItem('ecole_sidebar',document.body.classList.contains('sidebar-collapsed')?'1':'0')}
if(localStorage.getItem('ecole_sidebar')==='1')document.body.classList.add('sidebar-collapsed');
async function createBackupNow(){try{await api('/api/system/backup',{method:'POST'});toast('Sauvegarde terminée')}catch(e){toast('Sauvegarde échouée : '+e.message,'error')}}
function barChart(el,items){const max=Math.max(1,...items.map(i=>i.value));el.innerHTML=items.length?items.map(i=>`<div class="bar-row"><span class="bar-label">${esc(i.label)}</span><div class="bar-track"><div class="bar-fill" style="width:${Math.round(100*i.value/max)}%;background:${i.color}"></div></div><b class="bar-value">${esc(i.display)}</b></div>`).join(''):'<p class="muted">Aucune donnée pour ce mois.</p>'}
async function loadCharts(d){try{barChart($('chartPaidUnpaid'),[{label:'Encaissé',value:d.paid_amount||0,display:money(d.paid_amount||0),color:'var(--emerald-2)'},{label:'Impayé',value:d.unpaid_amount||0,display:money(d.unpaid_amount||0),color:'var(--gold)'}]);const f=await api('/api/reports/finance?month='+$('dashMonth').value);barChart($('chartMethods'),(f.by_method||[]).map((m,i)=>({label:methodLabels[m.method]||m.method,value:m.total,display:money(m.total),color:['var(--emerald-2)','var(--gold)','var(--info)','var(--muted-2)'][i%4]})))}catch(e){console.error(e)}}
const pageTitles={dashboard:"Tableau de bord",students:'Élèves',classes:'Classes / Groupes',payments:'Paiements',finance:'Finance',years:'Années scolaires',teachers:'Enseignants',timetable:'Emploi du temps',grades:'Notes et évaluations',attendance:'Présence',archives:'Archives des paiements'};
const tabsWithOwnSearch=['students','payments','archives'];
function showTab(tab){document.querySelectorAll('#tabs button').forEach(x=>x.classList.toggle('active',x.dataset.tab===tab));['dashboard','students','classes','payments','finance','years','teachers','timetable','grades','attendance','archives'].forEach(t=>{const el=$('tab-'+t);if(el)el.hidden=t!==tab});$('pageTitle').textContent=pageTitles[tab]||tab;const subs={dashboard:"Vue d'ensemble de votre établissement",students:'Gestion des élèves et inscriptions',classes:'Classes et groupes',payments:'Suivi des règlements et des encaissements',finance:'Recettes, dépenses et caisse',years:'Années scolaires et réinscriptions',teachers:'Équipe pédagogique',timetable:'Planning hebdomadaire',grades:'Évaluations, moyennes et bulletins',attendance:'Présence quotidienne',archives:'Historique financier et activité'};const ps=$('pageSub');if(ps)ps.textContent=subs[tab]||'';$('topMonthWrap').hidden=!(tab==='dashboard'||tab==='payments');const gs=$('globalSearchWrap');if(gs)gs.hidden=tabsWithOwnSearch.includes(tab);if(tabsWithOwnSearch.includes(tab))closeGlobalSearch()}
document.querySelectorAll('#tabs button').forEach(b=>b.onclick=()=>{showTab(b.dataset.tab);loadAll()});
/* Recherche globale: élèves (clic -> Élèves filtré), reçu REC-… -> Archives */
let globalSearchTimer=null;
function closeGlobalSearch(){$('globalSearchResults').hidden=true}
async function runGlobalSearch(){const q=$('globalSearch').value.trim(),box=$('globalSearchResults');
 if(q.length<2){closeGlobalSearch();return}
 if(/^rec[-\s]/i.test(q)||/^\d{4,}$/.test(q)){box.innerHTML=`<button type="button" data-global-archive="1">${eyeSvg}<span><b>Reçu ${esc(q)}</b><br><small>Voir dans les Archives</small></span></button>`;box.hidden=false;return}
 try{const found=await api('/api/students?q='+encodeURIComponent(q)+'&active=true');
  box.innerHTML=found.slice(0,8).map(s=>`<button type="button" data-global-student="${esc(capName(s.first_name,s.last_name))}">${avatarHtml(s.first_name,s.last_name)}<span><b>${esc(capName(s.first_name,s.last_name))}</b><br><small>${classLabel(s)||'Élève'}</small></span></button>`).join('')||'<button type="button" disabled><span>Aucun élève trouvé</span></button>';
  box.hidden=false}catch(e){console.error(e);closeGlobalSearch()}}
$('globalSearch').addEventListener('input',()=>{clearTimeout(globalSearchTimer);globalSearchTimer=setTimeout(runGlobalSearch,250)});
$('globalSearch').addEventListener('keydown',e=>{if(e.key==='Escape')closeGlobalSearch();
 else if(e.key==='Enter'){const q=$('globalSearch').value.trim();closeGlobalSearch();
  if(/^rec[-\s]/i.test(q)){$('archQ').value=q;showTab('archives')}else{$('studentQ').value=q;showTab('students')}loadAll()}});
$('globalSearchResults').addEventListener('click',e=>{const b=e.target.closest('button');if(!b)return;closeGlobalSearch();
 if(b.dataset.globalArchive){$('archQ').value=$('globalSearch').value.trim();showTab('archives')}
 else if(b.dataset.globalStudent){$('studentQ').value=b.dataset.globalStudent;showTab('students')}loadAll()});
document.addEventListener('pointerdown',e=>{if(!e.target.closest('.global-search'))closeGlobalSearch()});
/* Sélecteur de mois du haut synchronisé avec Paiements (avant loadAll) */
$('dashMonth').addEventListener('input',e=>{$('payMonth').value=e.target.value});
$('payMonth').addEventListener('input',e=>{$('dashMonth').value=e.target.value});
function waNumber(phone){let p=String(phone||'').replace(/\D/g,'');if(p.startsWith('00212'))p=p.slice(2);else if(p.startsWith('0'))p='212'+p.slice(1);else if(/^[67]\d{8}$/.test(p))p='212'+p;return p}
function waReminderMsg(s){return `Bonjour ${s.parent_name||''}, rappel: les frais de ${s.first_name} ${s.last_name} pour ${s.month} restent impayés (${money(s.remaining)}). Merci de régulariser. - École`}
function waLink(s){return `https://wa.me/${waNumber(s.parent_phone)}?text=${encodeURIComponent(waReminderMsg(s))}`}
/* WhatsApp direct (Baileys via backend); fallback lien wa.me si non connecté */
let waStatus=null,waSettingsTimer=null;
async function refreshWaStatus(){try{waStatus=await api('/api/whatsapp/status')}catch(e){waStatus={connected:false,status:'unavailable',available:false}}return waStatus}
async function waDirectSend(phone,message){
 const st=waStatus&&waStatus.connected?waStatus:await refreshWaStatus();
 if(!st||!st.connected)return false;
 const r=await api('/api/whatsapp/send',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({phone:waNumber(phone),message})});
 if(!r||r.sent!==true)throw new Error('Envoi WhatsApp non confirmé');
 toast('WhatsApp envoyé directement ✓');return true}
async function refreshWaSettings(){
 const box=$('waConnBox');if(!box)return;
 try{
  const d=await api('/api/whatsapp/qr');waStatus=d;
  if(!$('waConnBox'))return;
  if(d.connected){
   box.innerHTML=`<p class="wa-conn-ok">● WhatsApp connecté${d.me&&d.me.phone?' — '+esc(d.me.phone):''}</p><p class="muted">Les boutons WhatsApp envoient le message directement, sans ouvrir wa.me.</p><button type="button" class="ghost" onclick="disconnectWhatsApp()">Déconnecter WhatsApp</button>`;
  }else if(d.qr){
   box.innerHTML=`<p><b>Scannez ce QR code</b> avec WhatsApp du téléphone de l'école :<br><small class="muted">WhatsApp → Réglages → Appareils connectés → Connecter un appareil</small></p><img class="wa-qr" src="${d.qr}" alt="QR code WhatsApp"><p class="muted">En attente du scan… cette page se met à jour toute seule.</p>`;
  }else if(d.available===false||d.status==='unavailable'){
   box.innerHTML=`<p class="wa-conn-warn">Service WhatsApp direct non démarré.</p><p class="muted">Installez <b>Node.js LTS</b> (nodejs.org), relancez l'installation de l'application, puis rouvrez Réglages pour scanner le QR code. En attendant, les boutons WhatsApp ouvrent le lien wa.me.</p>`;
  }else{
   box.innerHTML=`<p class="muted">Connexion WhatsApp en cours… le QR code va apparaître.</p>`;
  }
 }catch(e){box.innerHTML='<p class="muted">Statut WhatsApp indisponible.</p>'}
 clearTimeout(waSettingsTimer);
 if($('waConnBox')&&!$('modal').hidden)waSettingsTimer=setTimeout(refreshWaSettings,3000);
}
async function disconnectWhatsApp(){
 try{await api('/api/whatsapp/logout',{method:'POST'});waStatus=null;toast('WhatsApp déconnecté');refreshWaSettings()}
 catch(e){alert(e.message)}}
async function sendWaReminder(key){const s=unpaidCache[key];if(!s)return;
 try{
  const direct=await waDirectSend(s.parent_phone,waReminderMsg(s));
  if(direct){await markReminder(key);return}
  const win=window.open(waLink(s),'_blank','noopener');
  if(!win){alert('Fenêtre WhatsApp bloquée : autorisez les popups, message non marqué comme envoyé');return}
  await markReminder(key);
 }catch(e){alert('Envoi WhatsApp échoué : '+e.message)}}
/* Relance impayés: chrono configurable (défaut 48h) — or avant envoi, vert qui se vide, rouge à échéance */
const unpaidCache={};
const reminderKey=s=>s.id+'|'+s.month;
function fmtRemaining(ms){const min=Math.max(0,Math.ceil(ms/60000)),d=Math.floor(min/1440),h=Math.floor(min%1440/60),m=min%60;return d?`${d}j ${h}h`:h?`${h}h ${String(m).padStart(2,'0')}min`:`${m}min`}
function waReminderBtn(s){
 if(!waNumber(s.parent_phone))return'';
 unpaidCache[reminderKey(s)]=s;
 const key=reminderKey(s),sent=s.reminder_sent_at?new Date(s.reminder_sent_at).getTime():NaN;
 if(isNaN(sent))return `<button type="button" class="gold" data-reminder-key="${key}" onclick="sendWaReminder('${key}')" title="Envoyer une relance WhatsApp au parent">WhatsApp</button>`;
 const interval=reminderMs(),left=sent+interval-Date.now();
 if(left>0){const pct=Math.max(0,Math.min(100,left/interval*100)).toFixed(1);
  return `<button type="button" class="wa-chrono" data-reminder-key="${key}" style="--p:${pct}" onclick="sendWaReminder('${key}')" title="Relance envoyée le ${esc(fmtDateTime(s.reminder_sent_at))} — prochaine relance dans ${fmtRemaining(left)} (toutes les ${fmtInterval()})">WhatsApp ✓ ${fmtRemaining(left)}</button>`}
 return `<button type="button" class="wa-due" data-reminder-key="${key}" onclick="sendWaReminder('${key}')" title="Dernière relance le ${esc(fmtDateTime(s.reminder_sent_at))} — délai de ${fmtInterval()} écoulé, renvoyer la relance au parent">WhatsApp ↻</button>`}
async function markReminder(key){const s=unpaidCache[key];if(!s)return;
 try{const r=await api('/api/payments/unpaid/reminder',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({student_id:s.id,month:s.month,interval_hours:reminderHours()})});
  s.reminder_sent_at=r.reminder_sent_at;s.reminder_count=r.reminder_count;
  document.querySelectorAll(`[data-reminder-key="${key}"]`).forEach(el=>el.outerHTML=waReminderBtn(s));
 }catch(e){console.error(e)}}
setInterval(()=>{document.querySelectorAll('[data-reminder-key]').forEach(el=>{const s=unpaidCache[el.dataset.reminderKey];if(s&&s.reminder_sent_at)el.outerHTML=waReminderBtn(s)})},60000);
function waReceiptMsg(p){const school=branding.school_name||localStorage.getItem('ecole_school_name')||'École';const reste=Number(p.remaining||0)>0?`Reste à payer pour ce mois : ${money(p.remaining)}.`:'Mois soldé ✓';return `Bonjour ${p.parent_name||''},\nReçu de paiement — ${school}\nÉlève : ${p.first_name} ${p.last_name}${p.class_name?' ('+p.class_name+')':''}\nMontant payé : ${money(p.amount)}\nMois : ${fmtMonth(p.month)}\nDate : ${p.paid_at}\nN° de reçu : ${p.receipt_no}\n${reste}\nMerci.`}
function waReceiptLink(p){return `https://wa.me/${waNumber(p.parent_phone)}?text=${encodeURIComponent(waReceiptMsg(p))}`}
const paymentCache={};
async function sendWaReceipt(id){const p=paymentCache[id];if(!p)return;
 try{
  const direct=await waDirectSend(p.parent_phone,waReceiptMsg(p));
  if(direct){await markWaSent(id);return}
  const win=window.open(waReceiptLink(p),'_blank','noopener');
  if(!win){alert('Fenêtre WhatsApp bloquée : autorisez les popups, message non marqué comme envoyé');return}
  await markWaSent(id);
 }catch(e){alert('Envoi WhatsApp échoué : '+e.message)}}
const fmtDateTime=s=>{const d=new Date(s);return isNaN(d)?String(s||''):d.toLocaleString('fr-FR',{day:'2-digit',month:'2-digit',year:'numeric',hour:'2-digit',minute:'2-digit'})};
async function markWaSent(id){try{const p=await api(`/api/payments/${id}/whatsapp-sent`,{method:'POST'});document.querySelectorAll(`[data-wa-id="${id}"]`).forEach(el=>{el.classList.remove('gold');el.classList.add('wa-sent');el.textContent='WhatsApp ✓';el.title='WhatsApp déjà envoyé le '+fmtDateTime(p.whatsapp_sent_at)});return p}catch(e){console.error(e)}}
const waBtn=p=>{paymentCache[p.id]=p;if(!waNumber(p.parent_phone))return'';const sent=!!p.whatsapp_sent_at;return ` <button type="button" class="${sent?'wa-sent':'gold'}" data-wa-id="${p.id}" onclick="sendWaReceipt(${p.id})" title="${sent?'WhatsApp déjà envoyé le '+esc(fmtDateTime(p.whatsapp_sent_at)):'Envoyer le reçu par WhatsApp au parent'}">${sent?'WhatsApp ✓':'WhatsApp'}</button>`};
async function loadDashboard(){const d=await api('/api/dashboard?month='+$('dashMonth').value);loadCharts(d);
 const due=Number(d.paid_amount||0)+Number(d.unpaid_amount||0),rate=due>0?Math.round(1000*Number(d.paid_amount||0)/due)/10:100;
 const kpis=[
  {label:'Élèves actifs',value:d.students,icon:kpiIcons.users,cls:'',ctx:`<b>${d.students}</b> inscrit${d.students>1?'s':''} à ce mois`},
  {label:'Classes',value:d.classes,icon:kpiIcons.book,cls:' kpi-icon--gold',ctx:`<b>${d.classes}</b> groupe${d.classes>1?'s':''} actif${d.classes>1?'s':''}`},
  {label:'Paiements du mois',value:money(d.paid_amount),icon:kpiIcons.wallet,cls:'',ctx:`<b>${d.payments_count||0}</b> paiement${(d.payments_count||0)>1?'s':''} ce mois`},
  {label:'Impayés',value:`<span class="kpi-unpaid"><span class="kpi-unpaid-count">${d.unpaid_count} <small>élève${d.unpaid_count>1?'s':''}</small></span><span class="kpi-unpaid-amount">${money(d.unpaid_amount)}</span></span>`,icon:kpiIcons.alert,cls:' kpi-icon--red',ctx:`<b>${String(rate).replace('.',',')}%</b> taux de recouvrement`}];
 $('kpis').innerHTML=kpis.map(x=>`<div class="kpi"><span class="kpi-icon${x.cls}">${x.icon}</span><small>${x.label}</small><b>${x.value}</b><p class="kpi-context">${x.ctx}</p></div>`).join('');
 $('recent').innerHTML=d.recent_payments.map(p=>`<div class="row">${personHtml(p.first_name,p.last_name,`${esc(p.receipt_no||'')} · ${esc(p.month||'')}`)}<span class="actions"><span class="status-pill status-pill--paid">Payé</span><b class="amount nowrap">${money(p.amount)}</b>${receiptBtn(p.id)}</span></div>`).join('')||'<p class="muted">Aucun paiement</p>';
 $('dashUnpaid').innerHTML=d.unpaid.map(s=>`<div class="row">${personHtml(s.first_name,s.last_name,classLabel(s))}<span class="actions"><span class="status-pill status-pill--unpaid">Pas encore payé</span><b class="amount amount--late nowrap">${money(s.remaining)}</b>${waReminderBtn(s)}<button type="button" class="encaisser-btn" onclick="openPayment(${s.id})">Encaisser</button></span></div>`).join('')||'<p>Tout est payé ✓</p>'}
async function loadClasses(){classes=await api('/api/classes');const opts='<option value="">Toutes les classes</option>'+classes.map(c=>`<option value="${c.id}">${esc(c.name)}</option>`).join('');
 /* Preserve filter selections: rebuilding <option>s reset studentClass to ""
    before loadStudents() read it, so the Élèves class filter never applied. */
 const sc=$('studentClass').value;
 $('studentClass').innerHTML=opts;$('studentClass').value=sc;
 $('classesGrid').innerHTML=classes.map(c=>`<div class="card"><h3>${esc(c.name)}</h3><p class="muted">${esc(c.level)} · ${esc(c.teacher)}</p><p><span class="pill">${c.students} élèves</span> <b>${money(c.monthly_fee)}/mois</b></p><button class="ghost" onclick='openClass(${JSON.stringify(c)})'>Modifier</button> <button class="icon" onclick="delClass(${c.id})">🗑</button></div>`).join('')}
async function loadStudents(){const q=encodeURIComponent($('studentQ').value),c=$('studentClass').value;students=await api(`/api/students?q=${q}&class_id=${c}&active=true`);
 $('studentsBody').innerHTML=students.map(s=>`<tr><td>${personHtml(s.first_name,s.last_name)}</td><td>${classLabel(s)||'-'}</td><td>${esc(s.parent_name)}</td><td>${esc(s.parent_phone)}</td><td>${money(s.fee)}</td><td><button class="icon" onclick='openStudent(${JSON.stringify(s)})'>✏️</button><button class="icon" onclick="delStudent(${s.id})">🗑</button></td></tr>`).join('')}
async function loadPayments(){const m=$('payMonth').value,q=encodeURIComponent($('payQ').value);const [pays,un]=await Promise.all([api(`/api/payments?month=${m}&q=${q}`),api('/api/payments/unpaid?month='+m)]);
 $('paymentsBody').innerHTML=pays.map(p=>`<tr><td class="nowrap">${p.receipt_no}</td><td>${personHtml(p.first_name,p.last_name)}</td><td class="nowrap">${p.month}</td><td class="nowrap"><b>${money(p.amount)}</b></td><td class="actions">${receiptBtn(p.id)}${waBtn(p)} <button class="icon" onclick="delPayment(${p.id})">🗑</button></td></tr>`).join('');
 $('unpaidList').innerHTML=un.map(s=>`<div class="row">${personHtml(s.first_name,s.last_name,`${classLabel(s)} · reste ${money(s.remaining)}`)}<span class="actions"><span class="status-pill status-pill--unpaid">Pas encore payé</span>${waReminderBtn(s)}<button type="button" class="encaisser-btn" onclick="openPayment(${s.id})">Encaisser</button></span></div>`).join('')||'<p>Tout est payé ✓</p>'}
const monthNames=['Janvier','Février','Mars','Avril','Mai','Juin','Juillet','Août','Septembre','Octobre','Novembre','Décembre'];
const fmtMonth=m=>m?monthNames[+m.slice(5,7)-1]+' '+m.slice(0,4):'-';
async function loadArchives(){const y=$('archYear').value,m=$('archMonth').value,q=encodeURIComponent($('archQ').value);
 const d=await api(`/api/payments/archive?year=${y}&month=${m}&q=${q}`);
 $('archCsv').href=`/api/payments/archive.csv?year=${y}&month=${m}&q=${q}`;
 const cur=$('archYear').value;$('archYear').innerHTML='<option value="">Toutes les années</option>'+d.years.map(v=>`<option value="${v}">${v}</option>`).join('');$('archYear').value=cur;
 $('archSpan').textContent=d.first_month?`Archive complète : de ${fmtMonth(d.first_month)} à ${fmtMonth(d.last_month)} (depuis le démarrage du système)`:'Aucun paiement enregistré pour le moment';
 const period=(y||m)?((m?monthNames[+m-1]+' ':'')+(y||'toutes les années')):'Toutes les périodes';
 $('archKpis').innerHTML=[['Période',period,kpiIcons.book,' kpi-icon--gold','archive complète'],['Paiements',d.count,kpiIcons.receipt,'','reçus enregistrés'],['Total de la période',money(d.total),kpiIcons.wallet,'','montant encaissé']].map(x=>`<div class="kpi"><span class="kpi-icon${x[3]}">${x[2]}</span><small>${x[0]}</small><b>${x[1]}</b><p class="kpi-context">${x[4]}</p></div>`).join('');
 $('archBody').innerHTML=d.payments.map(p=>`<tr><td class="nowrap">${esc(p.receipt_no||'')}</td><td>${personHtml(p.first_name,p.last_name)}</td><td>${classLabel(p)||'-'}</td><td class="nowrap">${fmtMonth(p.month)}</td><td class="nowrap">${esc(p.paid_at)}</td><td class="nowrap">${methodPill(p.method)}${(p.status&&p.status!=='active')?' <span class=\"status-pill status-pill--unpaid\">Annulé</span>':''}</td><td class="nowrap"><b>${money(p.amount)}</b></td><td class="actions">${receiptBtn(p.id)}</td></tr>`).join('')||'<tr><td colspan="8" class="muted">Aucun paiement pour cette sélection</td></tr>';
 $('archByMonth').innerHTML=d.by_month.map(x=>`<div class="row"><span>${fmtMonth(x.month)}<br><small class="muted">${x.count} paiement(s)</small></span><b>${money(x.total)}</b></div>`).join('')||'<p class="muted">Aucun paiement</p>'}
const delTypeLabel={payment:'Paiement',student:'Élève',class:'Classe'};
const actActionLabel={added:'Ajout',deleted:'Suppression',archived:'Suppression (archivé)',cancelled:'Annulation paiement'};
async function loadDeletions(){const a=$('actAction').value,t=$('delType').value,q=encodeURIComponent($('delQ').value);
 const d=await api(`/api/activity?action=${a}&type=${t}&q=${q}`);
 $('delBody').innerHTML=d.activities.map(x=>`<tr><td class="nowrap"><span class="act-pill act-pill--${x.action==='added'?'added':'suppression'}">${actActionLabel[x.action]||esc(x.action)}</span></td><td class="nowrap"><span class="del-pill del-pill--${esc(x.entity_type)}">${delTypeLabel[x.entity_type]||esc(x.entity_type)}</span></td><td><b>${esc(capName(x.name))}</b>${x.details?`<br><small class="muted">${esc(x.details)}</small>`:''}</td><td>${esc(x.class_name?capName(x.class_name):'-')}</td><td class="nowrap">${x.amount==null?'-':money(x.amount)}</td><td class="nowrap">${esc(fmtDateTime(x.added_at||x.deleted_at||x.created_at))}</td></tr>`).join('')||'<tr><td colspan="6" class="muted">Aucune activité enregistrée</td></tr>'}
function field(label,name,val='',type='text',req=''){return `<label>${label}<input name="${name}" type="${type}" value="${esc(val??'')}" ${req}></label>`}
function openModal(title,html,fn,opts={}){$('modalTitle').textContent=title;document.querySelector('.modalcard').classList.toggle('settings-card',!!opts.settings);$('modalForm').classList.toggle('settings-form',!!opts.settings);$('modalForm').innerHTML=html+'<div class="modal-footer"><button class="primary">Enregistrer</button></div>';$('modal').hidden=false;$('modalForm').scrollTop=0;$('modalForm').onsubmit=async e=>{e.preventDefault();const d={};for(const[k,v]of new FormData(e.target)){if(k in d)d[k]=[].concat(d[k],v);else d[k]=v}try{await fn(d);closeModal();if(!opts.noToast)toast('Enregistré');loadAll()}catch(err){alert(err.message)}}}
function closeModal(){$('modal').hidden=true}
document.addEventListener('DOMContentLoaded',()=>{const c=$('successClose');if(c)c.onclick=closeSuccessModal;const m=$('successModal');if(m)m.addEventListener('click',e=>{if(e.target===m)closeSuccessModal()})});document.addEventListener('keydown',e=>{if(e.key==='Escape')closeSuccessModal()});
function openClass(c={}){openModal(c.id?'Modifier classe':'Nouvelle classe',field('Nom','name',c.name,'text','required')+field('Niveau','level',c.level)+field('Enseignant','teacher',c.teacher)+field('Frais mensuel (DH)','monthly_fee',c.monthly_fee||0,'number','required min=0')+field('Capacité','capacity',c.capacity||30,'number'),d=>api('/api/classes'+(c.id?'/'+c.id:''),{method:c.id?'PUT':'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({...d,monthly_fee:+d.monthly_fee,capacity:+d.capacity})}))}
function openStudent(s={}){const selected=new Set((s.class_ids&&s.class_ids.length?s.class_ids:(s.class_id?[s.class_id]:[])).map(Number));
 const checks=classes.map(c=>`<label class="class-check"><input type="checkbox" name="class_ids" value="${c.id}" ${selected.has(c.id)?'checked':''}><span>${esc(c.name)}<small class="muted"> · ${money(c.monthly_fee)}/mois</small></span></label>`).join('');
 openModal(s.id?'Modifier élève':'Nouvel élève',field('Prénom','first_name',s.first_name,'text','required')+field('Nom','last_name',s.last_name,'text','required')
 +`<div class="class-checks-wrap"><span class="class-checks-title">Classes / cours (2 ou 3 possibles)</span><div class="class-checks">${checks||'<span class="muted">Aucune classe</span>'}</div><small class="muted">Frais mensuel = somme des classes choisies, sauf frais spécial.</small></div>`
 +field('Parent','parent_name',s.parent_name)+field('Téléphone parent','parent_phone',s.parent_phone,'tel')+field("Date d'inscription",'enrolled_on',(s.enrolled_on||s.enrolled_at||today).slice(0,10),'date','required')+field('Frais spécial (vide = somme des classes)','monthly_fee',s.monthly_fee,'number'),
 d=>{const ids=[].concat(d.class_ids||[]).map(Number).filter(Boolean);
  if(!ids.length)throw new Error('Choisir au moins une classe / un cours');
  return api('/api/students'+(s.id?'/'+s.id:''),{method:s.id?'PUT':'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({first_name:d.first_name,last_name:d.last_name,class_ids:ids,class_id:ids[0],parent_name:d.parent_name,parent_phone:d.parent_phone,enrolled_on:d.enrolled_on||today,monthly_fee:d.monthly_fee===''?null:+d.monthly_fee})})})}

/* Confirmation après paiement: ne dit "envoyé" que si envoi direct confirmé */
function closeSuccessModal(){$('successModal').hidden=true}
function showPaymentSuccess(p,wa){
 $('successDetails').innerHTML=`<div><span>N° de reçu</span><b>${esc(p.receipt_no||'-')}</b></div><div><span>Élève</span><b>${esc(p.first_name||'')} ${esc(p.last_name||'')}</b></div><div><span>Montant</span><b>${money(p.amount)}</b></div>`;
 const box=$('successWa');
 if(wa&&wa.state==='direct'){box.className='success-wa success-wa-ok';box.textContent='Message WhatsApp envoyé directement ✓'}
 else{box.className='success-wa success-wa-warn';box.textContent='Message WhatsApp non envoyé'+(wa&&wa.reason?' : '+wa.reason:'')}
 $('successReceipt').href='/api/payments/'+p.id+'/receipt';
 $('successModal').hidden=false;$('successClose').focus()}
async function openPayment(preselectId){const all=await api('/api/students?active=true');
 /* Recherche élève: taper filtre la liste lettre par lettre (insensible aux accents),
    utile quand il y a beaucoup d'élèves. Sélection au clic ou au clavier. */
 const norm=v=>String(v||'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().trim();
 const entries=all.map(s=>{const name=`${s.first_name} ${s.last_name}`.trim();
  const classes=(s.class_names&&s.class_names.length?s.class_names:[s.class_name]).filter(Boolean).join(' + ');
  return {s,name,classes,search:norm(name)}}).sort((a,b)=>a.name.localeCompare(b.name,'fr'));
 const studentField=`<label>Élève<div class="student-autocomplete">`
  +`<input class="student-search" type="text" placeholder="Tapez le nom de l'élève…" autocomplete="off" role="combobox" aria-autocomplete="list" aria-expanded="false" aria-controls="studentAutocompleteList" required>`
  +`<input type="hidden" name="student_id" value="">`
  +`<div class="student-autocomplete-list" id="studentAutocompleteList" role="listbox" hidden></div></div>`
  +`<small class="student-selected-class muted" hidden></small></label>`;
 openModal('Enregistrer un paiement',studentField+field('Montant (DH)','amount','','number','required min=1')+field('Mois','month',$('payMonth').value,'month','required')+`<label>Méthode<select name="method"><option value="especes">Espèces</option><option value="virement">Virement</option><option value="carte">Carte</option><option value="cheque">Chèque</option></select></label>`+field('Date','paid_at',today,'date'),async d=>{if(!d.student_id)throw new Error('Choisir un élève dans la liste');const stu=all.find(x=>x.id===+d.student_id);const hasPhone=!!waNumber(stu&&stu.parent_phone);const doWa=waAuto()&&hasPhone;const st=doWa?await refreshWaStatus():null;const waDirect=!!(st&&st.connected);const w=window.open('','_blank');const waW=doWa&&!waDirect?window.open('','_blank'):null;try{const p=await api('/api/payments',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({...d,student_id:+d.student_id,amount:+d.amount})});paymentCache[p.id]=p;const url='/api/payments/'+p.id+'/receipt?auto=1';if(w)w.location=url;else window.open(url,'_blank');let waOutcome=!waAuto()?{state:'disabled',reason:'envoi automatique désactivé dans Réglages'}:!hasPhone?{state:'no-phone',reason:'téléphone du parent manquant'}:{state:'failed',reason:'envoi non confirmé'};if(doWa){let sent=false,directFailed=false,directError='';try{sent=await waDirectSend(p.parent_phone,waReceiptMsg(p))}catch(e){directFailed=true;directError=e.message;console.error(e)}if(sent){await markWaSent(p.id);waOutcome={state:'direct'}}else{const link=waReceiptLink(p);let opened=false;if(waW){waW.location=link;opened=true}else opened=!!window.open(link,'_blank');if(opened&&!directFailed){await markWaSent(p.id);waOutcome={state:'fallback',reason:'WhatsApp non connecté en direct — lien wa.me ouvert, cliquez sur Envoyer dans WhatsApp'}}else if(opened&&directFailed)waOutcome={state:'failed',reason:'envoi direct échoué ('+directError+') — lien wa.me ouvert pour envoi manuel, message non marqué comme envoyé'};else waOutcome={state:'failed',reason:(directFailed?'envoi direct échoué ('+directError+') et ':'')+'fenêtre WhatsApp bloquée, autorisez les popups'}}}showPaymentSuccess(p,waOutcome)}catch(e){if(w)w.close();if(waW)waW.close();throw e}},{noToast:true});
 const form=$('modalForm'),wrap=form.querySelector('.student-autocomplete'),
  stuInput=form.querySelector('.student-search'),stuId=form.querySelector('[name=student_id]'),
  list=form.querySelector('.student-autocomplete-list'),selClass=form.querySelector('.student-selected-class'),
  amt=form.querySelector('[name=amount]'),mon=form.querySelector('[name=month]');
 let matches=[],activeIndex=-1,fillToken=0;
 /* Montant auto-rempli: reste du mois sélectionné, sinon frais de l'élève */
 async function fillAmount(){const stu=all.find(x=>x.id===+stuId.value);if(!stu)return;const token=++fillToken;let val=stu.fee;
  try{const un=await api('/api/payments/unpaid?month='+mon.value);const row=un.find(x=>x.id===stu.id);if(row&&Number(row.remaining)>0)val=row.remaining}catch(e){console.error(e)}
  if(token===fillToken&&+stuId.value===stu.id)amt.value=val}
 function closeList(){list.hidden=true;stuInput.setAttribute('aria-expanded','false');stuInput.removeAttribute('aria-activedescendant');activeIndex=-1}
 function updateActive(){list.querySelectorAll('.student-option').forEach((el,i)=>{const on=i===activeIndex;el.classList.toggle('active',on);el.setAttribute('aria-selected',on?'true':'false');if(on){stuInput.setAttribute('aria-activedescendant',el.id);el.scrollIntoView({block:'nearest'})}})}
 function renderList(){const tokens=norm(stuInput.value).split(/\s+/).filter(Boolean);
  matches=entries.filter(e=>tokens.every(t=>e.search.includes(t)));
  const shown=matches.slice(0,50);
  list.innerHTML=shown.map(e=>`<button type="button" class="student-option" id="student-option-${e.s.id}" role="option" aria-selected="false" data-student-id="${e.s.id}"><b>${esc(e.name)}</b>${e.classes?`<small>${esc(e.classes)}</small>`:''}</button>`).join('')
   +(matches.length>shown.length?`<div class="student-autocomplete-more">${shown.length} premiers résultats sur ${matches.length} — continuez à taper pour affiner</div>`:'')
   +(!matches.length?'<div class="student-autocomplete-empty">Aucun élève trouvé</div>':'');
  list.hidden=false;stuInput.setAttribute('aria-expanded','true');
  activeIndex=shown.length?0:-1;updateActive()}
 function selectStudent(entry){if(!entry)return;stuId.value=entry.s.id;stuInput.value=entry.name;stuInput.setCustomValidity('');
  selClass.textContent=entry.classes;selClass.hidden=!entry.classes;closeList();fillAmount()}
 function clearSelection(){if(!stuId.value)return;stuId.value='';selClass.hidden=true;amt.value='';fillToken++;
  stuInput.setCustomValidity('Choisir un élève dans la liste')}
 stuInput.setCustomValidity('Choisir un élève dans la liste');
 if(!entries.length){stuInput.disabled=true;stuInput.placeholder='Aucun élève actif'}
 stuInput.addEventListener('input',()=>{clearSelection();renderList()});
 stuInput.addEventListener('focus',renderList);
 stuInput.addEventListener('blur',()=>{if(!stuId.value){const exact=entries.find(e=>e.search===norm(stuInput.value));if(exact)selectStudent(exact)}});
 stuInput.addEventListener('keydown',e=>{
  if(e.key==='ArrowDown'||e.key==='ArrowUp'){e.preventDefault();
   if(list.hidden){renderList();return}
   const n=Math.min(matches.length,50);if(!n)return;
   activeIndex=(activeIndex+(e.key==='ArrowDown'?1:-1)+n)%n;updateActive()}
  else if(e.key==='Enter'&&!list.hidden&&activeIndex>=0){e.preventDefault();selectStudent(matches[activeIndex])}
  else if(e.key==='Escape'&&!list.hidden){e.preventDefault();closeList()}
  else if(e.key==='Tab')closeList()});
 list.addEventListener('pointerdown',e=>{const btn=e.target.closest('.student-option');if(!btn)return;
  e.preventDefault();selectStudent(entries.find(x=>x.s.id===+btn.dataset.studentId))});
 const outsideClick=e=>{if(!document.contains(wrap)){document.removeEventListener('pointerdown',outsideClick);return}
  if(!wrap.contains(e.target))closeList()};
 document.addEventListener('pointerdown',outsideClick);
 mon.addEventListener('change',fillAmount);
 if(preselectId){const entry=entries.find(e=>e.s.id===+preselectId);if(entry)selectStudent(entry)}
 stuInput.focus()}
/* Modale de confirmation de suppression (remplace confirm() natif) */
let deleteAction=null;
function closeDeleteModal(){$('deleteModal').hidden=true;deleteAction=null}
function openDeleteConfirm({message,warning='',blocked=false,confirmLabel='Supprimer',onConfirm}){
 $('deleteTitle').textContent='Confirmer la suppression';
 $('deleteMessage').innerHTML=message;
 $('deleteWarning').textContent=warning;$('deleteWarning').hidden=!warning;
 $('deleteError').hidden=true;$('deleteError').textContent='';
 const btn=$('deleteConfirm');btn.textContent=confirmLabel;btn.disabled=blocked;
 deleteAction=onConfirm;$('deleteModal').hidden=false;$('deleteCancel').focus()}
$('deleteCancel').onclick=closeDeleteModal;
$('deleteModal').addEventListener('click',e=>{if(e.target===$('deleteModal'))closeDeleteModal()});
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!$('deleteModal').hidden)closeDeleteModal()});
$('deleteConfirm').onclick=async()=>{if(!deleteAction)return;const btn=$('deleteConfirm');
 btn.disabled=true;btn.textContent='Suppression…';
 try{await deleteAction();closeDeleteModal();toast('Supprimé');loadAll()}
 catch(e){/* ex. 409 classe avec élèves: message clair DANS la modale */
  $('deleteError').textContent=e.message;$('deleteError').hidden=false;
  btn.disabled=false;btn.textContent='Supprimer'}};
function delClass(id){const c=classes.find(x=>x.id===id)||{name:'cette classe',students:0};
 const n=Number(c.students||0);
 openDeleteConfirm({
  message:`Voulez-vous vraiment supprimer la classe <b>« ${esc(c.name)} »</b> ?`,
  warning:n?`⚠ ${n} élève${n>1?'s sont inscrits':' est inscrit'} dans cette classe : elle ne peut pas être supprimée. Déplacez ou supprimez d'abord ces élèves.`:'Cette classe est vide. Cette action est définitive.',
  blocked:n>0,
  onConfirm:()=>api('/api/classes/'+id,{method:'DELETE'})})}
function delStudent(id){const s=students.find(x=>x.id===id);
 const name=s?`${s.first_name} ${s.last_name}`:'cet élève';
 openDeleteConfirm({
  message:`Voulez-vous vraiment supprimer l'élève <b>« ${esc(name)} »</b> ?`,
  warning:"Si l'élève a déjà des paiements, il sera archivé (historique conservé) au lieu d'être supprimé définitivement.",
  onConfirm:()=>api('/api/students/'+id,{method:'DELETE'})})}
function delPayment(id){const reason=prompt('Annuler ce paiement ? Le reçu et l\'historique seront conservés.\n\nRaison de l\'annulation :','');if(reason===null)return;api('/api/payments/'+id+'/cancel',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({reason})}).then(()=>{toast('Paiement annulé');loadAll()}).catch(e=>alert(e.message))}
['dashMonth','payMonth','payQ','studentQ','archYear','archMonth','archQ','delQ','finMonth'].forEach(id=>$(id).addEventListener('input',loadAll));
$('delType').addEventListener('change',loadDeletions);
$('actAction').addEventListener('change',loadDeletions);
$('studentClass').addEventListener('change',loadStudents);
async function loadFinance(){const inp=$('finMonth');if(!inp.value)inp.value=$('dashMonth').value||new Date().toISOString().slice(0,7);const month=inp.value;$('finCsv').href='/api/reports/finance.csv?month='+month;try{const[r,exp,cash]=await Promise.all([api('/api/reports/finance?month='+month),api('/api/expenses?month='+month),api('/api/cash')]);$('finKpis').innerHTML=[['Recettes nettes',money(r.net_revenue),'Remboursements '+money(r.refunds)],['Dépenses',money(r.expenses),''],['Résultat net',money(r.net),''],['Recouvrement',(r.collection_rate==null?'-':r.collection_rate+' %'),'Dû '+money(r.due_total)],['Impayés',money(r.unpaid_total),r.unpaid_count+' élève(s)'],['Caisse attendue (jour)',money(cash.expected_amount),cash.session?('Session '+cash.session.status):'Non ouverte']].map(k=>`<div class="card kpi"><span>${k[0]}</span><b>${k[1]}</b><small class="muted">${k[2]}</small></div>`).join('');$('expensesList').innerHTML=exp.expenses.map(e=>`<div class="backup-row"><span><b>${esc(e.category)}</b> ${esc(e.description||'')}<br><small class="muted">${esc(e.expense_date)} · ${esc(e.method)}${e.status!=='active'?' · Annulée':''}</small></span><span><b>${money(e.amount)}</b>${e.status==='active'?` <button class="icon" title="Annuler" onclick="cancelExpense(${e.id})">✕</button>`:''}</span></div>`).join('')||'<p class="muted">Aucune dépense ce mois.</p>';$('finBreakdown').innerHTML='<h4>Par méthode</h4>'+(r.by_method.map(x=>`<div class="backup-row"><span>${esc(x.method)} (${x.count})</span><b>${money(x.total)}</b></div>`).join('')||'<p class="muted">Aucune recette.</p>')+'<h4>Par classe</h4>'+r.by_class.map(x=>`<div class="backup-row"><span>${esc(x.class_name)} (${x.count})</span><b>${money(x.total)}</b></div>`).join('')+'<h4>Dépenses par catégorie</h4>'+r.expenses_by_category.map(x=>`<div class="backup-row"><span>${esc(x.category)} (${x.count})</span><b>${money(x.total)}</b></div>`).join('')}catch(e){console.error(e)}}
function openExpense(){openModal('Nouvelle dépense',`<label>Catégorie<input name="category" required placeholder="Loyer, salaires, fournitures…"></label><label>Description<input name="description"></label><label>Montant (DH)<input name="amount" type="number" min="0" step="0.01" required></label><label>Date<input name="expense_date" type="date" value="${new Date().toISOString().slice(0,10)}"></label><label>Méthode<select name="method"><option value="especes">Espèces</option><option value="virement">Virement</option><option value="carte">Carte</option><option value="cheque">Chèque</option></select></label><label>Responsable<input name="responsible"></label>`,async d=>{await api('/api/expenses',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({...d,amount:parseFloat(d.amount)})})})}
async function cancelExpense(id){const reason=prompt("Annuler cette dépense ? L'historique sera conservé. Raison :",'');if(reason===null)return;try{await api('/api/expenses/'+id+'/cancel?reason='+encodeURIComponent(reason),{method:'POST'});toast('Dépense annulée');loadAll()}catch(e){alert(e.message)}}
async function openCash(){try{const cash=await api('/api/cash');const s=cash.session;openModal('Caisse du jour — '+cash.date,`<p>Paiements espèces : <b>${money(cash.cash_payments)}</b><br>Dépenses espèces : <b>${money(cash.cash_expenses)}</b><br>Remboursements espèces : <b>${money(cash.cash_refunds)}</b><br>Attendu en caisse : <b>${money(cash.expected_amount)}</b></p>`+(s?`<label>Montant compté (DH)<input name="counted" type="number" min="0" step="0.01" required></label>`:`<label>Fonds de caisse d'ouverture (DH)<input name="opening" type="number" min="0" step="0.01" value="0"></label>`),async d=>{if(s){const r=await api('/api/cash/'+cash.date+'/close',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({counted_amount:parseFloat(d.counted)})});alert('Caisse clôturée. Écart : '+money(r.difference))}else{await api('/api/cash/open',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({opening_amount:parseFloat(d.opening||0)})})}})}catch(e){alert(e.message)}}
async function loadYears(){try{const years=await api('/api/academic-years');$('yearsGrid').innerHTML=years.map(y=>`<div class="card"><h3>${esc(y.name)} ${y.is_current?'<span class="status-pill status-pill--paid">Actuelle</span>':''} ${y.status==='closed'?'<span class="status-pill status-pill--unpaid">Clôturée</span>':''}</h3><p class="muted">${esc(y.start_month)} → ${esc(y.end_month)}<br>${y.students} inscription(s) · Recettes ${money(y.payments_total)}</p>${y.status!=='closed'?`<button class="ghost" onclick="setCurrentYear(${y.id})">Définir actuelle</button> <button class="ghost" onclick="closeYear(${y.id},'${esc(y.name)}')">Clôturer</button>`:''}</div>`).join('')}catch(e){console.error(e)}}
function openAcademicYear(){const y=new Date().getFullYear();openModal('Nouvelle année scolaire',`<label>Nom<input name="name" required value="${y}-${y+1}"></label><label>Mois de début<input name="start_month" type="month" required value="${y}-09"></label><label>Mois de fin<input name="end_month" type="month" required value="${y+1}-08"></label>`,async d=>{await api('/api/academic-years',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(d)})})}
async function setCurrentYear(id){try{await api('/api/academic-years/'+id+'/set-current',{method:'POST'});toast('Année actuelle mise à jour');loadAll()}catch(e){alert(e.message)}}
async function closeYear(id,name){if(!confirm('Clôturer '+name+' ? Les mois de cette année seront fermés aux paiements (historique préservé).'))return;try{await api('/api/academic-years/'+id+'/close',{method:'POST'});toast('Année clôturée');loadAll()}catch(e){alert(e.message)}}
async function loadModules(){try{const m=await api('/api/modules');if(m.attendance_enabled&&!$('attendanceTab')){const b=document.createElement('button');b.dataset.tab='attendance';b.id='attendanceTab';b.innerHTML='<span>Présence</span>';b.onclick=()=>{showTab('attendance');loadAttendance()};$('tabs').appendChild(b);const sec=document.createElement('section');sec.id='tab-attendance';sec.hidden=true;sec.innerHTML='<div class="toolbar"><input type="date" id="attDay"><button class="primary" onclick="loadAttendance()">Afficher</button></div><div class="card"><div id="attendanceList" class="scroll-list scroll-list--main"></div></div>';document.querySelector('main').appendChild(sec)}}catch(e){}}
async function loadTeachers(){try{const ts=await api('/api/teachers?active=true');$('teachersGrid').innerHTML=ts.map(t=>`<div class="card"><h3>${esc(capName(t.first_name,t.last_name))}</h3><p class="muted">${esc(t.specialty||'')}<br>${esc(t.phone||'')} ${esc(t.email||'')}<br>Matières : ${t.subjects.map(s=>esc(s.name)).join(', ')||'-'}<br>Classes : ${t.classes.map(c=>esc(c.name)).join(', ')||'-'}<br>${t.weekly_hours?Number(t.weekly_hours).toFixed(1)+' h/semaine':''}</p></div>`).join('')||'<p class="muted">Aucun enseignant.</p>'}catch(e){console.error(e)}}
function openTeacher(){openModal('Nouvel enseignant',`<label>Prénom<input name="first_name" required></label><label>Nom<input name="last_name" required></label><label>Téléphone<input name="phone"></label><label>Email<input name="email" type="email"></label><label>Spécialité<input name="specialty"></label><label>Disponibilité<input name="availability" placeholder="Ex. Lun-Ven matin"></label>`,async d=>{await api('/api/teachers',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(d)})})}
function openSubject(){openModal('Nouvelle matière',`<label>Nom<input name="name" required></label><label>Coefficient<input name="coefficient" type="number" step="0.5" min="0" value="1"></label>`,async d=>{await api('/api/subjects',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:d.name,coefficient:parseFloat(d.coefficient||1)})})})}
function openRoom(){openModal('Nouvelle salle',`<label>Nom<input name="name" required></label><label>Capacité<input name="capacity" type="number" min="1" value="30"></label>`,async d=>{await api('/api/rooms',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:d.name,capacity:parseInt(d.capacity||30)})})})}
const dayNames=['','Lundi','Mardi','Mercredi','Jeudi','Vendredi','Samedi','Dimanche'];
async function loadTimetable(){try{const slots=await api('/api/timetable');$('timetableList').innerHTML=slots.map(s=>`<div class="backup-row"><span><b>${dayNames[s.day_of_week]} ${esc(s.start_time)}-${esc(s.end_time)}</b> · ${esc(s.class_name)}<br><small class="muted">${esc(s.subject_name||'')} ${s.teacher_name?'· '+esc(s.teacher_name):''} ${s.room_name?'· '+esc(s.room_name):''}</small></span><button class="icon" onclick="deleteSlot(${s.id})">✕</button></div>`).join('')||'<p class="muted">Aucun créneau.</p>'}catch(e){console.error(e)}}
async function deleteSlot(id){if(!confirm('Retirer ce créneau de l\'emploi du temps ?'))return;try{await api('/api/timetable/'+id,{method:'DELETE'});loadAll()}catch(e){alert(e.message)}}
async function openTimetableSlot(){const[classes,teachers,subjects,rooms]=await Promise.all([api('/api/classes'),api('/api/teachers?active=true'),api('/api/subjects'),api('/api/rooms')]);const opts=(list,label)=>list.map(x=>`<option value="${x.id}">${esc(label(x))}</option>`).join('');openModal('Nouveau créneau',`<label>Classe<select name="class_id">${opts(classes,c=>c.name)}</select></label><label>Enseignant<select name="teacher_id"><option value="">-</option>${opts(teachers,t=>t.first_name+' '+t.last_name)}</select></label><label>Matière<select name="subject_id"><option value="">-</option>${opts(subjects,s=>s.name)}</select></label><label>Salle<select name="room_id"><option value="">-</option>${opts(rooms,r=>r.name)}</select></label><label>Jour<select name="day_of_week">${dayNames.slice(1,7).map((d,i)=>`<option value="${i+1}">${d}</option>`).join('')}</select></label><label>Début<input name="start_time" type="time" required value="08:00"></label><label>Fin<input name="end_time" type="time" required value="09:00"></label>`,async d=>{await api('/api/timetable',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({class_id:+d.class_id,teacher_id:d.teacher_id?+d.teacher_id:null,subject_id:d.subject_id?+d.subject_id:null,room_id:d.room_id?+d.room_id:null,day_of_week:+d.day_of_week,start_time:d.start_time,end_time:d.end_time})})})}
async function loadGrades(){try{const list=await api('/api/assessments');$('assessmentsList').innerHTML=list.map(a=>`<div class="backup-row"><span><b>${esc(a.name)}</b> · ${esc(a.subject_label||'')} · ${esc(a.class_name)}<br><small class="muted">${esc(a.period||'')} · coef ${a.coefficient} · /${a.max_score} · ${a.graded_count} note(s)</small></span><span><button class="ghost" onclick="enterGrades(${a.id},${a.class_id},${a.max_score})">Saisir notes</button></span></div>`).join('')||'<p class="muted">Aucune évaluation.</p>'}catch(e){console.error(e)}}
async function openAssessment(){const[classes,subjects]=await Promise.all([api('/api/classes'),api('/api/subjects')]);openModal('Nouvelle évaluation',`<label>Classe<select name="class_id">${classes.map(c=>`<option value="${c.id}">${esc(c.name)}</option>`).join('')}</select></label><label>Matière<select name="subject_id"><option value="">-</option>${subjects.map(s=>`<option value="${s.id}">${esc(s.name)}</option>`).join('')}</select></label><label>Nom<input name="name" required placeholder="Contrôle 1, Examen…"></label><label>Période<input name="period" placeholder="Trimestre 1"></label><label>Coefficient<input name="coefficient" type="number" step="0.5" min="0" value="1"></label><label>Note max<input name="max_score" type="number" step="1" min="1" value="20"></label><label>Date<input name="assessment_date" type="date"></label>`,async d=>{await api('/api/assessments',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({class_id:+d.class_id,subject_id:d.subject_id?+d.subject_id:null,name:d.name,period:d.period,coefficient:parseFloat(d.coefficient||1),max_score:parseFloat(d.max_score||20),assessment_date:d.assessment_date})})})}
async function enterGrades(aid,classId,maxScore){const studentsList=await api('/api/students?active=true&class_id='+classId);openModal('Saisir les notes (/'+maxScore+')',studentsList.map(s=>`<label>${esc(capName(s.first_name,s.last_name))}<input name="score_${s.id}" type="number" step="0.25" min="0" max="${maxScore}"></label>`).join('')||'<p class="muted">Aucun élève dans cette classe.</p>',async d=>{const items=studentsList.filter(s=>d['score_'+s.id]!==''&&d['score_'+s.id]!=null).map(s=>({student_id:s.id,score:parseFloat(d['score_'+s.id])}));await api('/api/grades',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({assessment_id:aid,items})})})}
async function loadAttendance(){const inp=$('attDay');if(!inp.value)inp.value=new Date().toISOString().slice(0,10);try{const r=await api('/api/attendance/report?day='+inp.value);$('attendanceList').innerHTML='<p class="muted">'+Object.entries(r.counts).map(([k,v])=>k+': '+v).join(' · ')+'</p>'+r.students.map(s=>`<div class="backup-row"><span><b>${esc(capName(s.first_name,s.last_name))}</b> <small class="muted">${esc(s.status||'non marqué')}</small></span><span>${['present','absent','retard','justified'].map(st=>`<button class="ghost" onclick="markAttendance(${s.id},'${st}')">${st}</button>`).join(' ')}</span></div>`).join('')}catch(e){console.error(e)}}
async function markAttendance(sid,status){try{await api('/api/attendance',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({day:$('attDay').value,items:[{student_id:sid,status}]})});loadAttendance()}catch(e){alert(e.message)}}
async function loadAll(){try{await loadClasses();await loadModules();await Promise.all([loadDashboard(),loadStudents(),loadPayments(),loadArchives(),loadDeletions(),loadFinance(),loadYears(),loadTeachers(),loadTimetable(),loadGrades()])}catch(e){console.error(e)}}
bootstrapAuth().then(ok=>{if(ok){loadBranding();loadAll()}});

async function _importPayload(){const f=$('importFile').files[0];if(!f){alert('Choisissez un fichier CSV ou Excel');return null}const buf=await f.arrayBuffer();let bin='';const bytes=new Uint8Array(buf);for(let i=0;i<bytes.length;i+=8192)bin+=String.fromCharCode(...bytes.subarray(i,i+8192));return{filename:f.name,content_base64:btoa(bin),mode:$('importMode').value,create_missing_classes:true}}
async function previewImport(){const p=await _importPayload();if(!p)return;try{const r=await api('/api/import/students/preview',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(p)});$('importResult').textContent=`${r.total} ligne(s) : ${r.summary.new} nouveau(x), ${r.summary.duplicate} doublon(s), ${r.summary.error} erreur(s). `+r.rows.filter(x=>x.status==='error').slice(0,5).map(x=>'Ligne '+x.line+': '+x.errors.join(', ')).join(' · ')}catch(e){$('importResult').textContent=e.message}}
async function runImport(){const p=await _importPayload();if(!p)return;if(!confirm('Importer ces élèves ? Une sauvegarde sera créée avant.'))return;try{const r=await api('/api/import/students',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(p)});$('importResult').textContent=`Import terminé : ${r.created} créé(s), ${r.updated} mis à jour, ${r.skipped_duplicates} doublon(s) ignoré(s), ${r.classes_created} classe(s) créée(s). Sauvegarde : ${r.backup_before_import}`;loadAll()}catch(e){$('importResult').textContent=e.message}}

/* ===== Stage 5: Arabic RTL (interface labels) ===== */
const I18N_AR={
"Vue d'ensemble":"نظرة عامة","Tableau de bord":"لوحة القيادة","Élèves":"التلاميذ","Classes":"الأقسام",
"Paiements":"الأداءات","Finance":"المالية","Années scolaires":"السنوات الدراسية","Enseignants":"الأساتذة",
"Emploi du temps":"استعمال الزمن","Notes":"النقط","Notes et évaluations":"النقط والتقييمات","Présence":"الحضور",
"Archives":"الأرشيف","Réglages":"الإعدادات","+ Nouveau paiement":"أداء جديد +","Paiements récents":"الأداءات الأخيرة",
"Impayés du mois":"غير المؤدى هذا الشهر","Rechercher un élève, reçu...":"ابحث عن تلميذ، وصل...",
"+ Élève":"تلميذ +","+ Classe":"قسم +","+ Paiement":"أداء +","Enregistrer":"حفظ","Annuler":"إلغاء",
"Modifier":"تعديل","Supprimer":"حذف","Rechercher":"بحث","Imprimer":"طباعة","Exporter":"تصدير",
"Évaluations":"التقييمات","+ Évaluation":"تقييم +","+ Enseignant":"أستاذ +","+ Matière":"مادة +",
"+ Salle":"قاعة +","+ Créneau":"حصة +","Afficher":"عرض","Connexion":"تسجيل الدخول","Se connecter":"دخول",
"Nom d'utilisateur":"اسم المستخدم","Mot de passe":"كلمة المرور","Déconnexion":"تسجيل الخروج",
"Utilisateurs et permissions":"المستخدمون والصلاحيات","Import / Export":"الاستيراد / التصدير",
"Modules optionnels":"وحدات اختيارية","Sauvegardes":"النسخ الاحتياطية","WhatsApp":"واتساب"};
let currentLang=localStorage.getItem('ecole_lang')||'fr';
function translatePage(){
  const ar=currentLang==='ar';
  document.documentElement.lang=ar?'ar':'fr';
  document.documentElement.dir=ar?'rtl':'ltr';
  const btn=$('langToggle'); if(btn) btn.textContent=ar?'Français':'العربية';
  if(!ar) return;
  const walker=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);
  const nodes=[]; while(walker.nextNode()) nodes.push(walker.currentNode);
  for(const n of nodes){const t=n.nodeValue.trim(); if(I18N_AR[t]) n.nodeValue=n.nodeValue.replace(t,I18N_AR[t]);}
  document.querySelectorAll('[placeholder]').forEach(el=>{if(I18N_AR[el.placeholder])el.placeholder=I18N_AR[el.placeholder]});
}
function toggleLang(){
  currentLang=currentLang==='ar'?'fr':'ar';
  localStorage.setItem('ecole_lang',currentLang);
  if(currentLang==='fr'){location.reload();return;}
  translatePage();
}
let _i18nTimer=null;
new MutationObserver(()=>{if(currentLang!=='ar')return;clearTimeout(_i18nTimer);_i18nTimer=setTimeout(translatePage,150)})
  .observe(document.body,{childList:true,subtree:true});
if(currentLang==='ar') translatePage();
