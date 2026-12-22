/* Cliente del backend: sesión Django, CSRF y MariaDB. No almacena datos personales en el navegador. */
'use strict';
document.documentElement.dataset.amaruStarting='true';
(() => {
const guard=window.AmaruSession;
if(!guard||guard.blocked){
 delete document.documentElement.dataset.amaruStarting;
 document.documentElement.dataset.amaruReady='true';
 return;
}
const screen=document.getElementById('screen'),page=document.body.dataset.page;
const params=new URLSearchParams(location.search);
let cartRenderVersion=0;
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let session,csrf='',signature='',review=null,qrRefresh=null,refreshAppointmentCalendar;
const appointmentStates=['Confirmada','Reagendada','En atención','Finalizada','Cancelada','No asistió'];
const appointmentServices=['Evaluación óptica','Ajuste de lentes','Retiro de lentes','Otra atención'];
const states=['Registrada','En fabricación','Control de calidad','Disponible para retiro'];
const names={clientes:'Clientes',recetas:'Recetas ópticas',cotizaciones:'Cotizaciones',ordenes:'Pedidos y órdenes',recepcion:'Entrega de lentes',documentos:'Documentos',solicitudes:'Agendamientos y contactos',garantias:'Garantías y reparaciones',inventario:'Inventario'};
const endpoints={clientes:'clients',recetas:'prescriptions',cotizaciones:'quotes',ordenes:'orders',recepcion:'orders',documentos:'receipts',solicitudes:'inquiries',garantias:'warranties',inventario:'inventory'};
const has=p=>session.permissions.includes('gestion.'+p);
const compactActions=new Set(['cart-remove','quote-edit','client-edit','worker-edit','agreement-edit','file','quote-detail','inquiry-detail']);
const secondaryActions=new Set(['reload','cart-refresh','logout','commerce-bank','commerce-cancel-order','worker-disable','union-suspend']);
const btn=(label,action,id='')=>`<button class="button ${compactActions.has(action)?'soft compact':secondaryActions.has(action)?'soft':'primary'}" type="button" data-op="${action}" data-id="${esc(id)}"${action==='logout'?' title="'+esc(guard.shared)+'"':''}>${label}</button>`;
const actions=(body,kind='')=>'<div class="actions '+kind+'">'+body+'</div>';
const link=(text,url)=>`<a class="button soft" href="${esc(guard.resource(url))}">${text}</a>`;
const note=t=>`<div class="notice">${esc(t)}</div>`;
const head=(title,description='')=>`<div class="page-heading"><div><div class="eyebrow">Ópticas Amaru</div><h1>${esc(title)}</h1>${description?'<p>'+esc(description)+'</p>':''}</div></div>`;
const panel=(title,body)=>`<section class="panel"><div class="panel-head"><h2>${esc(title)}</h2></div><div class="panel-body">${body}</div></section>`;
const input=(key,label,type='text',value='',attrs='required')=>`<div class="field"><label for="${key}">${label}</label><input id="${key}" name="${key}" type="${type}" value="${esc(value)}" ${attrs}></div>`;
const select=(key,label,options,value='')=>`<div class="field"><label for="${key}">${label}</label><select name="${key}" id="${key}">${options.map(o=>{const [v,t]=Array.isArray(o)?o:[o,o];return `<option value="${esc(v)}" ${String(v)===String(value)?'selected':''}>${esc(t)}</option>`;}).join('')}</select></div>`;
const area=(key,label,value='')=>`<div class="field wide"><label for="${key}">${label}</label><textarea name="${key}" id="${key}" required maxlength="2000">${esc(value)}</textarea></div>`;
const check=(key,label)=>`<label class="check"><input type="checkbox" name="${key}">${label}</label>`;
const form=(id,body,label='Guardar en el servidor')=>`<form data-form="${id}"><div class="form-grid">${body}</div><div class="form-actions"><button class="button primary" type="submit">${label}</button></div><p class="form-feedback" role="status"></p></form>`;
const badge=s=>`<span class="badge ${s==='Entregada'?'green':'amber'}">${esc(s)}</span>`;
const table=(headers,rows)=>rows.length?`<div class="table-wrap"><table><thead><tr>${headers.map(h=>`<th>${h}</th>`).join('')}</tr></thead><tbody>${rows.map(row=>`<tr>${row.map((c,i)=>`<td data-label="${headers[i]}">${c&&['Acción','Acciones'].includes(headers[i])?actions(c,'table-actions'):c}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`:'<div class="empty">Todavía no hay registros</div>';
const currency=v=>Number(v).toLocaleString('es-CL',{style:'currency',currency:'CLP',maximumFractionDigits:0});
const date=v=>v?new Date(v.length===10?v+'T12:00:00':v).toLocaleString('es-CL'):'—';
function message(t){const n=document.querySelector('.toast');if(!n)return;n.hidden=false;n.textContent=t;setTimeout(()=>n.hidden=true,6000);}
function dialog(title,body){document.getElementById('dialog-title').textContent=title;document.getElementById('dialog-content').innerHTML=body;document.getElementById('app-dialog').showModal();}
function close(){clearInterval(qrRefresh);qrRefresh=null;document.getElementById('app-dialog')?.close();}
const changed=()=>new Error('Comprueba la sesión actual antes de continuar.');
async function sessionFetch(url,options={}){
 if(guard.blocked)throw changed();
 const context=guard.context;
 const response=await fetch(url,{...options,headers:guard.headers(options.headers),credentials:'same-origin'});
 if(guard.blocked||context!==guard.context)throw changed();
 if(response.status===409&&response.headers.get('X-Amaru-Session-Changed')==='1'){guard.stop();throw changed();}
 return response;
}
async function api(path,options={}){
 const headers={'Accept':'application/json','X-CSRFToken':csrf,...options.headers};
 if(options.body&&!(options.body instanceof FormData)){headers['Content-Type']='application/json';options.body=JSON.stringify(options.body);}
 let r,body;
 const controller=new AbortController();const deadline=setTimeout(()=>controller.abort(),25000);
 try{r=await sessionFetch('/api/'+path,{...options,headers,signal:controller.signal});body=r.headers.get('content-type')?.includes('json')?await r.json():null;}
 catch(err){if(guard.blocked)throw changed();throw new Error(err.name==='AbortError'?'El servidor tarda en responder. Revisa el listado antes de repetir el registro.':'No pudimos conectar con el servidor. Conservamos tus datos para reintentar.');}
 finally{clearTimeout(deadline);}
 if(guard.blocked)throw changed();
 if(!r.ok){
  const flatten=value=>typeof value==='string'?[value]:value&&typeof value==='object'?Object.values(value).flatMap(flatten):[];
  const failure=new Error(flatten(body).join(' ')||'No fue posible completar la operación.');
  failure.status=r.status;failure.fields=body;throw failure;
 }
 return body;
}
async function list(path){return api(path+(path.includes('?')?'&':'?')+'page='+(params.get('pagina')||1));}
function paginationURL(number){const query=new URLSearchParams(params);query.set('pagina',number);return location.pathname+'?'+query;}
function pages(result){return `<p>${esc(result.count)} registros · Página ${esc(params.get('pagina')||1)}</p><div class="actions">${result.previous?link('← Anterior',paginationURL(Number(params.get('pagina')||1)-1)):''}${result.next?link('Siguiente →',paginationURL(Number(params.get('pagina')||1)+1)):''}</div>`;}

const commercial=window.AmaruCommercial({api,esc,head,panel,input,select,area,check,form,table,btn,link,note,currency,date,dialog,close,message,has,screen,params,pages,list,get session(){return session;}});
const organizationQR=window.AmaruOrganizationQR({api,esc,head,panel,input,select,check,form,table,btn,link,note,dialog,message,screen,params,date,mountAppointmentCalendar,appointmentCalendar,appointmentService,appointmentSuccess,invitationDialog,resource:guard.resource,get session(){return session;}});
document.addEventListener('invalid',event=>{
 const f=event.target.form;if(!f?.dataset.form)return;
 const label=[...event.target.labels||[]].map(item=>item.textContent.trim()).find(Boolean);
 const feedback=f.querySelector('.form-feedback');
 if(feedback)feedback.textContent=event.target.validity.valueMissing?(label?'Completa «'+label+'».':'Completa este campo.'):
  event.target.type==='email'?'Ingresa un correo válido.':label?'Revisa «'+label+'».':'Revisa este campo.';
},true);
const registrationLink='<p class="signup-link"><a href="/app/registro.html">¿No tienes una cuenta? Regístrate aquí.</a></p>';
async function renderRegistration(){
 if(session.authenticated){screen.innerHTML=head('Tu sesión está activa')+link('Ir a mis pedidos','consulta.html');return;}
 const setup=await api('register/');
 screen.innerHTML='<div class="brand-feature brand-feature--auth"><img class="institutional-logo" src="/static/interfaz/img/logo-amaru-oficial.png" width="220" height="113" alt="Óptica Amaru · Tu Visión, Tu Imagen"></div>'+head('Crear cuenta','Regístrate para solicitar cotizaciones y consultar tus pedidos desde tu cuenta.')+
 panel('Tus datos',form('register',
  input('name','Nombre completo','text','','required maxlength="180" autocomplete="name"')+
  input('rut','RUT','text','','required maxlength="18" placeholder="12.345.678-5"')+
  input('email','Correo electrónico','email','','required maxlength="150" autocomplete="email"')+
  input('phone','Número de teléfono','tel','','required maxlength="30" autocomplete="tel" placeholder="+56 9 …"')+
  input('password','Contraseña','password','','required maxlength="128" autocomplete="new-password"')+
  input('password_confirmation','Confirmar contraseña','password','','required maxlength="128" autocomplete="new-password"')+
  '<label class="check wide"><input type="checkbox" name="privacy" required><span>Acepto la <a href="privacidad.html" target="_blank" rel="noopener">política de privacidad</a>.</span></label>'+
  '<label class="check wide"><input type="checkbox" name="promotions">Autorizo recibir promociones (opcional).</label>'+
  '<div class="signup-trap" aria-hidden="true"><label for="signup-website">Sitio web (dejar vacío)</label><input id="signup-website" name="website" tabindex="-1" autocomplete="off"></div>'+
  `<input type="hidden" name="challenge" value="${esc(setup.challenge)}"><input type="hidden" name="privacy_version" value="${esc(setup.privacy_version)}">`,
  'Crear mi cuenta')+link('Volver a Iniciar sesión','consulta.html?vista=acceso'));
 screen.querySelector('[data-form=register]').dataset.readyAt=Date.now()+2100;
}
function renderPrivacy(){
 screen.innerHTML=head('Política de privacidad del registro')+panel('Uso de los datos',
  '<p>Ópticas Amaru usa tu nombre, RUT y datos de contacto para gestionar tu cuenta. Vincular una ficha anterior requiere verificar la identidad de su titular.</p>'+
  '<p>Las solicitudes de registro son privadas. La contraseña se guarda mediante un hash y no puede consultarse desde el sistema. La autorización de promociones es opcional y no condiciona la creación de la cuenta.</p>'+
  '<p>Para revisar, corregir o retirar los datos de la cuenta, solicita ayuda al personal autorizado de la óptica. No ingreses antecedentes clínicos en el formulario de registro.</p>'+
  link('Volver al registro','registro.html'));
}
async function renderMyAccount(){
 const data=await api('my-account/');
 const rows=data.inquiries.map(r=>[esc(r.reference),esc(r.kind),
  r.appointment_day?esc(appointmentDate(r.appointment_day))+' '+esc(r.appointment_slot?.slice(0,5)||''):esc(date(r.created_at)),
  r.appointment_day?appointmentBadge(r.status):badge(r.status),r.checkout_url?link('Consultar revisión y pago',r.checkout_url):'']);
 return panel('Mis solicitudes',rows.length?table(['Referencia','Tipo','Fecha','Estado','Acción'],rows):note('Aún no tienes solicitudes enviadas desde esta cuenta.'))+
  ((data.agreement||data.memberships.length)?panel('Mi convenio',note(data.agreement?'Convenio vigente y validado: '+data.agreement:'No tienes un convenio vigente y validado.')+
  (data.memberships||[]).map(row=>`<p>${esc(row.organization)} · ${esc(unionStates[row.state])} · ${row.available?'Vigente':'Sin beneficios vigentes'}</p>`).join('')+
  (session.mining?link('Catálogo de lentes mineros','catalogo.html?scope=mining'):'')):'')+
 '<div id="mis-cotizaciones">'+panel('Mis cotizaciones',table(['Folio','Monto','Estado'],(data.quotes||[]).map(q=>[esc(q.folio),currency(q.amount),q.approved?'Aprobada':'En revisión'])))+'</div>'+
  panel('Mis recetas',form('account-recipe',input('issued_on','Fecha de emisión','date')+
   input('file','Receta privada (JPG, PNG o PDF)','file','','required accept=".jpg,.jpeg,.png,.pdf"'),'Guardar receta privada'));
}

function loginFields(){return form('login',input('username','Usuario o correo','text','','required autocomplete="username"')+
 input('password','Contraseña','password','','required autocomplete="current-password"'),'Iniciar sesión');}
function loginForm({representative=false}={}){
 screen.innerHTML='<div class="brand-feature brand-feature--auth"><img class="institutional-logo" src="/static/interfaz/img/logo-amaru-oficial.png" width="220" height="113" alt="Óptica Amaru · Tu Visión, Tu Imagen"></div>'+
  head(representative?'Acceso de representantes':'Iniciar sesión',representative?'Ingresa con la cuenta autorizada para tu organización.':'Ingresa con tu usuario o correo.')+
  panel('Acceso a tu cuenta',loginFields()+'<p><a href="/recuperar/">¿Olvidaste tu contraseña?</a></p>'+(representative?'':registrationLink));
}
function error(e){screen.innerHTML=head('No se pudo cargar esta sección')+note(e.message)+btn('Reintentar','reload');}

const unionStates={pending:'Pendiente',active:'Activo',inactive:'Inactivo',suspended:'Suspendido'};
let pickupReview=null;
const unionMenu=[
 ['resumen','Resumen'],['convenio','Mi convenio'],['firma','Firmar convenio'],
 ['trabajadores','Mis trabajadores'],['crear','Crear trabajador'],
 ['accesos','Administrar accesos'],['cuenta','Configuración de cuenta'],
];
let unionAdminRows=[];
const hidden=(name,value)=>`<input type="hidden" name="${name}" value="${esc(value)}">`;
const textDate=value=>value?esc(value):'—';
const workerActions=(row,canManage)=>
 (row.state!=='inactive'?btn('Desactivar','worker-disable',row.id):'')+
 (canManage&&row.state!=='active'&&!row.accepted_at?btn('Activar cuenta / Reemitir invitación','worker-reissue',row.id):'')+
 (row.accepted_at&&!row.recovery_requested_at?btn('Solicitar recuperación','worker-recovery',row.id):'')+
 (canManage&&row.state!=='inactive'?btn('Editar datos','worker-edit',row.id):'');

function unionDocument(data){
 const d=data.document;
 if(!d)return note('Aún no hay un documento asociado.');
 return `<p>Versión ${esc(d.version)} · ${d.signed_at?'Firmado por '+esc(d.signer)+' el '+esc(date(d.signed_at)):'Pendiente de firma'}</p>
 <p class="qr-url">SHA-256: ${esc(d.sha256)}</p>`+
 link('Abrir PDF privado','/api/union-documents/'+d.id+'/');
}
function invitationDialog(invitation){
 const url=new URL(invitation.url,location.origin).href;
 dialog('Invitación individual',
  note('Entrégala directamente a su titular por un canal seguro. El enlace vence el '+date(invitation.expires_at)+'.')+
  `<p class="qr-url">${esc(url)}</p>`+btn('Copiar enlace','copy-invitation',url));
}
function renderInvitation(){
 const token=new URLSearchParams(location.hash.slice(1)).get('token')||'';
 if(!/^[A-Za-z0-9_-]{43}$/.test(token)){
  screen.innerHTML=head('Invitación')+note('Abre el enlace individual que te entregó tu organización.');
  return;
 }
 screen.innerHTML=head('Aceptar invitación','Usa este enlace para activar o recuperar tu acceso.')+
 panel('Acceso a Ópticas Amaru',form('claim-invitation',
  input('password','Nueva contraseña','password','','maxlength="128" autocomplete="new-password"')+
  input('password_confirmation','Repite la nueva contraseña','password','','maxlength="128" autocomplete="new-password"')+
  '<label class="check wide"><input type="checkbox" name="accepted" required><span>Acepto la invitación y la <a href="privacidad.html" target="_blank" rel="noopener">política de privacidad</a> para gestionar mi acceso o vinculación.</span></label>','Aceptar invitación')+
  note('Si ya tienes una cuenta personal y estás aceptando una afiliación, inicia sesión abajo y deja en blanco la nueva contraseña.'))+
 (!session.authenticated?panel('Ya tengo cuenta',form('login',
  input('username','Correo o usuario','text','','required autocomplete="username"')+
  input('current_password','Contraseña actual','password','','required autocomplete="current-password"'),'Iniciar sesión')):'');
}
async function renderUnion(){
 if(!session.union){screen.innerHTML=head('Panel del Sindicato')+note('Ingresa con la cuenta institucional del sindicato.');return;}
 const data=await api('union/portal/');
 const u=data.union;
 const selected=unionMenu.find(([key])=>key===params.get('vista'))?.[0]||'resumen';
 const nav=unionMenu.map(([key,label])=>`<a class="button soft" ${key===selected?'aria-current="page"':''} href="sindicato.html?vista=${key}">${label}</a>`).join('');
 screen.innerHTML=head('Panel del Sindicato',u.name)+'<div class="actions union-nav">'+link('Códigos QR de atención','qr_organizacion.html?organizacion='+u.agreement_id)+link('Beneficios institucionales','mis_beneficios.html')+'</div>'+`<nav class="actions union-nav" aria-label="Panel del Sindicato">${nav}</nav>`;
 let content;
 if(selected==='convenio'){
  content=panel('Mi convenio',`<p>${esc(u.display_identifier||u.identifier)} · ${esc(unionStates[u.state])}</p>
   <p>Vigencia: ${textDate(u.starts_on)} a ${textDate(u.ends_on)}</p><p>${esc(u.institutional_details)}</p>`+unionDocument(u));
 }else if(selected==='firma'){
  const doc=u.document;
  content=panel('Firmar convenio',unionDocument(u)+(doc&&!doc.signed_at&&u.state!=='suspended'?
   form('union-sign',hidden('document',doc.id)+hidden('sha256',doc.sha256)+check('accepted',esc(data.acceptance)),'Firmar convenio'):''));
 }else if(selected==='trabajadores'||selected==='accesos'){
  content=panel(selected==='accesos'?'Administrar accesos':'Mis trabajadores',
   table(['Trabajador','RUT','Contacto','Calidad','Fecha','Afiliación','Cuenta','Acciones'],data.workers.map(r=>[
    esc(r.display_name||r.name),esc(r.rut),esc(r.email)+'<br>'+esc(r.phone),esc(r.role),
    esc(date(r.created_at)),badge(unionStates[r.state]),esc(r.account_state)+(r.recovery_requested_at?'<p>Recuperación solicitada</p>':''),
    `<div class="actions union-nav">${workerActions(r,u.available)}</div>`])));
 }else if(selected==='crear'){
  content=panel('Crear trabajador',u.available?note('Sindicato asignado: '+u.name)+
   form('union-worker',input('name','Nombre completo','text','','required maxlength="180"')+
    input('rut','RUT','text','','required maxlength="18"')+input('email','Correo','email','','required maxlength="150"')+
    input('phone','Teléfono','tel','','required maxlength="30"')+
    select('role','Calidad',u.allow_dependents?[['titular','Titular'],['carga','Carga familiar']]:[['titular','Titular']]),
    'Crear e invitar'):note('La creación de trabajadores requiere un convenio activo y vigente.'));
 }else if(selected==='cuenta'){
  content=panel('Configuración de cuenta',note(u.contact_name+' · '+u.contact_email)+
   form('union-password',input('current','Contraseña actual','password','','required maxlength="128" autocomplete="current-password"')+
    input('password','Nueva contraseña','password','','required maxlength="128" autocomplete="new-password"'),'Actualizar contraseña'));
 }else{
  content=workflow('Cómo funciona el Panel del Sindicato',unionWorkflow)+panel('Resumen',`<p>Convenio: ${esc(unionStates[u.state])} · ${u.available?'Vigente':'Sin beneficios vigentes'}</p>
   <p>Vigencia: ${textDate(u.starts_on)} a ${textDate(u.ends_on)}</p>`+unionDocument(u))+
   `<div class="stats">${[['Activos',data.counts.active],['Inactivos',data.counts.inactive],['Afiliaciones pendientes',data.counts.pending],
    ['Recuperaciones pendientes',data.workers.filter(row=>row.recovery_requested_at).length]].map(([label,n])=>
    `<article class="stat"><div>${label}</div><strong>${esc(n)}</strong></article>`).join('')}</div>`;
 }
 screen.insertAdjacentHTML('beforeend',content);
 if(['resumen','trabajadores','accesos'].includes(selected))organizationQR.watchUnion(data,renderUnion);
}
async function renderUnionAdmin(){
 if(!has('change_union')){screen.innerHTML=head('Gestión de sindicatos')+note('Se requiere autorización administrativa.');return;}
 const organization=params.get('union');
 if(organization&&/^\d+$/.test(organization)){
  const data=await api('unions/'+organization+'/workers/');
  screen.innerHTML=head('Trabajadores del sindicato',data.union.name)+link('Volver a sindicatos','sindicatos.html')+
   table(['Trabajador','RUT','Calidad','Afiliación','Cuenta','Acciones'],data.workers.map(row=>[esc(row.display_name||row.name),esc(row.rut),esc(row.role),badge(unionStates[row.state]),esc(row.account_state),row.account_state==='Pendiente de activación'&&(row.state==='active'||!row.accepted_at)?btn('Invitar al titular','worker-reissue',row.id):'']));
  return;
 }
 const [unions,requests]=await Promise.all([api('unions/'),api('union/reviews/')]);
 unionAdminRows=unions;
 screen.innerHTML=head('Sindicatos','Organizaciones con cuenta de representante, firma y activación administrativa.')+
 '<div class="actions section-actions">'+btn('Registrar sindicato','union-new')+link('Ir a Convenios por código','convenios.html')+'</div>'+
 workflow('Cómo habilitar un sindicato',unionWorkflow)+
 unions.map(u=>panel(u.name,`<p>${esc(u.display_identifier||u.identifier)} · ${esc(unionStates[u.state])} · ${textDate(u.starts_on)} a ${textDate(u.ends_on)}</p>`+
  unionDocument(u)+`<div class="actions union-nav">`+link('Ver trabajadores','sindicatos.html?union='+u.id)+link('Códigos QR de atención','qr_organizacion.html?organizacion='+u.agreement_id)+btn('Editar datos institucionales','union-edit',u.id)+btn('Asociar PDF','union-upload',u.id)+btn('Reemitir invitación del representante','union-invite',u.id)+
  (u.state==='active'?btn('Suspender sindicato','union-suspend',u.id):u.document?.signed_at?btn('Activar sindicato','union-activate',u.id):'')+'</div>')).join('')+
 '<div id="validaciones">'+panel('Vinculaciones y recuperaciones pendientes',table(['Organización','Trabajador','RUT','Acciones'],requests.map(r=>[
  esc(r.organization),esc(r.display_name||r.name),esc(r.rut),(r.account_state==='Pendiente de activación'?btn('Invitar al titular','worker-reissue',r.id):r.state==='pending'&&r.accepted_at?btn('Verificar y vincular','worker-review',r.id):'')+
  (r.recovery_requested_at?btn('Preparar recuperación','worker-reset',r.id):'')])))+'</div>';
 if(params.get('vista')==='validaciones')screen.querySelector('#validaciones').scrollIntoView({block:'start'});
}
function showUnionForm(){
 dialog('Registrar sindicato',form('union-new',input('name','Nombre del sindicato')+
  input('identifier','Identificador único','text','','required maxlength="40" pattern="[A-Za-z0-9_-]+"')+
  area('institutional_details','Datos institucionales')+input('contact_name','Nombre del representante')+
  input('contact_email','Correo institucional','email')+input('starts_on','Inicio de vigencia','date')+
  input('ends_on','Término de vigencia','date')+check('allow_dependents','El convenio admite cargas familiares.'),'Registrar e invitar'));
}
function showPickupValidation(){
 if(!has('add_receipt')||!has('view_order')){screen.innerHTML=head('Validar retiro de lentes')+note('Se requiere acceso de vendedor.');return;}
 screen.innerHTML=head('Validar retiro de lentes','Ingresa el código presentado y verifica la identidad o autorización de quien retira.')+
 panel('Código de retiro',form('pickup-validate',input('code','Código de 24 caracteres','text','','required maxlength="24" autocomplete="off" autocapitalize="characters"')+
 '','Buscar orden'));
}

async function render(){
 try{
 const publicPages=['index','catalogo','formulario_remoto','producto','carrito','portal_convenios','registro','privacidad','invitacion','registro_trabajador','consulta_convenio'];
 if(!publicPages.includes(page)&&!session.authenticated){loginForm({representative:['representante','sindicato'].includes(page)});return;}
 if(!publicPages.includes(page)&&!['consulta','recepcion','documentos','representante','sindicato','sindicatos','retiro','pagos','mis_beneficios','qr_organizacion'].includes(page)&&!session.permissions.some(p=>p.startsWith('gestion.view_'))){screen.innerHTML=head('Acceso restringido')+link('Ir a mis pedidos','consulta.html');return;}
 if(page==='index')await renderStorefront();
 else if(page==='registro')await renderRegistration();
 else if(page==='registro_trabajador'){
  if(params.has('qr'))await organizationQR.publicPage('worker');
  else await renderManualWorker();
 }
 else if(page==='consulta_convenio')await organizationQR.publicPage('inquiry');
 else if(page==='qr_organizacion')await organizationQR.managePage(params.get('organizacion'));
 else if(page==='privacidad')renderPrivacy();
 else if(page==='catalogo')await renderCatalog();
 else if(page==='producto')await renderProduct();
 else if(page==='carrito')await renderCart();
 else if(page==='portal_convenios')renderMembershipPortal();
 else if(page==='representante')await (session.union?renderUnion():renderRepresentative());
 else if(page==='sindicato')await renderUnion();
 else if(page==='sindicatos')await renderUnionAdmin();
 else if(page==='invitacion')renderInvitation();
 else if(page==='retiro')showPickupValidation();
 else if(page==='convenios')await renderAgreements();
 else if(page==='beneficios')await commercial.benefitsPage();
 else if(page==='mis_beneficios')await commercial.benefitsPage(true);
 else if(page==='pagos'){
  if(!has('view_transferpayment')&&!session.client_active)screen.innerHTML=head('Mis pagos')+accountStatus();
  else await commercial.paymentsPage();
 }
 else if(page==='inventario')await commercial.inventoryPage();
 else if(page==='formulario_remoto')await requestForm();
 else if(page==='consulta'){
 await renderCustomerOrders();
 }
 else if(page==='dashboard'){
 await renderStaffSummary();
 }
 else if(page==='detalle_cliente'){
 const c=await api('clients/'+params.get('cliente')+'/');
 const links=link('Clientes','clientes.html')+(has('view_inquiry')?
  link('Ver reservas del cliente','solicitudes.html?vista=agenda&period=all&client='+c.id):'');
 screen.innerHTML=head(c.name,c.rut)+panel('Ficha de cliente',
  `<p>${esc(c.phone)} · ${esc(c.email)}</p><p>${esc(c.category)} · Contacto posventa: ${c.consent?'Autorizado':'No autorizado'}</p><p>Estado: ${c.active?'Activo':'Inactivo'}</p>`+
  actions((has('change_client')?btn('Editar ficha','client-edit',c.id).replace('soft compact','primary'):'')+links,'section-actions'));
  if(c.active&&has('add_request'))screen.innerHTML+=panel('Atención particular',btn('Registrar atención presencial particular','particular-visit',c.id));
  if(c.active&&has('view_agreement')){
   const a=await api('clients/'+c.id+'/agreement/');
   if(a.available&&a.verified)screen.innerHTML+=panel('Atención por convenio',note(a.agreement+' · '+(a.role==='carga'?'Carga familiar validada':'Titular validado'))+
    (has('add_request')?btn('Registrar atención presencial por convenio','agreement-visit',c.id):''));
  }
 }
 else if(page==='recepcion'&&params.get('pedido'))await delivery();
 else if(endpoints[page])await modulePage();
 else screen.innerHTML=head('Módulo no disponible');
 }catch(e){error(e);}finally{document.documentElement.dataset.amaruReady='true';}
}
function accountStatus(){return note('Tu cuenta aún no tiene una ficha habilitada para comprar. Contacta con Ópticas Amaru para revisar el acceso.')+
 link('Contactar con Ópticas Amaru','formulario_remoto.html?tipo=contacto');}

async function renderProfile(){
 const workLinks=workAccountLinks();
 const profile=head('Mi perfil',session.display_name)+
  (session.role_label?'<p>'+esc(accountRoleName())+'</p>':'')+
  link('Cambiar contraseña','/mi-cuenta/contrasena/');
 if(workLinks.length){
  // El perfil de trabajo ofrece sus accesos aunque la cuenta no tenga ficha de compra.
  screen.innerHTML=profile+panel('Accesos de tu cuenta','<div class="actions">'+workLinks.join('')+'</div>');
  return;
 }
 screen.innerHTML=profile+(session.client_active?await renderMyAccount():accountStatus());
 if(location.hash==='#mis-cotizaciones')screen.querySelector('#mis-cotizaciones')?.scrollIntoView();
}

async function renderCustomerOrders(){
 if(params.get('vista')==='perfil')return renderProfile();
 const data=await list('orders/');
 screen.innerHTML=head('Mis pedidos')+ordersTable(data.results,true)+(data.count?pages(data):'');
 if(session.client_active&&!has('view_order'))screen.insertAdjacentHTML('beforeend',await commercial.myPayments()+await renderMyAccount());
}
const categories=[['armazon','Armazones'],['sol','Lentes de sol'],['seguridad','Lentes de seguridad'],['cristal','Cristales'],['repuesto','Accesorios y repuestos']];
const storeImage=(name)=>'/static/interfaz/img/foto-'+name+'.webp';
const opticalCategories=[
 ['armazon','Armazones','opticos'],['sol','Lentes de sol','sol'],['seguridad','Lentes de seguridad','seguridad'],
 ['repuesto','Accesorios','accesorios']
];
function catalogPrice(product){
 if(product.reference_price==null)return '<p class="store-price">Sin precio registrado</p>';
 const discount=product.catalog_price!=null&&Number(product.catalog_price)<Number(product.reference_price);
 return '<p class="store-price">'+(discount?'<del>'+currency(product.reference_price)+'</del> ':'')+
  '<strong>'+currency(discount?product.catalog_price:product.reference_price)+'</strong></p>'+
  (discount?'<p class="store-benefit">'+esc(product.catalog_benefit)+' · Precio referencial con beneficio</p>':'');
}
function catalogCard(product, featured=false){
 const category=opticalCategories.find(([value])=>value===product.category);
 const image=guard.resource(product.image_url)||storeImage(category?.[2]||'opticos');
 const details='producto.html?id='+product.id;
 const availability=stockLabel(product),title=productTitle(product);
 return `<article class="store-product"><a class="store-product-media" href="${details}" aria-label="Ver ${esc(title)}">
  <img width="440" height="440" loading="lazy" decoding="async" src="${esc(image)}" alt="${esc(product.image_url?title:'Imagen ilustrativa de la categoría')}">
  ${product.image_url?'':'<small>Imagen ilustrativa</small>'}</a><div class="store-product-content">
  <p class="store-product-category">${esc([product.display_sku||product.sku,product.brand_name,product.model_name].filter(Boolean).join(' · '))}</p>
  <h3><a href="${details}">${esc(title)}</a></h3>${catalogPrice(product)}
  <div class="store-tags"><span class="store-tag ${product.availability==='out'?'store-tag-muted':''}">${availability}</span>${product.requires_prescription&&!session.academic_checkout_without_prescription?'<span class="store-tag store-tag-muted">Requiere receta</span>':''}</div>
  <div class="actions">${link('Ver detalles',details)}${!featured?(product.availability==='available'?link('Agregar al carrito',details+'#seleccion'):'<button class="button soft" type="button" disabled>Agregar al carrito</button>'):''}</div></div></article>`;
}
function securityModelLabel(value){return value==='DEMO Seguridad'?'Seguridad':value==='DEMO Full Face'?'Clip Full Face':value;}
function productSummary(fields){
 return Object.entries(fields).map(([key,value])=>{
  if(key==='security_model')return securityModelLabel(value);
  if(key==='frame'&&value==='Accesorio ficticio')return 'Accesorio';
  return value;
 }).join(' · ');
}
function productTitle(product){
 return product?.name||'Producto no disponible';
}
function stockLabel(product){return {available:'Disponible',out:'Agotado'}[product.availability]||'Consultar en la óptica';}
async function renderStorefront(){
 screen.classList.add('storefront');
 screen.innerHTML=`<section class="store-hero"><div class="store-hero-copy">
  <img class="store-hero-logo" src="/static/interfaz/img/logo-amaru-oficial.png" width="212" height="109" alt="Óptica Amaru">
  <h1>Lentes para<br>cada día.</h1><p>Encuentra tu próximo armazón, revisa tus beneficios y agenda atención con Ópticas Amaru.</p>
  <div class="actions"><a class="button primary" href="catalogo.html">Explorar catálogo</a>${link('Solicitar atención','formulario_remoto.html')}</div>
  </div><figure><img src="${storeImage('hero')}" width="510" height="510" fetchpriority="high" alt="Armazón óptico"><figcaption>Imagen ilustrativa</figcaption></figure></section>
  <section class="store-section" aria-labelledby="store-categories"><div class="store-section-heading"><h2 id="store-categories">Encuentra lo que buscas</h2></div>
  <div class="store-categories">${opticalCategories.map(([value,label,photo])=>`<a href="catalogo.html?category=${value}"><img src="${storeImage(photo)}" loading="lazy" decoding="async" width="440" height="440" alt=""><span>${label} <b aria-hidden="true">↗</b></span></a>`).join('')}</div>
  <p class="store-caption">Fotografías ilustrativas de categorías.</p></section>
  <div data-store-featured></div>
  <section class="store-agreements"><div><h2>Convenios para tu organización</h2><p>Revisa tu afiliación y las condiciones vigentes para titulares y cargas familiares.</p></div>
  <div class="actions">${link('Consultar convenios','portal_convenios.html')}${session.mining?link('Ver lentes mineros','catalogo.html?scope=mining'):''}</div></section>
  <footer class="store-footer"><div><strong>Ópticas Amaru</strong><p>Catálogo y atención en línea</p></div><a href="/static/interfaz/img/creditos-fotograficos.txt">Créditos de fotografías</a></footer>`;
 const featured=screen.querySelector('[data-store-featured]');
 try{
  const data=await api('products/?featured=1');
  if(!data.results.length)return;
  featured.innerHTML=`<section class="store-section" aria-labelledby="store-featured"><div class="store-section-heading">
   <h2 id="store-featured">Productos destacados</h2><div class="actions"><button class="button soft" type="button" data-store-slide="-1" aria-label="Productos anteriores">←</button>
   <button class="button soft" type="button" data-store-slide="1" aria-label="Productos siguientes">→</button></div></div>
   <div class="store-slider" tabindex="0" role="region" aria-label="Productos destacados">${data.results.map(p=>catalogCard(p,true)).join('')}</div></section>`;
  const track=featured.querySelector('.store-slider');
  function slide(direction){
   const card=track.querySelector('.store-product');
   const step=card.getBoundingClientRect().width+parseFloat(getComputedStyle(track).columnGap);
   track.scrollBy({left:direction*step,behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'});
  }
  featured.querySelectorAll('[data-store-slide]').forEach(button=>button.addEventListener('click',()=>slide(Number(button.dataset.storeSlide))));
  track.addEventListener('keydown',e=>{
   if(e.target!==track||!['ArrowLeft','ArrowRight'].includes(e.key))return;
   e.preventDefault();slide(e.key==='ArrowRight'?1:-1);
  });
 }catch{featured.innerHTML=panel('Catálogo',link('Consultar productos','catalogo.html'));}
}
async function renderCatalog(){
 const manage=document.body.dataset.experience==='staff'&&params.get('gestion')==='1'&&has('view_product');
 const mining=params.get('scope')==='mining'&&!manage;
 const query=new URLSearchParams([...params].filter(([key])=>['q','category','scope','stock_category'].includes(key)));
 const data=await list((manage?'catalog-management/':'products/')+'?'+query);
 const view=manage?'?gestion=1':mining?'?scope=mining':'';
 const filters=form('catalog-filter',input('q','Buscar por nombre o código','search',params.get('q')||'','')+
   select('category','Categoría',[['','Todas'],...categories],params.get('category')||''),'Buscar')
   .replace('</div><p class="form-feedback"',link('Limpiar filtros','catalogo.html'+view)+'</div><p class="form-feedback"');
 const navigation=manage?link('Vista pública','catalogo.html'):has('view_product')?link('Administrar catálogo','catalogo.html?gestion=1'):'';
 const create=manage&&has('add_product')?btn('Nuevo producto','product-new'):'';
 const cards=data.results.map(p=>!manage?catalogCard(p):panel(p.name,
  `<img class="catalog-management-image" src="${esc(p.active&&p.image_url?guard.resource(p.image_url):'/static/interfaz/img/atencion_optica.svg')}" alt="${esc(p.name)}">
  <p>${esc(p.description)}</p><dl><dt>Categoría</dt><dd>${esc(p.stock_category_name||categories.find(([value])=>value===p.category)?.[1]||p.category)}</dd>
  <dt>Tipo, cristal y color</dt><dd>${esc([p.lens_type,p.crystal,p.color].filter(Boolean).join(' · ')||'Por definir')}</dd>
  <dt>Tratamientos</dt><dd>${esc(p.treatments||'Por definir')}</dd></dl>
  ${p.reference_price!==null?`<p>Precio de referencia: ${currency(p.reference_price)}</p>`:''}
  <p>${p.active?'Visible en el catálogo':'Producto desactivado'}</p>`+
  (manage?(has('change_product')?btn('Editar producto','product-edit',p.id):''):link('Ver producto','producto.html?id='+p.id)+link('Consultar','formulario_remoto.html?tipo=contacto'))));
 screen.innerHTML=head(manage?'Administración de catálogo':mining?'Catálogo de lentes mineros':'Catálogo')+
  actions(navigation+create+(!manage&&session.mining?link(mining?'Catálogo general':'Catálogo de lentes mineros',mining?'catalogo.html':'catalogo.html?scope=mining'):''),'catalog-actions')+
  '<div class="catalog-search">'+filters+'</div>'+
  `<div class="${manage?'cards catalog-management-grid':'store-catalog'}">${cards.join('')||note('No se encontraron productos.')}</div>`+pages(data);
}
async function productRequestForm(id){
 if(!session.authenticated){
  dialog('Solicitar producto',note('Inicia sesión con tu cuenta de cliente para registrar una solicitud de producto.')+link('Iniciar sesión','consulta.html')+link('Consultar sin cuenta','formulario_remoto.html?tipo=lentes'));
  return;
 }
 const [product,recipes]=await Promise.all([api('products/'+id+'/'),api('my-prescriptions/')]);
 dialog('Solicitar '+product.name,
  (product.requires_prescription?note('Este producto requiere una receta vigente. Puedes usar una guardada o cargar un archivo privado.'): '')+
  form('request-product',`<input name="product" type="hidden" value="${esc(id)}">`+
   select('prescription','Receta vigente',[['','Sin receta seleccionada'],...recipes.map(p=>[p.id,'Receta del '+p.issued_on])])+
   area('reason','Indica lo que necesitas')+check('contact_authorized','Autorizo el contacto para gestionar mi solicitud.'),'Enviar solicitud')+
  '<details><summary>Cargar receta</summary>'+form('own-prescription',`<input name="product" type="hidden" value="${esc(id)}">`+
   input('issued_on','Fecha de emisión','date')+input('file','Foto o PDF privado','file','','required accept=".png,.jpg,.jpeg,.pdf"'),'Cargar receta')+'</details>');
 document.querySelector('[data-form="request-product"]').dataset.key=crypto.randomUUID();
}
async function productForm(id){
 const [p,brands,models,dynamicCategories]=await Promise.all([id?api('catalog-management/'+id+'/'):Promise.resolve({}),api('brands/'),api('product-models/'),api('stock-categories/')]);
 dialog(id?'Editar producto':'Nuevo producto',form('product',
  `<input type="hidden" name="id" value="${esc(id||'')}">`+input('sku','Código del producto','text',p.display_sku||p.sku,id?'disabled':'required maxlength="60" placeholder="ARM-001"')+
  input('name','Nombre','text',p.name)+select('category','Categoría',categories,p.category)+area('description','Descripción',p.description)+
  input('variants','Variantes separadas por coma','text',(p.variants||[]).join(', '),'maxlength="1600"')+input('lens_type','Tipo de lente','text',p.lens_type,'')+input('crystal','Cristal','text',p.crystal,'')+
  input('treatments','Tratamientos','text',p.treatments,'')+input('color','Color','text',p.color,'')+
  select('brand','Marca',[['','Sin marca'],...brands.results.map(b=>[b.id,b.name])],p.brand)+
  select('model','Modelo',[['','Sin modelo'],...models.results.filter(m=>!p.brand||m.brand===p.brand).map(m=>[m.id,m.name])],p.model)+
  select('stock_category','Categoría de inventario',[['','Sin categoría'],...dynamicCategories.results.map(c=>[c.id,c.name])],p.stock_category)+
  input('material','Material','text',p.material,'maxlength="120"')+
  input('reference_price','Precio CLP','number',p.reference_price??'','min="0" step="1"')+
  input('image','Imagen JPG o PNG','file','','accept="image/jpeg,image/png"')+
  select('active','Visibilidad',[['true','Activo'],['false','Desactivado']],String(p.active??true))+
  select('mining_only','Catálogo',[['false','General'],['true','Exclusivo de lentes mineros']],String(p.mining_only??false))+
  select('requires_prescription','Receta para uso comercial',[['false','No exige receta'],['true','Exige receta vigente']],String(p.requires_prescription??false))));
}
function statusTag(label,state){
 return '<span class="status-tag status-tag--'+state+'">'+esc(label)+'</span>';
}
function workflow(title,steps){
 return '<details class="workflow" open><summary>'+esc(title)+'</summary><ol>'+
  steps.map(([label,description])=>'<li><strong>'+esc(label)+'</strong><p>'+esc(description)+'</p></li>').join('')+
  '</ol></details>';
}
const unionWorkflow=[
 ['Invitación','Administración registra el sindicato y entrega al representante una invitación individual.'],
 ['Revisión y firma','El representante abre el PDF y acepta la versión correspondiente.'],
 ['Activación','Administración revisa la firma y habilita el sindicato.'],
 ['Ingreso al panel','El representante usa la cuenta activada por invitación.'],
 ['Alta de trabajadores','El representante crea o invita a cada trabajador desde su panel.'],
 ['Vinculaciones','El representante revisa los accesos de su organización y desactiva los que correspondan.'],
 ['Seguimiento','Consulta el estado de cada trabajador para saber si falta una acción.'],
];
function agreementStatus(a){
 if(!a.active)return statusTag('Inactivo','inactive');
 if(a.available)return statusTag('Vigente','active');
 const today=new Intl.DateTimeFormat('sv-SE',{timeZone:'America/Santiago'}).format(new Date());
 return a.ends_on&&a.ends_on<today?statusTag('Vencido','inactive'):statusTag('Pendiente','pending');
}
async function renderAgreements(){
 const result=await list('agreements/?tipo=tradicional');
 const management=has('change_agreement');
 const reviewLink=has('view_inquiry')?link('Revisar pendientes','solicitudes.html?verification=pendiente'):'';
 const rows=result.results.map(a=>{
  const base='qr_organizacion.html?organizacion='+a.id;
  let actions=link('Trabajadores registrados',base+'&vista=trabajadores#organization-workers');
  if(has('view_agreementbenefit'))actions+=link('Beneficios','beneficios.html?agreement='+a.id);
  let secondary=link('Códigos QR de atención',base);
  if(management){
   secondary+=btn('Editar convenio','agreement-edit',a.id)+btn(a.code?'Administrar código':'Generar código','agreement-code',a.id);
   if(a.code_available&&a.code)secondary+=btn('Copiar código','qr-copy',a.code);
   if(a.active)secondary+=btn('Desactivar convenio','agreement-disable',a.id);
  }
  const code=a.code_available?'Código disponible':a.code_enabled?'Código no disponible':'Código desactivado o revocado';
  return [esc(a.name),esc(a.code||(management?'Sin código':'—'))+'<br><small>'+esc(code)+'</small>',
   esc([a.starts_on,a.ends_on].filter(Boolean).join(' a ')||'Sin fechas definidas'),agreementStatus(a),'<div class="actions">'+actions+
    '</div><details class="agreement-actions"><summary>Más acciones</summary><div class="actions">'+secondary+'</div></details>'];
 });
 screen.innerHTML=head('Convenios','Organizaciones que reciben un código y solicitan validaciones individuales.')+
  '<div class="actions section-actions">'+(has('add_agreement')?btn('Nuevo convenio','agreement-new'):'')+reviewLink+
  (has('change_union')?link('Ir a Sindicatos','sindicatos.html'):'')+'</div>'+
  workflow('Cómo gestionar un convenio por código',[
   ['Crear organización','Registra el nombre y la vigencia. El correo de contacto es opcional.'],
   ['Generar código','Al guardar, se asigna un código único. Si falta o debe cambiarse, usa Administrar código.'],
   ['Compartir código','Copia el código o abre el QR para descargarlo o imprimirlo. Entrégalo por el canal acordado.'],
   ['Registro del trabajador','La persona ingresa el código en Convenios y completa su solicitud.'],
   ['Validar pertenencia','Abre Revisar pendientes y aprueba o rechaza con una verificación autorizada.'],
   ['Activar beneficios','Una vinculación aprobada y vigente habilita los beneficios confirmados del convenio.'],
  ])+panel('Convenios por código',rows.length?table(['Organización','Código de registro','Vigencia','Estado','Acciones'],rows):note('Aún no hay convenios por código.'))+pages(result);
}

async function agreementCodeDialog(id, historyPage=1){
 const [agreement, history]=await Promise.all([
  api('agreements/'+id+'/'),
  api('agreements/'+id+'/code-history/?page='+historyPage),
 ]);
 const actions=[['rotate',agreement.code?'Regenerar código':'Generar código']];
 if(agreement.code)actions.push([agreement.code_enabled?'disable':'enable',agreement.code_enabled?'Desactivar temporalmente':'Volver a habilitar'],['revoke','Revocar código']);
 dialog('Código de convenio',note(esc(agreement.name))+
  form('agreement-code','<input type="hidden" name="id" value="'+esc(id)+'">'+select('operation','Acción',actions)+
  check('confirmed','Confirmo el cambio. Regenerar o revocar invalida el QR anterior.'),'Aplicar cambio')+
  panel('Bitácora del código',table(['Fecha','Movimiento'],history.results.map(event=>[esc(date(event.at)),esc(event.action_display||event.action)]))+
  (history.previous?btn('← Anterior','agreement-code-history',id+':'+(historyPage-1)):'')+
  (history.next?btn('Siguiente →','agreement-code-history',id+':'+(historyPage+1)):'')+
  (has('view_inquiry')?link('Ver solicitudes del convenio','solicitudes.html?verification=all&agreement='+id):'')));
}

async function showAgreementQR(id){
 const data=await api('agreements/'+id+'/qr/');
 const image=guard.resource('/api/agreements/'+encodeURIComponent(id)+'/qr/?image=png');
 dialog('QR de convenio','<div class="attention-qr"><img alt="Código QR del convenio" src="'+esc(image)+'">'+
  '<p class="qr-url">'+esc(data.url)+'</p><div class="actions">'+btn('Copiar enlace','qr-copy',data.url)+
  '<a class="button soft" href="'+esc(image)+'" download="convenio-amaru.png">Descargar QR</a>'+
  btn('Imprimir QR','agreement-print')+'</div></div>');
}

async function agreementForm(id){
 const a=id?await api('agreements/'+id+'/'):{};
 dialog(id?'Editar convenio':'Nuevo convenio',form('agreement',
  `<input name="id" type="hidden" value="${esc(id||'')}">`+input('name','Organización','text',a.name)+
  input('starts_on','Inicio','date',a.starts_on,'')+input('ends_on','Término','date',a.ends_on,'')+
  input('contact_name','Responsable','text',a.contact_name,'')+input('contact_email','Correo de contacto (opcional)','email',a.contact_email,'')+
  select('allow_dependents','Cargas familiares',[['false','No admitidas'],['true','Admitidas']],String(a.allow_dependents??false))+
  select('active','Estado',[['true','Activo'],['false','Inactivo']],String(a.active??true))));
}
function renderMembershipPortal(){
 screen.innerHTML=head('Convenios','Registro para titulares y cargas familiares.')+
  panel('Solicita tu validación',note('Utiliza el código que te entregó tu organización o abre su enlace escaneando el QR con la cámara del teléfono. La óptica revisará la pertenencia.')+
   form('membership-start',input('code','Código de organización','text','','required maxlength="24"'),'Continuar al registro')+
   link('Acceso de representantes','representante.html'))+
  '<div class="membership-status-panel">'+panel('Consulta tu estado',form('membership-status',input('reference','Referencia privada recibida al enviar','text','','required maxlength="36"'),'Consultar estado'))+'</div>';
}
async function renderManualWorker(){
 const code=params.get('convenio')||'';
 let details=null;
 if(code)try{details=await api('membership/validate-code/',{method:'POST',body:{code}});}catch(e){if(e.status!==400)throw e;}
 const signup=await api('register/');
 screen.innerHTML=head('Registro de trabajador por convenio',details?.organization||'')+
  panel('Datos del trabajador',form('manual-worker',input('name','Nombre completo')+
   input('rut','RUT','text','','required maxlength="18"')+input('email','Correo electrónico','email')+input('phone','Teléfono','tel')+
   input('code','Código de convenio','text',details?code:'','required maxlength="24"')+
   select('role','Calidad',details&&!details.allow_dependents?[['titular','Titular']]:[['titular','Titular'],['carga','Carga familiar']])+
   '<label class="check wide"><input type="checkbox" name="privacy" required><span>Acepto la <a href="privacidad.html" target="_blank" rel="noopener">política de privacidad</a>.</span></label>'+
   hidden('privacy_version',signup.privacy_version),'Enviar registro'))+note('Ópticas Amaru verificará tu pertenencia antes de habilitar los beneficios.');
 const worker=screen.querySelector('[data-form=manual-worker]');worker.dataset.key=crypto.randomUUID();
 if(code&&!details)worker.querySelector('.form-feedback').textContent='Ingresa un código de convenio válido.';
}
async function renderRepresentative(){
 if(!session.representative){screen.innerHTML=head('Acceso de representantes')+note('Esta cuenta no está autorizada para revisar un convenio.');return;}
 const data=await api('membership/queue/');
 screen.innerHTML=head('Validación de pertenencia',data.organization)+
  '<div class="actions union-nav">'+link('Trabajadores registrados','qr_organizacion.html?organizacion='+data.organization_id+'&vista=trabajadores#organization-workers')+link('Códigos QR de atención','qr_organizacion.html?organizacion='+data.organization_id)+'</div>'+
  panel('Solicitudes de tu organización',table(
  ['Nombre','RUT','Calidad','Afiliación','Cuenta','Acción'],data.requests.map(r=>[esc(r.name),esc(r.rut),esc(r.role),badge(r.state),esc(r.account_state),r.state==='pendiente'?btn('Revisar','representative-review',r.id):r.can_invite?btn('Activar cuenta / Invitar','agreement-worker-invite',r.agreement_id+':'+r.id):''])));
}
function readCart(){
 try{
  const saved=JSON.parse(sessionStorage.getItem('amaru-cart')||'[]');
  return Array.isArray(saved)?saved.filter(x=>Number.isSafeInteger(x.product)&&x.product>0&&Number.isInteger(x.quantity)&&x.quantity>=1&&x.quantity<=99&&typeof x.variant==='string').slice(0,20):[];
 }catch{return [];}
}
function saveCart(items){sessionStorage.setItem('amaru-cart',JSON.stringify(items));updateCartCount();}
async function renderProduct(){
 const id=params.get('id')||'';
 if(!/^\d+$/.test(id))throw new Error('Selecciona un producto del catálogo.');
 const p=await api('products/'+id+'/');
 const illustrative=opticalCategories.find(([category])=>category===p.category)?.[2]||'opticos';
 let options=new Map((p.variant_options||[]).map(item=>[item.label,item]));
 const variants=[...options].map(([label,option])=>[label,(label||'Modelo único')+
  (option.available_quantity>0?'':' · Agotado')]);
 const selected=[...options.values()];
 const variantLabel=selected.length&&selected.every(item=>item?.color&&!item.size)?'Color':selected.length&&selected.every(item=>item?.size&&!item.color)?'Tamaño':'Opción';
 const detailRows=[['Código',p.display_sku||p.sku],['Marca',p.brand_name],['Modelo',p.model_name],['Material',p.material],
  ['Categoría',p.stock_category_name||categories.find(([value])=>value===p.category)?.[1]],['Color',p.color],
  ['Tipo de lente',p.lens_type],['Tipo de cristal',p.crystal],['Tratamientos',p.treatments],
  ['Receta',p.requires_prescription?(session.academic_checkout_without_prescription?'Opcional para esta compra':'Requerida'):'']];
 screen.innerHTML='<nav class="product-breadcrumb" aria-label="Ubicación"><a href="catalogo.html'+(p.mining_only?'?scope=mining':'')+'">Catálogo</a></nav>'+head(productTitle(p))+
  '<section class="product-detail-grid"><figure><img class="catalog-detail-image" data-detail-photo width="440" height="440" alt=""><figcaption data-photo-caption></figcaption></figure><div>'+
  (p.description?'<p>'+esc(p.description)+'</p>':'')+catalogPrice(p)+'<dl class="product-specifications">'+
  detailRows.filter(([,value])=>value).map(([label,value])=>`<div><dt>${label}</dt><dd>${esc(value)}</dd></div>`).join('')+
  '<div><dt>Disponibilidad</dt><dd data-product-availability></dd></div><div data-option-size hidden><dt>Tamaño</dt><dd></dd></div></dl>'+
  '<div id="seleccion">'+form('cart-add',`<input name="product" type="hidden" value="${p.id}">`+
   select('variant',variantLabel,variants,p.available_variants?.[0]??variants[0]?.[0])+
   input('quantity','Cantidad','number',1,'required min="1" step="1"')+
   '<p class="wide stock-message" data-product-stock role="status"></p>','Agregar al carrito')+'</div></div></section>';
 const orderForm=screen.querySelector('[data-form=cart-add]');
 const choice=orderForm.elements.variant;
 // La disponibilidad mostrada se calcula por variante y descuenta lo que ya está en la cesta.
 const updateStock=()=>{
  const total=options.get(choice.value)?.available_quantity||0;
  screen.querySelector('[data-product-availability]').textContent=total?'Disponible':'Agotado';
  const already=readCart().find(item=>item.product===p.id&&item.variant===choice.value)?.quantity||0;
  const remaining=Math.max(0,Math.min(total,99)-already);
  const quantity=orderForm.elements.quantity;
  quantity.max=Math.max(1,remaining);
  quantity.disabled=remaining===0;
  if(remaining&&quantity.valueAsNumber>remaining)quantity.value=remaining;
  orderForm.querySelector('[type=submit]').disabled=remaining===0||orderForm.dataset.busy==='1';
  orderForm.querySelector('[data-product-stock]').textContent=total===0?'Agotado. No hay unidades disponibles.':
   remaining===0?'Ya tienes en el carrito el máximo de unidades para esta variante.':
   'Solo hay '+total+' unidades disponibles.'+(already?' En tu carrito: '+already+'.':'');
 };
 orderForm.updateStock=updateStock;
 orderForm.refreshStock=async()=>{
  const current=await api('products/'+p.id+'/');
  options=new Map(current.variant_options.map(option=>[option.label,option]));
  for(const option of choice.options)option.textContent=(option.value||'Modelo único')+
   (options.get(option.value)?.available_quantity>0?'':' · Agotado');
 };
 const updatePhoto=()=>{
  const option=options.get(choice?.value);
  const productPhotoMatches=variants.length<=1||option?.color&&option.color===p.color;
  const url=option?.image_url||(productPhotoMatches?p.image_url:null);
  const image=screen.querySelector('[data-detail-photo]');
  image.src=guard.resource(url)||storeImage(illustrative);
  image.alt=url?[p.name,option?.color].filter(Boolean).join(' · '):'Imagen ilustrativa';
  screen.querySelector('[data-photo-caption]').textContent=url?'':'Imagen ilustrativa';
  const size=screen.querySelector('[data-option-size]');size.hidden=!option?.size;size.querySelector('dd').textContent=option?.size||'';
 };
 choice.addEventListener('change',()=>{updatePhoto();updateStock();});updatePhoto();updateStock();
}
async function checkoutKey(payload){
 const raw=new TextEncoder().encode(JSON.stringify(payload));
 const digest=await crypto.subtle.digest('SHA-256',raw);
 const fingerprint=Array.from(new Uint8Array(digest),x=>x.toString(16).padStart(2,'0')).join('');
 const signature=session.client_id+':'+fingerprint;
 let previous;try{previous=JSON.parse(sessionStorage.getItem('amaru-checkout-attempt')||'null');}catch{}
 if(previous?.signature===signature)return previous.key;
 const key=crypto.randomUUID();sessionStorage.setItem('amaru-checkout-attempt',JSON.stringify({signature,key}));return key;
}
async function renderCart(){
 const version=++cartRenderVersion;
 if(params.get('pago')){if(!session.authenticated){loginForm();return;}if(!session.client_active&&!has('view_transferpayment')){screen.innerHTML=head('Mis pagos')+accountStatus();return;}await commercial.checkoutPage(params.get('pago'));return;}
 if(params.get('solicitud')){
  if(!session.authenticated){loginForm();return;}
  const r=await api('purchases/'+encodeURIComponent(params.get('solicitud'))+'/');
  if(r.payment){location.replace('carrito.html?pago='+r.payment);return;}
  screen.innerHTML=head('Revisión previa al pago')+commercial.checkoutSteps(1)+
   note('Recibimos tu solicitud de cotización. Puedes consultar su estado aquí o en Mis pedidos.')+
   note('Referencia: '+r.reference+' · Estado: '+r.state)+panel('Productos',table(['Producto','Variante','Cantidad'],r.items.map(i=>[esc(commercial.itemLabel(i.product_name)),esc(i.variant||'Modelo único'),i.quantity])))+
   btn('Comprobar si el pago está disponible','reload')+link('Mis pedidos','consulta.html')+link('Volver al carrito','carrito.html');return;
 }
 const items=readCart();
 screen.innerHTML=head('Mi carrito')+commercial.checkoutSteps(1);
 const continueShopping=link('Seguir explorando','catalogo.html');
 if(!items.length){screen.innerHTML+='<section class="empty empty-cart"><p>Tu carrito está vacío</p><div class="actions">'+continueShopping+
  (session.client_active?link('Retomar mis pagos','pagos.html'):'')+'</div></section>';return;}
 const ids=[...new Set(items.map(i=>i.product))];
 const {results}=await api('products/?ids='+ids.join(','));
 if(version!==cartRenderVersion)return;
 const products=new Map(results.map(p=>[p.id,p]));
 const invalid=items.some(i=>!products.get(i.product)?.variant_options?.some(option=>option.label===i.variant));
 const oversubscribed=items.some(i=>i.quantity>(products.get(i.product)?.variant_options?.find(option=>option.label===i.variant)?.available_quantity||0));
 const rows=items.map((i,index)=>{
  const p=products.get(i.product),price=p?.reference_price;
  const option=p?.variant_options?.find(option=>option.label===i.variant);
  const photo=option?.image_url||p?.image_url;
  const units=option?.available_quantity||0;
  const stockNote=units===0?'Agotado':i.quantity>units?'Solo hay '+units+' unidades disponibles.':'';
  const quantityField=`<input aria-label="Cantidad de ${esc(p?.name||'producto')}" type="number" min="1"
   max="${Math.max(1,Math.min(units,99))}" value="${i.quantity}" data-cart-index="${index}" ${units?'':'disabled'}>
   <small class="cart-stock-note" data-cart-feedback role="status">${esc(stockNote)}</small>`;
  return ['<div class="cart-product">'+(photo?'<img src="'+esc(guard.resource(photo))+'" alt="">':'')+'<div>'+esc(productTitle(p))+'<br><small>'+esc([...new Set([i.variant,p?.lens_type,p?.crystal,p?.color,p?.treatments].filter(Boolean))].join(' · '))+'</small></div></div>',
   quantityField,
   price==null?'Sin precio':currency(price),price==null?'—':currency(price*i.quantity),btn('Quitar','cart-remove',index)];
 });
 screen.innerHTML+=panel('Productos seleccionados',table(['Producto y características','Cantidad','Precio unitario','Subtotal','Acción'],rows));
 const quantity=items.reduce((total,item)=>total+item.quantity,0);
 const totalKnown=!invalid&&items.every(item=>products.get(item.product).reference_price!=null);
 const subtotal=totalKnown?items.reduce((total,item)=>total+Number(products.get(item.product).reference_price)*item.quantity,0):null;
 const fallbackTotals=panel('Resumen de compra',cartTotals(quantity,subtotal,subtotal,0));
 if(invalid){screen.innerHTML+=fallbackTotals+note('Quita o reemplaza los productos y variantes que ya no están disponibles.');return;}
 if(oversubscribed&&!session.authenticated){
  screen.innerHTML+=fallbackTotals+note('Ajusta las cantidades o quita los productos agotados.')+btn('Actualizar carrito','cart-refresh');return;
 }
 if(!session.authenticated){screen.innerHTML+=fallbackTotals+panel('Identificación',note('Inicia sesión con tu cuenta de cliente para continuar al pago.')+loginFields()+registrationLink);return;}
 if(!session.client_active){screen.innerHTML+=fallbackTotals+accountStatus();return;}

 const [profile,checked]=await Promise.all([api('checkout/'),
  api('checkout-preview/',{method:'POST',body:{items}}).then(pricing=>({pricing})).catch(error=>({priceError:error.message}))]);
 const {pricing,priceError}=checked;
 if(version!==cartRenderVersion)return;
 const ready=pricing?.can_pay===true;
 const needsRecipe=pricing?.recipe_review===true;
 const canQuote=pricing&&!pricing.blockers.length&&!ready;
 const recipes=needsRecipe&&canQuote?await api('my-prescriptions/'):null;
 if(version!==cartRenderVersion)return;
 const issues=[...(pricing?.blockers||[]),...(pricing?.review||[])];
 if(pricing?.amount!=null&&Number(pricing.amount)===0)issues.push('El total es $0. Esta selección no requiere transferencia.');
 const feedback=priceError?note(priceError):issues.length?
  '<div class="notice"><ul>'+issues.map(issue=>'<li>'+esc(issue)+'</li>').join('')+'</ul></div>'+
  (pricing?.blockers?.length?btn('Actualizar carrito','cart-refresh'):''):'';
 const authorizesContact='<p class="checkout-consent wide">'+
  (ready?'Al continuar, confirmas el total y autorizas el contacto para gestionar la compra.':'Al solicitar una cotización, autorizas el contacto para gestionarla.')+'</p>';
 const submit=ready?form('checkout',authorizesContact,'Continuar al pago'):canQuote?
  form('checkout',(needsRecipe?select('prescription','Receta para revisión',[['','Selecciona una receta vigente'],...recipes.map(r=>[r.id,'Receta del '+r.issued_on])]):'')+
   authorizesContact,'Solicitar cotización'):'';
 const upload=needsRecipe&&canQuote?'<details><summary>Adjuntar receta privada</summary>'+
  form('cart-recipe',input('issued_on','Fecha de emisión','date')+
  input('file','JPG, PNG o PDF','file','','required accept=".jpg,.jpeg,.png,.pdf"'),'Guardar receta')+'</details>':'';
 screen.innerHTML+=panel('Resumen de compra',
  '<p class="checkout-customer"><strong>'+esc(profile.name)+'</strong>'+[profile.phone,profile.email].filter(Boolean).map(value=>' · '+esc(value)).join('')+'</p>'+
  (pricing?.benefit?.name&&profile.agreement?'<p class="checkout-agreement">'+esc(profile.agreement)+'</p>':'')+
  cartTotals(quantity,pricing?.original??subtotal,pricing?.amount??null,pricing?.discount??null,pricing?.benefit?.name)+feedback+submit+upload);
 const checkout=screen.querySelector('[data-form=checkout]');
 if(checkout){
  checkout.dataset.expected=pricing?.amount||'';
  checkout.dataset.direct=ready?'1':'0';
  if(needsRecipe&&checkout.elements.prescription)checkout.elements.prescription.required=true;
 }
}
function cartTotals(quantity,subtotal,total,discount,benefit){
 return '<dl class="checkout-totals"><dt>Unidades</dt><dd>'+quantity+'</dd><dt>Subtotal</dt><dd>'+
  (subtotal===null?'—':currency(subtotal))+'</dd><dt>Descuento</dt><dd>'+esc(benefit?benefit+' · ':'')+
  (discount==null?'—':currency(discount))+'</dd><dt>Total en CLP</dt><dd><strong>'+
  (total===null?'—':currency(total))+'</strong></dd></dl>';
}
async function purchaseDetail(id){
 const purchase=await api('purchases/'+id+'/');
 const rows=purchase.items.map(i=>[esc(commercial.itemLabel(i.product_name)),esc(i.variant||'Modelo único'),esc(i.quantity),i.unit_price==null?'Por cotizar':currency(i.unit_price)]);
 let actions='';
 if(purchase.quote&&has('view_quote'))actions=btn('Abrir cotización','quote-detail',purchase.quote);
 else if(has('add_quote')&&has('view_quote')&&!['Cerrada','Cancelada'].includes(purchase.state)){
  const fields=purchase.items.map(i=>input('price_'+i.id,'Precio unitario CLP','number',i.unit_price??'','required min="0" max="999999999" step="1"')).map((field,index)=>'<div><p>'+esc(purchase.items[index].product_name)+' · '+esc(purchase.items[index].variant)+'</p>'+field+'</div>').join('');
  actions=form('purchase-quote',`<input name="id" type="hidden" value="${esc(id)}">`+fields,'Crear borrador de cotización');
 }
 dialog('Detalle de solicitud',note(purchase.mode+' · '+purchase.state)+note(purchase.agreement||'Atención particular')+
  table(['Producto','Variante','Cantidad','Referencia unitaria'],rows)+
  (purchase.prescription&&has('view_prescription')?btn('Abrir receta autorizada','file','prescriptions/'+purchase.prescription+'/file/'): '')+actions);
}
function appointmentCalendar(hidden=true){
 return '<section id="appointment-calendar" class="appointment-calendar wide" aria-labelledby="appointment-title"'+(hidden?' hidden':'')+'>'+
  '<h2 id="appointment-title">Elige una fecha y hora</h2>'+
  '<input type="hidden" name="day"><input type="hidden" name="slot">'+
  '<div data-calendar-content></div><p data-calendar-feedback role="status"></p></section>';
}
function appointmentService(){
 return select('appointment_service','Servicio',appointmentServices);
}
function appointmentDate(day){
 return new Intl.DateTimeFormat('es-CL',{dateStyle:'long',timeZone:'UTC'}).format(new Date(day+'T12:00:00Z'));
}
function appointmentSuccess(result,returnUrl='formulario_remoto.html'){
 const a=result.appointment;
 const summary=[['Cliente',a.name],['Servicio',a.service],['Fecha',appointmentDate(a.day)],['Hora',a.slot+' h'],
  ['Código de reserva',a.code],['Estado',a.status]];
 screen.innerHTML=head(result.detail)+panel('Datos de la reserva',
  '<div class="confirmation-icon" aria-hidden="true">✓</div><dl class="appointment-confirmation">'+summary.map(([label,value])=>
   '<div><dt>'+label+'</dt><dd>'+esc(value)+'</dd></div>').join('')+'</dl>')+
  '<div class="actions appointment-confirmation-actions">'+link('Agendar otra hora',returnUrl)+link('Volver al inicio','index.html')+'</div>';
 screen.focus();
}
async function requestForm(){
 if(params.has('convenio')||params.get('registro_convenio')==='1'){
  location.replace('registro_trabajador.html?convenio='+encodeURIComponent(params.get('convenio')||''));return;
 }
 const kind=params.get('tipo')==='contacto'||params.get('tipo')==='lentes'?'contacto':'agenda';
 screen.innerHTML=head(kind==='agenda'?'Solicitar atención':'Contacto')+
 form('inquiry',select('kind','Tipo de solicitud',[['agenda','Atención'],['contacto','Contacto']],kind)+
 appointmentService()+
 input('name','Nombre completo','text',session.client_active?session.display_name:'','required minlength="3" maxlength="180" autocomplete="name"')+
 input('registration_rut','RUT','text','','maxlength="18" placeholder="12.345.678-5"')+
 input('phone','Teléfono','tel','','required maxlength="30" autocomplete="tel"')+
 input('email','Correo','email','','maxlength="254" autocomplete="email"')+
 appointmentCalendar()+area('reason','Motivo de la solicitud')+
 '<div class="honeypot" aria-hidden="true"><label>Dejar vacío<input name="website" tabindex="-1" autocomplete="off"></label></div>'+
 check('contact_authorized','Autorizo el contacto para gestionar esta solicitud.'),'Confirmar atención')+
 (params.get('origen')==='qr'?note('Origen de esta solicitud: Código QR'):'');
 const f=screen.querySelector('form');f.dataset.key=crypto.randomUUID();f.querySelector('[name=contact_authorized]').required=true;
 const calendar=f.querySelector('#appointment-calendar');
 refreshAppointmentCalendar=mountAppointmentCalendar(f,calendar);
 const update=()=>{
  const kind=f.elements.kind.value;
  const appointment=kind==='agenda';
  calendar.hidden=!appointment;
  for(const name of ['day','slot'])f.elements[name].disabled=!appointment;
  const needsRut=appointment&&!session.client_active;
  f.elements.registration_rut.closest('.field').hidden=!needsRut;
  f.elements.registration_rut.disabled=!needsRut;
  f.elements.registration_rut.required=needsRut;
  f.elements.appointment_service.closest('.field').hidden=!appointment;
  f.elements.appointment_service.disabled=!appointment;
  screen.querySelector('h1').textContent=appointment?'Solicitar atención':'Contacto';
  f.querySelector('[type=submit]').textContent=appointment?'Confirmar atención':'Enviar consulta';
 };
 f.elements.kind.addEventListener('change',()=>{update();if(!calendar.hidden)refreshAppointmentCalendar();});
 update();
 if(!calendar.hidden)await refreshAppointmentCalendar();
}
function mountAppointmentCalendar(form,calendar){
 const content=calendar.querySelector('[data-calendar-content]');
 const feedback=calendar.querySelector('[data-calendar-feedback]');
 const day=form.elements.day,slot=form.elements.slot;
 const weekdays=['Lunes','Martes','Miércoles','Jueves','Viernes','Sábado','Domingo'];
 const monthLabel=new Intl.DateTimeFormat('es-CL',{month:'long',year:'numeric',timeZone:'UTC'});
 const dayLabel=new Intl.DateTimeFormat('es-CL',{dateStyle:'full',timeZone:'UTC'});
 const dateOf=value=>new Date(value+'T00:00:00Z');
 const monthOf=value=>value.slice(0,7);
 let dates=new Map(),months=[],month,loading=false;

 function render(focus){
  const first=dateOf(month+'-01');
  const label=monthLabel.format(first);
  const padding=(first.getUTCDay()+6)%7;
  const last=new Date(Date.UTC(first.getUTCFullYear(),first.getUTCMonth()+1,0)).getUTCDate();
  const currentMonth=months.indexOf(month);
  const cells=Array.from({length:Math.ceil((padding+last)/7)*7},(_,index)=>{
   const number=index-padding+1;
   if(number<1||number>last)return '<td></td>';
   const value=month+'-'+String(number).padStart(2,'0');
   const hours=dates.get(value)||[];
   const available=hours.some(hour=>hour.status==='available');
   const state=available?'Hay horas disponibles':hours.length?'Sin horas disponibles':'Fuera de agenda';
   return `<td><button type="button" class="appointment-day ${available?'has-hours':''}" data-day="${value}"
    aria-label="${esc(dayLabel.format(dateOf(value))+' · '+state)}" aria-pressed="${day.value===value}"
    ${!hours.length?'disabled':''}>${number}</button></td>`;
  });
  const weeks=[];
  for(let index=0;index<cells.length;index+=7)weeks.push('<tr>'+cells.slice(index,index+7).join('')+'</tr>');
  const hours=dates.get(day.value)||[];
  const hourLabels={available:'Disponible',occupied:'Ocupada',blocked:'No disponible'};
  const hourButtons=hours.map(({time,status})=>`<button type="button" data-hour="${esc(time)}"
   class="appointment-hour ${status==='available'?'':'is-unavailable'}"
   aria-pressed="${slot.value===time}" ${status==='available'?'':'disabled'}>
   <strong>${esc(time)}</strong><span>${hourLabels[status]}</span></button>`).join('');
  content.innerHTML=`<div class="appointment-layout">
   <div class="appointment-month">
    <div class="appointment-month-header">
     <button type="button" data-month-step="-1" aria-label="Mes anterior" ${currentMonth===0?'disabled':''}>‹</button>
     <h3 tabindex="-1" data-month-title>${esc(label)}</h3>
     <button type="button" data-month-step="1" aria-label="Mes siguiente" ${currentMonth===months.length-1?'disabled':''}>›</button>
    </div>
    <table class="appointment-grid" aria-label="${esc(label)}">
     <thead><tr>${weekdays.map(name=>`<th scope="col"><abbr title="${name}">${name.slice(0,2)}</abbr></th>`).join('')}</tr></thead>
     <tbody>${weeks.join('')}</tbody>
    </table>
   </div>
   <div class="appointment-hours">
    <h3>${day.value?esc(dayLabel.format(dateOf(day.value))):'Horarios en Chile'}</h3>
    <div class="appointment-hours-grid">${hourButtons}</div>
    ${!day.value?'<p>Selecciona un día para ver sus horarios.</p>':''}
    <p class="appointment-legend">Los horarios en gris están ocupados o bloqueados.</p>
   </div>
  </div>`;
  if(focus)content.querySelector(focus)?.focus();
 }

 calendar.addEventListener('click',event=>{
  const button=event.target.closest('button');
  if(!button||button.disabled||loading)return;
  const {day:date,hour,monthStep,calendarRetry}=button.dataset;
  if(monthStep){
   month=months[months.indexOf(month)+Number(monthStep)];
   render('[data-month-title]');
  }else if(date){
   if(day.value!==date)slot.value='';
   day.value=date;
   feedback.textContent='';
   render(`[data-day="${date}"]`);
  }else if(hour&&dates.get(day.value)?.some(row=>row.time===hour&&row.status==='available')){
   slot.value=hour;
   feedback.textContent='Horario seleccionado: '+hour+' del '+dayLabel.format(dateOf(day.value))+'.';
   render(`[data-hour="${hour}"]`);
  }else if(calendarRetry!==undefined){
   refresh();
  }
 });

 async function refresh(){
  if(loading)return;
  loading=true;
  feedback.textContent='Cargando horarios…';
  try{
   const availability=await api('agenda/');
   const rows=availability.calendar??availability.days.map(row=>({
    day:row.day,slots:row.slots.map(time=>({time,status:'available'}))
   }));
   if(!rows.length){
    day.value=slot.value='';
    content.innerHTML='<button type="button" class="button soft" data-calendar-retry>Actualizar disponibilidad</button>';
    feedback.textContent='Por ahora no hay horas disponibles.';
    return;
   }
   dates=new Map(rows.map(row=>[row.day,row.slots]));
   months=[...new Set(rows.map(row=>monthOf(row.day)))];
   month=months.includes(month)?month:months[0];
   const selected=dates.get(day.value);
   if(!selected?.length)day.value='';
   if(!selected?.some(row=>row.time===slot.value&&row.status==='available'))slot.value='';
   feedback.textContent='';
   render();
  }catch{
   day.value=slot.value='';
   content.innerHTML='<button type="button" class="button soft" data-calendar-retry>Reintentar</button>';
   feedback.textContent='No pudimos cargar los horarios. Vuelve a intentarlo.';
  }finally{
   loading=false;
  }
 }
 return refresh;
}
async function showAttentionQR(){
 clearInterval(qrRefresh);
 const data=await api('attention-qr/');
 dialog('Formulario de atención — Ópticas Amaru',`<div class="attention-qr"><p>Escanea el código para reservar una hora disponible o contactar con la óptica.</p>${data.warning?note(data.warning):''}${data.scannable?`<img id="attention-qr" src="${esc(guard.resource('/api/attention-qr/?image=png&t='+Date.now()))}" alt="Código QR del formulario público de atención"><p class="qr-url">${esc(data.url)}</p><div class="actions">${btn('Copiar enlace','qr-copy',data.url)}${btn('Ampliar QR','qr-enlarge')}${link('Descargar QR','/api/attention-qr/?image=png&download=1')}${btn('Imprimir QR','qr-print')}</div>${data.staff_url?link('Ver solicitudes en el panel local',data.staff_url):''}`:''}</div>`);
 qrRefresh=setInterval(async()=>{if(!document.getElementById('app-dialog')?.open||!document.querySelector('.attention-qr')){clearInterval(qrRefresh);return;}try{const next=await api('attention-qr/',{headers:{'X-Amaru-Background':'1'}});if(next.url!==data.url)await showAttentionQR();}catch(e){message(e.message);}},10000);
}
function printAttentionQR(){const img=document.getElementById('attention-qr');if(!img)return;const win=window.open('about:blank','_blank');if(!win)throw new Error('Permite abrir la ventana de impresión.');win.document.write('<!doctype html><title>QR — Ópticas Amaru</title><style>body{font:20px sans-serif;text-align:center}img{width:440px;max-width:90%}p{overflow-wrap:anywhere}</style><h1>Formulario de atención — Ópticas Amaru</h1><p>Escanea para dejar tu solicitud</p><img alt="QR" src="'+img.src+'"><p>'+esc(document.querySelector('.qr-url').textContent)+'</p>');win.document.close();win.onload=()=>win.print();}

async function renderStaffSummary(){
 const [totals,orders]=await Promise.all([api('staff-summary/'),has('view_order')?api('orders/'):null]);
 const entries=[['inquiries','Solicitudes pendientes','solicitudes.html?status=pendientes'],
  ['quotes','Cotizaciones pendientes','cotizaciones.html?estado=pendientes'],['payments','Pagos por revisar','pagos.html?state=for_review'],
  ['workers','Afiliaciones sindicales pendientes','sindicatos.html?vista=validaciones'],
  ['ready','Pedidos listos para retiro','ordenes.html?status='+encodeURIComponent('Disponible para retiro')],
  ['stock','Variantes con stock bajo','inventario.html?vista=alertas&stock=low&active=true']];
 const cards=entries.filter(([key])=>Object.hasOwn(totals,key)).map(([key,label,route])=>
  `<a class="stat summary-card" href="${route}"><span>${label}</span><strong>${totals[key]}</strong></a>`).join('');
 screen.innerHTML=head('Resumen de atención')+(cards?`<div class="stats dashboard-stats">${cards}</div>`:'')+
  '<div class="actions section-actions">'+(has('view_inquiry')?link('Abrir agenda','solicitudes.html?vista=agenda')+btn('Mostrar QR de atención','attention-qr'):'')+
  (has('add_receipt')?link('Validar retiro de lentes','retiro.html'):'')+'</div>'+
  (orders?panel('Pedidos recientes',ordersTable(orders.results)):'');
}

function ordersTable(rows,own=false){return table(['Orden','Cliente','Producto','Estado','Acción'],rows.map(o=>[esc(o.folio),esc(o.client_name),esc(productSummary(o.characteristics)),badge(o.status),`<div class="actions">${o.status==='Disponible para retiro'?(own?btn('Ver código de retiro','pickup-owner',o.id):link('Revisar retiro','recepcion.html?pedido='+o.id)):''}${!own&&!['Entregada','Cancelada'].includes(o.status)&&has('change_order')?btn('Actualizar','order-state',o.id)+btn('Cancelar orden','commerce-cancel-order',o.id):''}${o.status==='Entregada'?link('Documentos','documentos.html'):''}</div>`]));}
async function modulePage(){
 if(page==='cotizaciones'){await renderQuotes();return;}
 if(page==='solicitudes'){await renderIntake();return;}
 const endpoint=endpoints[page],q=page==='clientes'&&params.get('q')?'?q='+encodeURIComponent(params.get('q')):page==='ordenes'&&params.get('status')?'?status='+encodeURIComponent(params.get('status')):'';
 const data=await list(endpoint+'/'+q);let body='',action='';
 if(page==='clientes'){
 action=has('add_client')?btn('Registrar cliente','client-new'):'';
 body=form('search',input('q','Buscar por RUT o nombre','search',params.get('q')||'',''),'Buscar')+table(['Cliente','RUT','Contacto','Estado','Acción'],data.results.map(c=>[esc(c.name),esc(c.rut),esc(c.email)+'<br>'+esc(c.phone),c.active?'Activo':'Inactivo',link('Ver ficha','detalle_cliente.html?cliente='+c.id)]));
 }else if(page==='recetas'){
 action=has('add_prescription')?btn('Nueva receta','recipe-new'):'';
 body=table(['ID','Cliente','Emisión','Vigencia','Archivo'],data.results.map(r=>[esc(r.id),esc(r.client),esc(r.issued_on),badge(r.status),btn('Abrir autorizado','file','prescriptions/'+r.id+'/file/')]));
 }else if(page==='ordenes'||page==='recepcion')body=ordersTable(data.results);
 else if(page==='documentos')body=table(['Documento','Orden','Cliente','Fecha','Acción'],data.results.map(d=>[esc(d.id),esc(d.order_folio),esc(d.client_name),date(d.created_at),btn('Ver documento / PDF','file','receipts/'+d.id+'/pdf/')]));
 else if(page==='garantias'){
 action=has('add_warranty')?btn('Registrar solicitud','warranty-new'):'';
 body=table(['Folio','Orden','Tipo','Motivo','Estado','Acción'],data.results.map(w=>[esc(w.folio),esc(w.order),esc(w.kind),esc(w.reason),badge(w.status),has('change_warranty')?btn('Revisar','warranty-edit',w.id):'']));
 }else if(page==='inventario')body=table(['Artículo','Categoría','Cantidad','Acción'],data.results.map(i=>[esc(i.name),esc(i.category),esc(i.quantity),has('change_inventory')?btn('Actualizar cantidad','inventory-edit',i.id):'']));
 screen.innerHTML=head(names[page],'Registros del servidor. Se aplican permisos en cada operación.')+action+panel(names[page],body)+pages(data);
 if(['ordenes','recepcion'].includes(page)&&has('add_receipt'))screen.insertAdjacentHTML('afterbegin',link('Validar retiro de lentes','retiro.html'));
 if(page==='documentos'&&has('change_siteconfiguration'))screen.innerHTML+=btn('Configurar garantía','settings');
}
function appointmentBadge(state){
 const label=appointmentStates.includes(state)?state:'Histórica';
 return '<span class="badge '+(['Confirmada','Reagendada','Finalizada'].includes(state)?'green':'amber')+'">'+esc(label)+'</span>';
}
async function renderIntake(){
 const appointments=params.get('vista')==='agenda';
 const keys=['status','day','verification','agreement','reference','period','client'];
 const query=new URLSearchParams([...params].filter(([key])=>keys.includes(key)));
 query.set('scope',appointments?'agenda':'requests');
 const result=await list('inquiries/?'+query);
 const header=appointments?'Agenda de atenciones':'Solicitudes y contactos';
 const filter=form('inquiry-filter',
  select('status','Estado',[['','Todos'],...(appointments?appointmentStates:[['pendientes','Pendientes'],'Nueva','En revisión','Contactada','Cerrada','Cancelada'])],params.get('status')||'')+
  input('day',appointments?'Fecha de atención':'Fecha de recepción','date',params.get('day')||'','')+
  (appointments?select('period','Período',[['upcoming','Desde hoy'],['all','Todo el historial']],params.get('period')||'upcoming'):'')+
  input('reference',appointments?'Código de reserva':'Referencia de atención','search',params.get('reference')||'','maxlength="21" placeholder="AT-000123"'),'Filtrar');
 const rows=appointments?
  table(['Fecha y hora','Cliente','RUT','Teléfono','Servicio','Modalidad','Convenio','Estado','Acción'],result.results.map(r=>[
   r.day?esc(r.day.split('-').reverse().join('/'))+'<br>'+esc((r.slot||'').slice(0,5)):'—',esc(r.name),esc(r.rut||'—'),esc(r.phone),
   esc(r.service),esc(r.appointment_mode_label||'Particular')+(r.source==='qr'?'<br>Código QR':''),esc(r.agreement_name||'—'),
   appointmentBadge(r.status),btn('Ver reserva','inquiry-detail',r.id)])):
  table(['Referencia / recepción','Solicitante','Tipo / origen','Estado','Acción'],result.results.map(r=>[
   esc(r.public_reference)+'<br>'+date(r.created_at),esc(r.name),esc(r.kind_label)+'<br>'+esc(r.origin_label),badge(r.status),
   btn('Ver detalle','inquiry-detail',r.id)+(has('change_inquiry')?btn('Revisar estado','inquiry-state',r.id):'')]));
 screen.innerHTML=head(header)+(appointments&&params.has('client')?note('Mostrando las reservas de la ficha seleccionada.'):'')+
  '<div class="actions section-actions">'+(appointments?link('Solicitudes y contactos','solicitudes.html'):link('Abrir agenda','solicitudes.html?vista=agenda'))+
  btn('Mostrar QR de atención','attention-qr')+btn('Actualizar','reload')+'</div>'+panel(appointments?'Reservas de atención':'Solicitudes recibidas',filter+(appointments?'<div class="agenda-reservations">'+rows+'</div>':rows))+pages(result);
 if(appointments&&has('view_agendablock'))await renderAgendaBlocks();
}
function appointmentDetails(r){
 const active=appointmentStates.slice(0,3).includes(r.status);
 const canChange=has('change_inquiry')&&active;
 const summary=[['Cliente',r.name],['RUT',r.rut||'—'],['Teléfono',r.phone],['Fecha',r.day?appointmentDate(r.day):'—'],
  ['Hora',(r.slot||'').slice(0,5)],['Servicio',r.service],['Modalidad',r.appointment_mode_label],['Origen',r.origin_label],
  ['Convenio',r.agreement_name||'—'],['Motivo',r.reason]];
 return '<dl class="appointment-confirmation">'+summary.map(([label,value])=>'<div><dt>'+label+'</dt><dd>'+esc(value)+'</dd></div>').join('')+
  '<div><dt>Estado</dt><dd>'+appointmentBadge(r.status)+'</dd></div></dl><div class="actions">'+
  (canChange?(r.status!=='En atención'?btn('Reagendar','appointment-reschedule',r.id):'')+btn('Actualizar estado','appointment-status',r.id)+
   btn('Cancelar reserva','appointment-cancel',r.id):'')+
  (r.client&&has('view_client')?link('Ver ficha del cliente','detalle_cliente.html?cliente='+r.client):'')+'</div>';
}
async function renderAgendaBlocks(){
 const [rows,schedule]=await Promise.all([api('agenda/blocks/'),api('agenda/hours/')]);
 const editable=has('add_agendablock')&&has('change_agendablock');
 const dateFields=input('block_day','Fecha a bloquear','date')+input('slot','Hora opcional (vacío bloquea todo el día)','time','','');
 const controls=editable?form('agenda-block',dateFields,'Bloquear') : '';
 const history=table(['Fecha','Hora','Estado','Acción'],rows.map(row=>[
  esc(row.day),esc(row.slot||'Día completo'),row.active?'Bloqueado':'Liberado',
  row.active&&editable&&row.day>=new Date().toLocaleDateString('sv-SE',{timeZone:'America/Santiago'})?btn('Liberar','agenda-unblock',row.day+'|'+row.slot):''
 ]));
 screen.innerHTML+=panel('Administración de agenda',controls+history);
 const weekdays=['Lunes','Martes','Miércoles','Jueves','Viernes','Sábado','Domingo'];
 if(editable)screen.innerHTML+=panel('Horarios semanales',note('Escribe las horas en formato HH:MM separadas por coma. Deja un día vacío para cerrarlo. Las reservas existentes se conservan.')+
  form('agenda-hours',input('capacity','Cupos por horario','number',schedule.capacity,'required min="1" max="20"')+weekdays.map((day,index)=>input('day_'+index,day,'text',(schedule.hours[index]||[]).join(', '),'maxlength="900"')).join(''),'Guardar horarios'));
}
async function clientForm(id){
 const c=id?await api('clients/'+id+'/'):{};const agreements=await api('agreements/');
 dialog(id?'Editar cliente':'Registrar cliente',form('client',`<input type="hidden" name="id" value="${esc(id||'')}">`+input('rut','RUT','text',c.rut)+input('name','Nombre completo','text',c.name)+input('phone','Teléfono','tel',c.phone)+input('email','Correo','email',c.email,'')+select('category','Modalidad',[['particular','Particular'],['convenio','Convenio']],c.category)+select('agreement','Convenio',[['','No corresponde'],...agreements.results.map(a=>[a.id,a.name])],c.agreement)+check('consent','Autoriza comunicaciones de posventa')+select('active','Estado',[['true','Activo'],['false','Inactivo']],String(c.active??true))));
 document.querySelector('[name=consent]').checked=!!c.consent;
}
async function recipeForm(){
 const clients=await api('clients/');dialog('Receta óptica',form('recipe',select('client','Cliente',clients.results.map(c=>[c.id,c.name+' · '+c.rut]))+input('issued_on','Fecha de emisión','date','','required')+input('file','Archivo privado PDF, JPG o PNG','file','','required accept=".pdf,.png,.jpg,.jpeg"')+input('physical_reference','Referencia física','text','',''))+note('Se valida contenido y tamaño máximo de 10 MB en el servidor. El archivo no se guarda en localStorage.'));
}
const quoteFilters=['rut','folio','desde','hasta','orden','estado'];
function quoteState(quote){return quote.converted?'Convertida en orden':quote.approved?'Aprobada':'Borrador';}
function quoteDate(value){return new Intl.DateTimeFormat('es-CL',{dateStyle:'medium',timeZone:'America/Santiago'}).format(new Date(value));}

async function renderQuotes(){
 const ordering=[['fecha-desc','Fecha descendente'],['fecha-asc','Fecha ascendente'],['folio-asc','Folio ascendente'],['folio-desc','Folio descendente']];
 const query=new URLSearchParams([...params].filter(([key])=>quoteFilters.includes(key)));
 const filters=form('quote-search',
  input('rut','RUT del cliente','search',params.get('rut')||'','maxlength="16" placeholder="12.345.678-5"')+
  input('folio','Folio de cotización','search',params.get('folio')||'','maxlength="32"')+
  input('desde','Fecha desde','date',params.get('desde')||'','')+
  input('hasta','Fecha hasta','date',params.get('hasta')||'','')+
  select('orden','Ordenar por',ordering,params.get('orden')||'fecha-desc')+
  select('estado','Estado',[['','Todas'],['pendientes','Pendientes']],params.get('estado')||''),'Buscar');
 screen.innerHTML=head('Cotizaciones','Busca por RUT, folio o fecha. El historial del RUT buscado se muestra bajo la ficha del cliente.')+
  (has('add_quote')?btn('Nueva cotización','quote-new'):'')+
  panel('Buscar cotizaciones',filters.replace('</div><p class="form-feedback"',link('Limpiar filtros','cotizaciones.html')+'</div><p class="form-feedback"'));
 let data;
 try{data=await list('quotes/?'+query);}
 catch(e){if(e.status!==400)throw e;screen.querySelector('[data-form="quote-search"] .form-feedback').textContent=e.message;return;}
 const first=data.results[0];
 const grouped=Boolean(params.get('rut')&&first);
 const headers=['Folio',...(grouped?[]:['Cliente y RUT']),'Fecha','Monto','Estado','Convenio','Acciones'];
 const rows=data.results.map(q=>[esc(q.folio),...(grouped?[]:[esc(q.client_name)+'<br>'+esc(q.client_rut)]),
  esc(quoteDate(q.created_at)),currency(q.amount),statusTag(quoteState(q),q.converted||q.approved?'active':'pending'),esc(q.agreement_name||'—'),
  '<div class="actions">'+btn('Ver detalle','quote-detail',q.id)+
  (!q.converted&&!q.confirmed_at&&has('change_quote')?btn('Editar / aprobar','quote-edit',q.id):'')+
  (!q.converted&&q.approved&&!q.confirmed_at&&has('add_transferpayment')?btn('Confirmar monto y pago','commerce-confirm-payment',q.id):'')+
  (q.confirmed_at?link('Consultar pago','pagos.html?folio='+encodeURIComponent(q.folio)):'')+
  (!q.converted&&!q.confirmed_at&&q.approved&&has('add_order')?btn('Generar OT','convert',q.id):'')+'</div>']);
 const title=grouped?'Cliente: '+esc(first.client_name)+' · '+esc(first.client_rut):'Resultados';
 screen.insertAdjacentHTML('beforeend',panel(title,rows.length?table(headers,rows)+pages(data):note('No se encontraron cotizaciones para esta búsqueda.')));
}

async function quoteDetail(id){
 const q=await api('quotes/'+id+'/');
 const details=[['Cliente',q.client_name],['RUT',q.client_rut],['Fecha',quoteDate(q.created_at)],['Monto',currency(q.amount)],['Estado',quoteState(q)],['Convenio',q.agreement_name||'—'],['Observaciones',q.notes_display||q.notes||'—']];
 const lines=q.lines.map(line=>[esc(commercial.itemLabel(line.name)),esc(line.variant||'—'),esc(line.quantity),currency(line.unit_price)]);
 const actions=(q.prescription&&has('view_prescription')?btn('Abrir receta privada','file','prescriptions/'+q.prescription+'/file/'):'')+
  (!q.converted&&!q.confirmed_at&&has('change_quote')?btn('Editar / aprobar','quote-edit',q.id):'')+
  (!q.converted&&q.approved&&!q.confirmed_at&&has('add_transferpayment')?btn('Confirmar monto y pago','commerce-confirm-payment',q.id):'')+
  (q.confirmed_at?link('Consultar pago','pagos.html?folio='+encodeURIComponent(q.folio)):'');
 dialog(esc(q.folio),'<dl>'+details.map(([key,value])=>'<dt>'+key+'</dt><dd>'+esc(value)+'</dd>').join('')+'</dl>'+
  (lines.length?table(['Producto','Variante','Cantidad','Precio unitario'],lines):'')+'<div class="actions">'+actions+'</div>');
}

function withCurrentOption(options,id,label){return id&&!options.some(([value])=>value===id)?[[id,label],...options]:options;}
async function quoteForm(id){
 const [clients,recipes,agreements,q]=await Promise.all([api('clients/'),api('prescriptions/'),api('agreements/'),id?api('quotes/'+id+'/'):Promise.resolve({characteristics:{}})]);
 const catalogDraft=q.lines?.length>0&&!q.characteristics.focus;
 const focusOptions=[['','Selecciona según la revisión'],['monofocal','Monofocal'],['multifocal','Multifocal'],['no_aplica','No corresponde']];
 dialog('Cotización',(catalogDraft?note('Revisa la selección y completa las características de los lentes antes de registrar la aprobación. Si hay receta, ábrela para comprobar los datos.'):'')+
  (catalogDraft&&q.prescription&&has('view_prescription')?btn('Abrir receta privada','file','prescriptions/'+q.prescription+'/file/'):'')+
  form('quote',hidden('id',id||'')+
   select('client','Cliente',withCurrentOption(clients.results.map(c=>[c.id,c.name]),q.client,q.client_name),q.client)+
   select('prescription','Receta',[['','Sin receta'],...withCurrentOption(recipes.results.map(r=>[r.id,'Receta del '+r.issued_on+' · '+r.status]),q.prescription,'Receta de la solicitud')],q.prescription)+
   select('category','Modalidad',[['particular','Particular'],['convenio','Convenio']],q.category)+
   select('agreement','Convenio',[['','No corresponde'],...withCurrentOption(agreements.results.map(a=>[a.id,a.name]),q.agreement,q.agreement_name)],q.agreement)+
   select('product_type','Tipo de lentes',[['particular','Particular'],['seguridad','Seguridad']],q.product_type)+
   input('frame','Armazón / modelo','text',q.characteristics.frame||securityModelLabel(q.characteristics.security_model)||(q.lines?.length===1?commercial.itemLabel(q.lines[0].name):''))+
   input('crystal','Cristal / color','text',q.characteristics.crystal||q.characteristics.security_color||'')+
   select('focus','Enfoque',focusOptions,q.characteristics.focus||'')+
   input('amount','Monto CLP','number',q.amount||0,'required min="0" step="1"')+
   input('notes','Observaciones','text',q.notes||'','')+check('approved','Cotización aprobada por el cliente')));
 document.querySelector('[data-form="quote"] [name=focus]').required=true;
 document.querySelector('[name=approved]').checked=!!q.approved;
}
async function warrantyForm(id){
 const orders=await api('orders/');const w=id?await api('warranties/'+id+'/'):{};
 dialog('Garantía y reparación',form('warranty',`<input type="hidden" name="id" value="${esc(id||'')}">`+select('order','Orden de trabajo',orders.results.map(o=>[o.id,o.folio+' · '+o.client_name]),w.order)+select('kind','Tipo',['Garantía','Reparación','Cambio de armazón'],w.kind)+input('reason','Motivo','text',w.reason)+area('description','Descripción de la falla',w.description)+select('status','Estado',['En revisión taller','Aprobada','Rechazada','Lista para entrega'],w.status)+input('justification','Resolución / justificación','text',w.justification,'')+input('damaged_frame_destination','Destino del armazón dañado','text',w.damaged_frame_destination,'')));
}
async function delivery(orderId=params.get('pedido')){
 review=await api('orders/'+orderId+'/preview/');
 screen.innerHTML=head('Documento de entrega y conformidad','Revise los datos antes de aceptar. Firma electrónica simple; no avanzada.')+panel('Datos de entrega',`<dl><dt>Cliente</dt><dd>${esc(review.client)}</dd><dt>RUT</dt><dd>${esc(review.rut)}</dd><dt>Orden</dt><dd>${esc(review.order)}</dd><dt>Producto</dt><dd>${esc(productSummary(review.product))}</dd><dt>Estado</dt><dd>${esc(review.status)}</dd></dl><h3>Condiciones de garantía</h3><p style="white-space:pre-wrap">${esc(review.terms)}</p>`);
 if(review.status!=='Disponible para retiro'){screen.innerHTML+=note('Esta orden no está disponible para retiro.');return;}
 if(has('add_receipt')&&has('view_order')){
  screen.innerHTML+=panel('Código de retiro',link('Validar retiro de lentes','retiro.html')+
   btn('Reemitir código','pickup-reissue',review.order)+btn('Revocar código','pickup-revoke',review.order));
 }
 if(review.pickup_required&&pickupReview?.order!==review.order){
  screen.innerHTML+=note('El vendedor debe validar el código y comprobar la identidad antes de completar la entrega.');return;
 }
 screen.innerHTML+=panel('Confirmación de recepción',form('delivery',input('observations','Observaciones','text','','')+'<div class="wide"><label for="signature">Firma electrónica simple</label><canvas id="signature" class="signature-pad" style="width:100%;height:180px;touch-action:none" aria-label="Firma de recepción"></canvas>'+btn('Limpiar firma','clear-signature')+'</div>'+check('accepted','Revisé los datos y condiciones y confirmo la recepción de los lentes.'),'Confirmar entrega'));
 setupSignature();
}
function setupSignature(){signature='';const canvas=document.getElementById('signature'),ctx=canvas.getContext('2d'),rect=canvas.getBoundingClientRect();canvas.width=Math.max(300,rect.width);canvas.height=180;ctx.lineWidth=2.5;ctx.lineCap='round';let drawing=false,points=0;canvas.onpointerdown=e=>{drawing=true;canvas.setPointerCapture(e.pointerId);ctx.beginPath();ctx.moveTo(e.offsetX,e.offsetY);};canvas.onpointermove=e=>{if(!drawing)return;ctx.lineTo(e.offsetX,e.offsetY);ctx.stroke();points++;};canvas.onpointerup=()=>{drawing=false;if(points>3)signature=canvas.toDataURL('image/png');};canvas.clear=()=>{ctx.clearRect(0,0,canvas.width,canvas.height);signature='';points=0;};}
async function openFile(path){
 if(path.startsWith('prescriptions/'))path+='?presentacion=1';
 const win=window.open('about:blank','_blank');
 try{
  const response=await sessionFetch('/api/'+path);
  if(!response.ok)throw new Error('No se pudo acceder al documento autorizado.');
  const redirect=response.headers.get('content-type')?.includes('json');
  const url=redirect?(await response.json()).url:URL.createObjectURL(await response.blob());
  if(!redirect)setTimeout(()=>URL.revokeObjectURL(url),60000);
  if(guard.blocked)throw changed();
  if(win)win.location=url;else location.href=url;
 }catch(e){win?.close();throw e;}
}
document.addEventListener('change',async e=>{
 const field=e.target;
 if(field.matches('[data-form=product] [name=brand]')){const models=await api('product-models/?brand='+encodeURIComponent(field.value));const select=field.form.elements.model;select.innerHTML='<option value="">Sin modelo</option>'+models.results.map(m=>'<option value="'+m.id+'">'+esc(m.name)+'</option>').join('');return;}
 if(!field.matches('[data-cart-index]'))return;
 const items=readCart(),line=items[Number(field.dataset.cartIndex)];
 if(!line)return;
 const feedback=field.parentElement.querySelector('[data-cart-feedback]');
 const quantity=field.valueAsNumber;
 if(!field.checkValidity()||!Number.isInteger(quantity)){
  feedback.textContent=field.validity.rangeOverflow?'Solo hay '+field.max+' unidades disponibles.':'Ingresa una cantidad válida.';
  field.value=line.quantity;return;
 }
 field.disabled=true;
 try{
  await api('cart-stock/',{method:'POST',body:{items:[{...line,quantity}]}});
  const current=readCart();
  const match=current.find(item=>item.product===line.product&&item.variant===line.variant);
  if(match&&match.quantity===line.quantity){match.quantity=quantity;saveCart(current);await renderCart();}
 }catch(err){field.value=line.quantity;feedback.textContent=err.message;}
 finally{field.disabled=false;}
});
document.addEventListener('submit',async e=>{
 const f=e.target;if(!f.dataset.form)return;e.preventDefault();if(!f.reportValidity())return;
 if(f.dataset.form.startsWith('orgqr-')){await organizationQR.submit(e);return;}
 if(f.dataset.form.startsWith('commerce-')){await commercial.submit(e);return;}
 if(f.dataset.busy==='1')return;
 const data=Object.fromEntries(new FormData(f)),submit=e.submitter||f.querySelector('[type=submit]');
 if(f.dataset.form==='inquiry'&&data.kind==='agenda'&&(!data.day||!data.slot)){
  f.querySelector('[data-calendar-feedback]').textContent='Selecciona un día y un horario disponible.';
  f.querySelector('#appointment-title').scrollIntoView({block:'nearest'});
  return;
 }
 submit.disabled=true;f.dataset.busy='1';f.setAttribute('aria-busy','true');
 const progress=f.querySelector('.form-feedback');progress.textContent=f.dataset.form==='union-worker'?'Validando y registrando trabajador…':'Validando y guardando información…';
 try{switch(f.dataset.form){
 case 'membership-start':
  await api('membership/validate-code/',{method:'POST',body:data});
  location.href='registro_trabajador.html?convenio='+encodeURIComponent(data.code.trim());return;
 case 'agreement-worker-invite':{
  const result=await api('organization-qrs/'+data.agreement+'/registrations/'+data.id+'/invite/',{method:'POST',body:{identity_verified:!!data.identity_verified}});
  close();invitationDialog(result.invitation);return;
 }
 case 'membership-status':{
  const result=await api('membership/status/',{method:'POST',body:data});
  const states={pendiente:'Pendiente',aprobada:'Validada',rechazada:'Rechazada',inactiva:'Inactiva'};
  f.querySelector('.form-feedback').textContent='Estado: '+(states[result.state]||'Sin estado');return;
 }
 case 'manual-worker':{
  const r=await api('membership/register-worker/',{method:'POST',body:{...data,privacy:!!data.privacy,idempotency_key:f.dataset.key}});
  screen.innerHTML=head('Registro recibido')+note(r.detail)+`<p>Referencia privada para consultar el estado: <strong>${esc(r.reference)}</strong></p>`+link('Consultar estado','portal_convenios.html');return;
 }
 case 'agenda-hours':{
  const hours=Object.fromEntries(Object.entries(data).filter(([key])=>key.startsWith('day_')).map(([key,value])=>
   [key.slice(4),value.split(',').map(item=>item.trim()).filter(Boolean)]));
  await api('agenda/hours/',{method:'PATCH',body:{hours,capacity:data.capacity}});break;
 }
 case 'representative-review':{if(data.approved==='false'&&!data.confirmed)throw new Error('Marca la confirmación para rechazar la solicitud.');const id=data.id;delete data.id;delete data.confirmed;data.identity_verified=!!data.identity_verified;await api('membership/queue/'+id+'/',{method:'POST',body:data});break;}
 case 'cart-add':{
  const items=readCart(),product=Number(data.product),quantity=Number(data.quantity),variant=data.variant;
  const line=items.find(i=>i.product===product&&i.variant===variant);
  const requested=quantity+(line?.quantity||0);
  if(requested>99)throw new Error('El máximo por opción es 99.');
  if(!line&&items.length>=20)throw new Error('El carrito admite hasta 20 selecciones.');
  await api('cart-stock/',{method:'POST',body:{items:[{product,variant,quantity:requested}]}});
  if(line)line.quantity=requested;else items.push({product,variant,quantity});
  saveCart(items);
  f.querySelector('.form-feedback').textContent='Producto agregado al carrito.';
  message('Producto agregado al carrito.');return;
 }
 case 'cart-recipe':await api('my-prescriptions/',{method:'POST',body:new FormData(f)});await renderCart();message('Receta privada guardada. Selecciónala para continuar.');return;
 case 'checkout':{
  const direct=f.dataset.direct==='1';
  const payload={...data,mode:direct?'compra':'cotizacion',items:readCart(),contact_authorized:true,
   reason:direct?'Compra de catálogo confirmada por el cliente.':'Cotización solicitada desde el carrito.'};
  if(direct)payload.confirmed=true;
  if(!payload.prescription)delete payload.prescription;
  if(direct)payload.expected_amount=f.dataset.expected;
  payload.idempotency_key=await checkoutKey(payload);
  const result=await api(direct?'checkout-payment/':'checkout/',{method:'POST',body:payload});
  const remaining=readCart().flatMap(line=>{
   const purchased=payload.items.find(item=>item.product===line.product&&item.variant===line.variant);
   const quantity=line.quantity-(purchased?.quantity||0);
   return quantity>0?[{...line,quantity}]:[];
  });
  saveCart(remaining);
  sessionStorage.removeItem('amaru-checkout-attempt');
  location.href='carrito.html?'+(direct?'pago='+result.payment.id:'solicitud='+result.id);return;
 }
 case 'purchase-quote':{const prices=Object.fromEntries(Object.entries(data).filter(([key])=>key.startsWith('price_')).map(([key,value])=>[key.slice(6),Number(value)]));const result=await api('purchases/'+data.id+'/quote/',{method:'POST',body:{prices}});close();if(has('change_quote'))await quoteForm(result.id);message('Borrador creado: '+result.folio);return;}
 case 'register':{
   // El formulario recién abierto puede enviarse antes de que madure el reto firmado.
   const wait=Number(f.dataset.readyAt)-Date.now();
   if(wait>0)await new Promise(resolve=>setTimeout(resolve,wait));
   const r=await api('register/',{method:'POST',body:{...data,privacy:!!data.privacy,promotions:!!data.promotions}});
   f.reset();screen.innerHTML=head('Cuenta creada')+note(r.detail)+link('Iniciar sesión','consulta.html?vista=acceso');return;
 }
 case 'account-recipe':{
   await api('my-prescriptions/',{method:'POST',body:new FormData(f)});
   f.reset();f.querySelector('.form-feedback').textContent='Receta privada guardada. Puedes elegirla al solicitar productos.';return;
 }

 case 'claim-invitation':{
  if(data.password!==data.password_confirmation)throw new Error('Las contraseñas no coinciden.');
  const token=new URLSearchParams(location.hash.slice(1)).get('token');
  const result=await api('invitation/claim/',{method:'POST',body:{token,password:data.password||undefined,accepted:!!data.accepted}});
  history.replaceState(null,'',location.pathname);
  screen.innerHTML=head(result.state==='review'?'Vinculación pendiente de revisión':'Acceso activado')+
   note(result.state==='review'?'Ópticas Amaru verificará la vinculación con tu ficha personal.':'Ya puedes ingresar con tu cuenta.')+
   link('Iniciar sesión','consulta.html?vista=acceso')+link('Inicio','index.html');return;
 }
 case 'union-new':{
  data.allow_dependents=!!data.allow_dependents;
  const result=await api('unions/',{method:'POST',body:data});close();await renderUnionAdmin();invitationDialog(result.invitation);return;
 }
 case 'union-edit':{
  const id=data.id;delete data.id;
  await api('unions/'+id+'/manage/',{method:'PATCH',body:data});break;
 }
 case 'union-upload':{const body=new FormData(f);body.delete('id');await api('unions/'+data.id+'/document/',{method:'POST',body});break;}
 case 'union-manage':{
  const result=await api('unions/'+data.id+'/manage/',{method:'POST',body:{action:data.action,note:data.note,reviewed:!!data.reviewed}});
  if(result.invitation){close();await renderUnionAdmin();invitationDialog(result.invitation);return;}break;
 }
 case 'union-sign':await api('union/sign/',{method:'POST',body:{...data,accepted:!!data.accepted}});break;
 case 'union-worker':{
  const result=await api('union/workers/',{method:'POST',body:data});params.set('vista','trabajadores');history.replaceState(null,'','sindicato.html?'+params);await renderUnion();invitationDialog(result.invitation);message('Trabajador registrado. Su invitación queda pendiente de aceptación.');return;
 }
 case 'worker-manage':{
  if(data.action==='reissue'&&!data.note)delete data.note;
  if(data.action==='edit'){if(!data.name)delete data.name;if(!data.phone)delete data.phone;}
  const result=await api('union/workers/'+data.id+'/',{method:data.action==='edit'?'PATCH':'POST',body:data});
  if(result.invitation){close();await render();invitationDialog(result.invitation);return;}break;
 }
 case 'union-password':
  await guard.transition(async()=>{
   const result=await api('union/account/',{method:'POST',body:data});
   guard.accept(result.context,{keepCart:true});
  });
  location.reload();return;
 case 'pickup-validate':{
  const code=data.code.trim();
  if(f.dataset.confirmIdentity&&!data.identity_checked)throw new Error('Confirma que verificaste la identidad.');
  const result=await api('pickup/validate/',{method:'POST',body:{code,identity_checked:!!data.identity_checked}});
  if(!result.proof){
   dialog('Comprueba la identidad',note(result.folio+' · '+result.client+' · '+result.rut)+
    form('pickup-validate',hidden('code',code)+check('identity_checked','Verifiqué la identidad o autorización de quien retira.'),'Validar y revisar entrega'));
   document.querySelector('#app-dialog [data-form="pickup-validate"]').dataset.confirmIdentity='1';
   return;
  }
  close();pickupReview={order:result.order,proof:result.proof};await delivery(result.order);return;
 }
 case 'login':{
  const identity=await guard.transition(async()=>{
   const result=await api('login/',{method:'POST',body:{username:data.username,password:data.password}});
   guard.accept(result.context,{keepCart:!session.authenticated&&result.client_active&&!result.staff});
   return result;
  });
  if(page==='consulta'&&params.get('vista')==='acceso'){
   location.replace(identity.staff?'dashboard.html':identity.union||identity.representative?'representante.html':'consulta.html?vista=perfil');
  }else location.reload();
  return;
 }
 case 'search':location.href='clientes.html?q='+encodeURIComponent(data.q);return;
 case 'catalog-filter':{const query=new URLSearchParams(data);if(params.get('scope')==='mining')query.set('scope','mining');if(params.get('gestion')==='1')query.set('gestion','1');location.href='catalogo.html?'+query;return;}
 case 'own-prescription':{const payload=new FormData(f);payload.delete('product');await api('my-prescriptions/',{method:'POST',body:payload});close();await productRequestForm(data.product);message('Receta guardada. Selecciona una vigente.');return;}
 case 'request-product':{if(!data.prescription)delete data.prescription;data.contact_authorized=!!data.contact_authorized;data.idempotency_key=f.dataset.key;const result=await api('product-requests/',{method:'POST',body:data});close();dialog('Solicitud registrada',note('Queda pendiente de revisión por el personal.')+`<p>Referencia: ${esc(result.reference)}</p>`);return;}
 case 'product':{const payload=new FormData(f),id=data.id;payload.delete('id');for(const field of ['brand','model','stock_category'])if(!payload.get(field))payload.set(field,'');payload.set('variants',JSON.stringify(data.variants.split(',').map(v=>v.trim()).filter(Boolean)));if(!payload.get('image').size)payload.delete('image');await api('catalog-management/'+(id?id+'/':''),{method:id?'PATCH':'POST',body:payload});break;}
 case 'inquiry-filter':{const filter=new URLSearchParams(data);for(const key of ['vista','verification','agreement','client'])if(params.get(key))filter.set(key,params.get(key));location.href='solicitudes.html?'+filter;return;}
 case 'agreement':{const id=data.id;delete data.id;for(const field of ['starts_on','ends_on'])data[field]=data[field]||null;await api('agreements/'+(id?id+'/':''),{method:id?'PATCH':'POST',body:data});break;}
 case 'quote-search':{const filter=new URLSearchParams();for(const [key,value] of Object.entries(data))if(value.trim())filter.set(key,value.trim());location.href='cotizaciones.html?'+filter;return;}
 case 'agreement-disable':{if(!data.confirmed)throw new Error('Confirma la desactivación antes de continuar.');await api('agreements/'+data.id+'/',{method:'PATCH',body:{active:false}});break;}
 case 'agreement-code':{if(!data.confirmed)throw new Error('Confirma el cambio antes de aplicarlo.');await api('agreements/'+data.id+'/manage-code/',{method:'POST',body:{operation:data.operation}});break;}
 case 'agreement-review':{if(data.approved==='false'&&!data.confirmed)throw new Error('Marca la confirmación para rechazar la solicitud.');const id=data.id;delete data.id;delete data.confirmed;data.identity_verified=!!data.identity_verified;await api('agreement-verifications/'+id+'/',{method:'POST',body:data});break;}
 case 'agenda-block':{data.day=data.block_day;delete data.block_day;if(!data.slot)delete data.slot;await api('agenda/blocks/',{method:'POST',body:data});break;}
 case 'inquiry':{
  const {appointment_service,...fields}=data;
  const payload={...fields,source:params.get('origen')==='qr'?'qr':'web',service:appointment_service||'Contacto',
   contact_authorized:!!data.contact_authorized,idempotency_key:f.dataset.key,day:data.day||null,slot:data.slot||null};
  const r=await api('public-attention/',{method:'POST',body:payload});
  if(r.appointment){appointmentSuccess(r,params.get('origen')==='qr'?'formulario_remoto.html?origen=qr':undefined);return;}
  screen.innerHTML='<div class="confirmation-icon" aria-hidden="true">✓</div>'+head('Solicitud registrada con éxito')+`<p>Referencia: <strong>${esc(r.public_reference)}</strong></p>`+link('Volver al inicio','index.html');return;
 }
 case 'appointment-reschedule':
  if(!data.day||!data.slot)throw new Error('Selecciona una fecha y una hora disponibles.');
  await api('inquiries/'+data.id+'/',{method:'PATCH',body:{day:data.day,slot:data.slot}});break;
 case 'appointment-update':
  if(data.status==='Cancelada'&&!data.confirmed)throw new Error('Confirma la cancelación de la reserva.');
  await api('inquiries/'+data.id+'/',{method:'PATCH',body:{status:data.status}});break;
 case 'client':{const id=data.id;delete data.id;data.consent=!!data.consent;data.active=data.active==='true';data.agreement=data.agreement||null;await api('clients/'+(id?id+'/':''),{method:id?'PATCH':'POST',body:data});break;}
 case 'recipe':await api('prescriptions/',{method:'POST',body:new FormData(f)});break;
 case 'quote':{const id=data.id;delete data.id;data.approved=!!data.approved;data.agreement=data.agreement||null;data.prescription=data.prescription||null;data.characteristics=data.product_type==='particular'?{frame:data.frame,crystal:data.crystal,focus:data.focus}:{security_model:data.frame,security_color:data.crystal,focus:data.focus};delete data.frame;delete data.crystal;delete data.focus;await api('quotes/'+(id?id+'/':''),{method:id?'PATCH':'POST',body:data});break;}
 case 'warranty':{const id=data.id;delete data.id;await api('warranties/'+(id?id+'/':''),{method:id?'PATCH':'POST',body:data});break;}
 case 'state':if(['Cerrada','Cancelada','Disponible para retiro'].includes(data.status)&&!data.confirmed)throw new Error('Confirma este cambio de estado.');await api(data.endpoint,{method:data.endpoint.startsWith('orders/')?'POST':'PATCH',body:{status:data.status}});break;
 case 'inventory':await api('inventory/'+data.id+'/',{method:'PATCH',body:{quantity:Number(data.quantity)}});break;
 case 'settings':await api('configuration/',{method:'PATCH',body:data});break;
 case 'delivery':if(!data.accepted||!signature)throw new Error('Debe aceptar la conformidad y dibujar la firma.');{const r=await api('orders/'+review.order+'/deliver/',{method:'POST',body:{accepted:true,signature,review_token:review.review_token,pickup_proof:pickupReview?.order===review.order?pickupReview.proof:undefined,observations:data.observations}});screen.innerHTML=head('Entrega registrada')+note('La orden está entregada. El documento y su referencia quedaron guardados en el servidor.')+btn('Ver documento / PDF','file','receipts/'+r.id+'/pdf/')+link('Documentos','documentos.html');return;}
 }close();await render();message('Operación guardada en el servidor.');
 }catch(err){
  if(f.dataset.form==='inquiry'&&data.kind==='agenda'&&err.status===409){
   await refreshAppointmentCalendar();
  }
  if(f.dataset.form==='appointment-reschedule'&&err.status===409)await f.refreshCalendar();
  if(f.dataset.form==='cart-add'&&err.status===409){
   try{await f.refreshStock();}catch{/* Conserva el mensaje de la validación original. */}
  }
  if(f.dataset.form==='checkout'&&err.status===409&&!f.querySelector('[data-op=cart-refresh]')){
   f.querySelector('.form-actions').insertAdjacentHTML('beforeend',btn('Actualizar carrito','cart-refresh'));
  }
  if(f.dataset.form==='register'&&err.status===400){
   try{f.elements.challenge.value=(await api('register/')).challenge;}catch{/* Conserva la explicación del error original. */}
  }
  f.querySelector('.form-feedback').textContent=err.message;
 }finally{
  submit.disabled=false;delete f.dataset.busy;f.removeAttribute('aria-busy');
  if(f.dataset.form==='cart-add')f.updateStock();
 }
});
document.addEventListener('click',async e=>{const b=e.target.closest('[data-op]');if(!b)return;const id=b.dataset.id;try{if(b.dataset.op.startsWith('orgqr-')){await organizationQR.click(b);return;}if(b.dataset.op.startsWith('commerce-')){await commercial.click(b);return;}switch(b.dataset.op){
 case 'cart-refresh':await renderCart();break;
 case 'cart-remove':{const items=readCart();items.splice(Number(id),1);saveCart(items);await renderCart();break;}
 case 'purchase-detail':await purchaseDetail(id);break;
 case 'agreement-worker-invite':{
  const [agreement,worker]=id.split(':');
  dialog('Activar cuenta del trabajador',form('agreement-worker-invite',hidden('agreement',agreement)+hidden('id',worker)+
   note('Entrega el enlace individual al titular verificado por un canal privado.')+
   check('identity_verified','Confirmo la identidad del titular y la entrega privada del enlace.'),'Generar invitación'));break;
 }
 case 'representative-review':dialog('Validar pertenencia',form('representative-review',`<input name="id" type="hidden" value="${esc(id)}">`+select('approved','Decisión',[['true','Confirmar pertenencia'],['false','Rechazar']])+input('note','Referencia interna de la verificación')+check('identity_verified','Verifiqué la identidad y la autorización para vincular esta solicitud.')+check('confirmed','Confirmo el rechazo si elegí Rechazar.')));break;
 case 'reload':location.reload();break;
 case 'agenda-unblock':{const [day,slot]=id.split('|');await api('agenda/blocks/',{method:'POST',body:{day,...(slot?{slot}:{}),active:false}});await render();message('Bloqueo liberado.');break;}
 case 'attention-qr':await showAttentionQR();break;
 case 'qr-copy':await navigator.clipboard.writeText(id);message('Enlace copiado.');break;
 case 'qr-enlarge':document.querySelector('.attention-qr').classList.toggle('enlarged');break;
 case 'qr-print':printAttentionQR();break;
 case 'agreement-print':{
  document.body.classList.add('printing-agreement');
  const done=()=>document.body.classList.remove('printing-agreement');
  window.addEventListener('afterprint',done,{once:true});
  try{window.print();}catch(e){done();throw e;}
  break;
 }
 case 'appointment-reschedule':{
  dialog('Reagendar atención',form('appointment-reschedule','<input name="id" type="hidden" value="'+esc(id)+'">'+appointmentCalendar(false),'Guardar nueva hora'));
  const f=document.querySelector('[data-form=appointment-reschedule]');
  f.refreshCalendar=mountAppointmentCalendar(f,f.querySelector('#appointment-calendar'));
  await f.refreshCalendar();break;
 }
 case 'appointment-status':{
  const row=await api('inquiries/'+id+'/');
  const options=row.status==='En atención'?['Finalizada']:['En atención','Finalizada','No asistió'];
  dialog('Actualizar estado de la atención',form('appointment-update','<input name="id" type="hidden" value="'+esc(id)+'">'+
   select('status','Estado',options),'Guardar estado'));break;
 }
 case 'appointment-cancel':
  dialog('Cancelar reserva',form('appointment-update','<input name="id" type="hidden" value="'+esc(id)+'"><input name="status" type="hidden" value="Cancelada">'+
   check('confirmed','Confirmo la cancelación. El cupo volverá a estar disponible.'),'Cancelar reserva'));break;
 case 'inquiry-detail':{const r=await api('inquiries/'+id+'/');if(r.kind==='agenda'){dialog('Reserva '+r.public_reference,appointmentDetails(r));break;}dialog('Solicitud #'+r.id,`<dl><dt>Solicitante</dt><dd>${esc(r.name)}</dd><dt>Contacto</dt><dd>${esc(r.phone)} · ${esc(r.email||'No informado')}</dd><dt>Tipo y origen</dt><dd>${esc(r.kind)} · ${esc(r.origin_label||(r.source==='qr'?'Código QR':'Sitio web'))}</dd><dt>Recepción</dt><dd>${date(r.created_at)}</dd><dt>Atención solicitada</dt><dd>${esc(r.service)} · ${esc(r.day||'')} ${esc(r.slot||'')}</dd><dt>Motivo y observaciones</dt><dd>${esc(r.reason)}</dd><dt>Estado</dt><dd>${esc(r.status)}</dd></dl>${r.kind==='compra'?btn('Detalle de compra','purchase-detail',r.id):''}${r.agreement?`<p>Convenio ${esc(r.agreement_name||'asociado')} · ${esc(r.agreement_role)} · ${esc(r.verification_state)}</p>`:''}${r.verification_state==='pendiente'&&has('change_agreement')?(r.managed_union?link('Revisar afiliación en Sindicatos','sindicatos.html'):btn('Validar pertenencia','agreement-review',r.id)):''}${r.product?`<p>Producto de catálogo #${esc(r.product)}</p>`:''}${r.prescription&&has('view_prescription')?btn('Ver receta autorizada','file','prescriptions/'+r.prescription+'/file/'):''}${r.client?link('Revisar ficha asociada','detalle_cliente.html?cliente='+r.client):''}`);break;}
 case 'logout':{
  await guard.transition(async()=>{
   const result=await api('logout/',{method:'POST',body:{}});
   guard.accept(result.context);
  });
  location.href='index.html';
  break;
 }
 case 'particular-visit':
 case 'agreement-visit':{
  const mode=b.dataset.op==='agreement-visit'?'agreement':'visit';
  b.disabled=true;
  try{const result=await api('clients/'+id+'/'+mode+'/',{method:'POST',body:{}});message(result.detail+' '+result.public_reference);}
  finally{b.disabled=false;}
  break;
 }
 case 'agreement-new':await agreementForm();break;
 case 'agreement-edit':await agreementForm(id);break;
 case 'agreement-code':await agreementCodeDialog(id);break;
 case 'agreement-disable':dialog('Desactivar convenio',note('Las nuevas solicitudes y los beneficios quedan inactivos mientras el convenio esté desactivado.')+
  form('agreement-disable',hidden('id',id)+check('confirmed','Confirmo que deseo desactivar el convenio.'),'Desactivar convenio'));break;
 case 'agreement-code-history':{const [agreement,number]=id.split(':');await agreementCodeDialog(agreement,Number(number));break;}
 case 'agreement-qr':await showAgreementQR(id);break;
 case 'agreement-review':dialog('Validar pertenencia',form('agreement-review',`<input name="id" type="hidden" value="${esc(id)}">`+select('approved','Decisión',[['true','Aprobar'],['false','Rechazar']])+select('method','Método',[['nomina','Nómina autorizada'],['responsable','Responsable del convenio'],['presencial','Validación presencial']])+input('note','Referencia de verificación, sin datos sensibles')+check('identity_verified','Verifiqué la identidad y la autorización para vincular esta solicitud.')+check('confirmed','Confirmo el rechazo si elegí Rechazar.')));break;
 case 'request-product':await productRequestForm(id);break;

 case 'union-new':showUnionForm();break;
 case 'union-edit':{
  const u=unionAdminRows.find(row=>String(row.id)===id);
  if(!u)throw new Error('No se encontró el sindicato.');
  dialog('Editar datos institucionales',form('union-edit',hidden('id',id)+
   area('institutional_details','Datos institucionales',u.institutional_details)+
   input('starts_on','Inicio de vigencia','date',u.starts_on)+
   input('ends_on','Término de vigencia','date',u.ends_on),'Guardar datos'));
  break;
 }
 case 'union-upload':dialog('Asociar documento privado',form('union-upload',hidden('id',id)+
  input('file','PDF autorizado del convenio','file','','required accept="application/pdf,.pdf"'),'Asociar PDF'));break;
 case 'union-invite':case 'union-suspend':case 'union-activate':{
  const action=b.dataset.op.slice(6);
  const title={invite:'Reemitir invitación del representante',suspend:'Suspender sindicato',activate:'Activar sindicato'}[action];
  dialog(title,form('union-manage',hidden('id',id)+hidden('action',action)+
   (action==='activate'?check('reviewed','Revisé el documento firmado y autorizo la activación.'): '')+
   (action==='invite'?'':input('note','Referencia interna de revisión','text','','required minlength="5" maxlength="240"')),title));break;
 }
 case 'worker-disable':case 'worker-reissue':case 'worker-recovery':case 'worker-review':case 'worker-reset':case 'worker-edit':{
  const action=b.dataset.op.slice(7);
  const title={disable:'Desactivar trabajador',reissue:'Reemitir invitación',recovery:'Solicitar recuperación',
   review:'Verificar y vincular',reset:'Preparar recuperación',edit:'Editar datos administrativos'}[action];
  const actionFields=['review','reset'].includes(action)?input('note','Referencia de verificación del titular','text','','required minlength="5" maxlength="240"'):
   action==='reissue'&&has('change_union')?input('note','Referencia de verificación (obligatoria si existe una ficha previa)','text','','maxlength="240"'):
   action==='edit'?input('name','Nombre registrado','text','','maxlength="180"')+input('phone','Teléfono administrativo','tel','','maxlength="30"'):'';
  dialog(title,form('worker-manage',hidden('id',id)+hidden('action',action)+actionFields,title));break;
 }
 case 'copy-invitation':await navigator.clipboard.writeText(id);message('Enlace copiado.');break;
 case 'pickup-owner':{
  const result=await api('pickup/'+id+'/');dialog('Tus lentes están disponibles para retiro',
   `<p class="pickup-code">${esc(result.code)}</p><p>Vence el ${esc(date(result.expires_at))}.</p>`+
   note('Muestra este código al vendedor al momento del retiro.'));break;
 }
 case 'pickup-reissue':case 'pickup-revoke':
  await api('pickup/'+id+'/',{method:'POST',body:{action:b.dataset.op==='pickup-reissue'?'reissue':'revoke'}});
  pickupReview=null;await delivery(id);message('Código de retiro actualizado.');break;
 case 'product-new':await productForm();break;
 case 'product-edit':await productForm(id);break;
 case 'client-new':await clientForm();break;
 case 'client-edit':await clientForm(id);break;
 case 'recipe-new':await recipeForm();break;
 case 'quote-new':await quoteForm();break;
 case 'quote-detail':await quoteDetail(id);break;
 case 'quote-edit':await quoteForm(id);break;
 case 'convert':await api('quotes/'+id+'/convert/',{method:'POST',body:{}});await render();message('OT registrada.');break;
 case 'order-state':dialog('Actualizar pedido',form('state',`<input name="endpoint" type="hidden" value="orders/${esc(id)}/state/">`+select('status','Estado',states)+check('confirmed','Confirmo el cambio si dejo el pedido listo para retiro.')));break;
 case 'inquiry-state':dialog('Revisar solicitud',form('state',`<input name="endpoint" type="hidden" value="inquiries/${esc(id)}/">`+select('status','Estado',['Nueva','En revisión','Contactada','Cerrada','Cancelada'])+check('confirmed','Confirmo el cambio si cierro o cancelo la solicitud.')));break;
 case 'warranty-new':await warrantyForm();break;
 case 'warranty-edit':await warrantyForm(id);break;
 case 'inventory-edit':{const i=await api('inventory/'+id+'/');dialog('Actualizar cantidad',form('inventory',`<input name="id" type="hidden" value="${esc(id)}">`+input('quantity','Cantidad','number',i.quantity,'required min="0" step="1"')));break;}
 case 'clear-signature':document.getElementById('signature').clear();break;
 case 'file':await openFile(id);break;
 case 'settings':{const c=await api('configuration/');dialog('Condiciones configurables',form('settings',area('warranty_terms','Condiciones de garantía',c.warranty_terms)));break;}
 }}catch(err){message(err.message);}});
document.querySelector('[data-close-dialog]')?.addEventListener('click',close);
if(page==='dashboard'&&params.get('qr')==='1')document.addEventListener('amaru-rendered',()=>{if(has('view_inquiry'))showAttentionQR().catch(e=>message(e.message));},{once:true});
const publicHeader=document.querySelector('.public-header');
if(publicHeader)new ResizeObserver(()=>document.documentElement.style.setProperty('--public-header-height',publicHeader.offsetHeight+'px')).observe(publicHeader);
const publicToggle=document.querySelector('[data-public-menu]');
if(publicToggle){
 const nav=document.getElementById(publicToggle.getAttribute('aria-controls'));
 function setPublicMenu(open){nav.classList.toggle('open',open);publicToggle.setAttribute('aria-expanded',String(open));}
 publicToggle.addEventListener('click',()=>setPublicMenu(!nav.classList.contains('open')));
 document.addEventListener('keydown',event=>{
  if(event.key==='Escape'&&nav.classList.contains('open')&&!document.querySelector('dialog[open]')){setPublicMenu(false);publicToggle.focus();}
 });
 nav.addEventListener('click',event=>{if(event.target.closest('a[href]'))setPublicMenu(false);});
}
const staffToggle=document.querySelector('[data-menu]');
if(staffToggle){
 const nav=document.getElementById(staffToggle.getAttribute('aria-controls'));
 const app=nav.closest('.app');
 const heading=staffToggle.closest('.topbar');
 const mobile=matchMedia('(max-width: 900px)');
 const backdrop=document.createElement('div');
 backdrop.className='staff-menu-backdrop';
 backdrop.hidden=true;
 backdrop.setAttribute('aria-hidden','true');
 app.append(backdrop);
 const key='amaru-staff-menu-collapsed';
 let collapsed=false;
 try{collapsed=localStorage.getItem(key)==='true';}catch{}
 let drawer=false;
 const resize=new ResizeObserver(()=>{
  app.style.setProperty('--staff-menu-top',heading.offsetHeight+'px');
  document.documentElement.style.setProperty('--public-header-height',heading.offsetHeight+'px');
 });
 resize.observe(heading);
 function apply(){
  app.classList.toggle('menu-collapsed',!mobile.matches&&collapsed);
  nav.classList.toggle('open',mobile.matches&&drawer);
  backdrop.hidden=!(mobile.matches&&drawer);
  const expanded=mobile.matches?drawer:!collapsed;
  nav.inert=!expanded;
  staffToggle.setAttribute('aria-expanded',String(expanded));
  staffToggle.textContent=expanded?'Ocultar menú':'Mostrar menú';
 }
 function closeDrawer(restoreFocus){
  if(!drawer)return;
  drawer=false;
  apply();
  if(restoreFocus)staffToggle.focus();
 }
 function links(){return [...nav.querySelectorAll('a[href], summary')].filter(a=>!a.hidden&&a.getClientRects().length);}
 staffToggle.addEventListener('click',()=>{
  if(mobile.matches){
   if(drawer){closeDrawer(true);return;}
   drawer=true;apply();links()[0]?.focus();
  }else{
   collapsed=!collapsed;
   try{localStorage.setItem(key,String(collapsed));}catch{}
   apply();
  }
 });
 backdrop.addEventListener('click',()=>closeDrawer(true));
 mobile.addEventListener('change',()=>{
  const inside=nav.contains(document.activeElement);
  drawer=false;apply();
  if(inside&&nav.inert)staffToggle.focus();
 });
 nav.addEventListener('click',event=>{if(event.target.closest('a[href]'))closeDrawer(true);});
 document.addEventListener('keydown',event=>{
  if(!drawer||document.querySelector('dialog[open]'))return;
  if(event.key==='Escape'){event.preventDefault();closeDrawer(true);}
  if(event.key==='Tab'){
   const controls=[staffToggle,...links()];
   const index=controls.indexOf(document.activeElement);
   event.preventDefault();
   controls[(index+(event.shiftKey?-1:1)+controls.length)%controls.length].focus();
  }
 });
 apply();
}

function groupStaffNavigation(nav){
 const groups=[
  ['Atención y clientes',['clientes.html','solicitudes.html','recetas.html']],
  ['Ventas y pedidos',['cotizaciones.html','pagos.html','ordenes.html','recepcion.html','retiro.html','documentos.html','garantias.html']],
  ['Convenios y sindicatos',['convenios.html','sindicatos.html','beneficios.html']],
  ['Productos e inventario',['catalogo.html?gestion=1','inventario.html']],
  ['Administración',['/admin/','/auditoria/']],
 ];
 const links=new Map([...nav.querySelectorAll('a:not([hidden])')].map(a=>[a.getAttribute('href'),a]));
 for(const [label,routes] of groups){
  const items=routes.map(route=>links.get(route)).filter(Boolean);
  if(!items.length)continue;
  const group=document.createElement('details'),title=document.createElement('summary');
  group.className='staff-nav-group';title.textContent=label;
  group.open=items.some(a=>a.matches('[aria-current="page"]'));
  group.append(title,...items);nav.append(group);
 }
}

function updateCartCount(){
 const cart=document.querySelector('#public-nav a[href="carrito.html"]');
 const quantity=readCart().reduce((total,row)=>total+row.quantity,0);
 if(cart)cart.textContent=quantity?'Carrito ('+quantity+')':'Carrito';
}

function accountRoleName(){
 if(session.organization_name&&session.role_label===session.display_name)return session.organization_name;
 return session.organization_name?session.role_label+' · '+session.organization_name:session.role_label;
}

function identityLabel(){
 const role=accountRoleName();
 return '<span class="session-identity"><strong>'+esc(session.display_name)+'</strong>'+
  (role&&role!==session.display_name?'<small>'+esc(role)+'</small>':'')+'</span>';
}

function workAccountLinks(){
 if(session.staff){
  const links=[link('Panel del personal','dashboard.html')];
  if(session.django_admin)links.push(link('Administración del sistema','/admin/'));
  return links;
 }
 if(session.union||session.representative)return [link('Acceso de representantes','representante.html')];
 return [];
}

function showPublicAccount(){
 const container=document.querySelector('[data-account-nav]');
 if(!container)return;
 updateCartCount();
 if(!session.authenticated)return;
 if(!session.has_benefits&&!session.union&&!session.representative&&!session.staff){
  document.querySelector('[data-convenios-nav]')?.remove();
 }
 const workLinks=workAccountLinks();
 const accountLinks=[link('Mi perfil','consulta.html?vista=perfil'),...workLinks];
 if(!workLinks.length){
  accountLinks.push(link('Mis pedidos','consulta.html'));
  if(session.client_active){
   accountLinks.push(link('Mis cotizaciones','consulta.html?vista=perfil#mis-cotizaciones'),link('Mis pagos','pagos.html'));
   if(session.has_benefits)accountLinks.push(link('Mis beneficios','mis_beneficios.html'));
  }
 }
 accountLinks.push(link('Cambiar contraseña','/mi-cuenta/contrasena/'),btn('Cerrar sesión','logout'));
 container.innerHTML=identityLabel()+'<details class="account-menu"><summary>Mi cuenta</summary><div class="account-links">'+
  '<p>Hola, '+esc(session.display_name)+'</p>'+accountLinks.join('')+'<small>'+guard.shared+'</small></div></details>';
 const menu=container.querySelector('details');
 document.addEventListener('click',event=>{if(menu.open&&!menu.contains(event.target))menu.open=false;});
 menu.addEventListener('keydown',event=>{if(event.key==='Escape'){menu.open=false;menu.querySelector('summary').focus();}});
}
(async()=>{try{
 session=await api('session/');csrf=session.csrf;
 if(session.authenticated)document.querySelector('[data-signup-nav]')?.remove();
 showPublicAccount();
 const staffNav=document.querySelector('.sidebar nav');
 if(staffNav){
  const items=[
   [has('view_transferpayment'),'Pagos y comprobantes','pagos.html'],
   [has('view_agreementbenefit'),'Beneficios','beneficios.html'],
   [session.client_id||session.union,'Mis beneficios','mis_beneficios.html'],
   [session.client_id&&!has('view_transferpayment'),'Mis pagos','pagos.html'],
   [has('view_agreement'),'Convenios','convenios.html'],
   [has('change_union'),'Sindicatos','sindicatos.html'],
   [has('view_product'),'Administrar catálogo','catalogo.html?gestion=1'],
   [has('add_receipt'),'Validar retiro','retiro.html'],
   [session.django_admin,'Administración del sistema','/admin/'],
   [has('view_audit'),'Bitácora','/auditoria/'],
  ];
  for(const [allowed,label,route] of items){
   if(!allowed)continue;
   const a=document.createElement('a');
   a.href=route;a.className='nav-link';
   const dot=document.createElement('span');
   dot.className='nav-dot';dot.setAttribute('aria-hidden','true');
   a.append(dot,label);
   if(route===(page==='catalogo'&&params.get('gestion')==='1'?'catalogo.html?gestion=1':page+'.html')){a.classList.add('active');a.setAttribute('aria-current','page');}
   staffNav.append(a);
  }
  if(['catalogo','convenios','sindicatos','beneficios','pagos','mis_beneficios'].includes(page)){
   for(const a of staffNav.querySelectorAll('[aria-current="page"]')){
    const activeRoute=page==='catalogo'?'catalogo.html?gestion=1':page+'.html';
    if(a.getAttribute('href')!==activeRoute){a.removeAttribute('aria-current');a.classList.remove('active');}
   }
  }
 }
 const navigation={clientes:'view_client',recetas:'view_prescription',cotizaciones:'view_quote',ordenes:'view_order',recepcion:'add_receipt',documentos:'view_receipt',solicitudes:'view_inquiry',garantias:'view_warranty',inventario:'view_inventory'};
 document.querySelectorAll('.sidebar a[href]').forEach(a=>{const route=a.getAttribute('href').split('.')[0];if(navigation[route]&&!has(navigation[route]))a.hidden=true;});
 if(staffNav&&Object.values(navigation).some(has))groupStaffNavigation(staffNav);
 if(session.authenticated&&!has('view_order')&&['recepcion','documentos'].includes(page)){
  const side=document.querySelector('.sidebar');if(side)side.hidden=true;
  const app=document.querySelector('.app');if(app)app.style.display='block';
  const topbar=document.querySelector('.topbar');if(topbar)topbar.innerHTML=link('Mis pedidos','consulta.html')+link('Mis documentos','documentos.html');
 }
 const top=document.querySelector('.topbar');
 if(session.authenticated)top?.insertAdjacentHTML('beforeend',identityLabel()+(session.union||session.representative?link('Acceso de representantes','representante.html'):'')+
  (session.mining?link('Lentes mineros','catalogo.html?scope=mining'):'')+btn('Cerrar sesión','logout'));
 await render();document.dispatchEvent(new Event('amaru-rendered'));
}catch(e){error(e);}finally{delete document.documentElement.dataset.amaruStarting;document.documentElement.dataset.amaruReady='true';}})();
})();
