/* El contexto vincula la pantalla con su sesión. La cookie y los permisos siguen en Django. */
(() => {
 'use strict';
 const meta=document.querySelector('meta[name="amaru-session-context"]');
 if(!meta?.content)return;
 const key='amaru-tab-context';
 const field='amaru_context';
 const header='X-Amaru-Session';
 const shared='Las pestañas del mismo perfil comparten el inicio y el cierre de sesión.';
 const channel=typeof BroadcastChannel==='function'?new BroadcastChannel('amaru-auth-events'):null;
 let context=meta.content,blocked=false,checking=false,transitioning=false,timer;
 const read=()=>{try{return sessionStorage.getItem(key);}catch{return null;}};
 const remember=value=>{try{sessionStorage.setItem(key,value);}catch{}};

 function clearPurchase(){
  try{
   sessionStorage.removeItem('amaru-cart');
   sessionStorage.removeItem('amaru-checkout-attempt');
  }catch{}
 }

 function stop(){
  if(blocked)return;
  blocked=true;
  clearInterval(timer);
  clearPurchase();
  channel?.postMessage('changed');
  // Sustituye la pantalla completa para descartar formularios, archivos y datos de la cuenta anterior.
  const card=document.createElement('main');
  card.className='session-conflict';
  const title=document.createElement('h1');
  title.textContent='La sesión cambió o venció';
  title.tabIndex=-1;
  const explanation=document.createElement('p');
  explanation.textContent='Detuvimos esta pestaña y descartamos el formulario y el carrito que estaban abiertos. '+shared;
  const resume=document.createElement('button');
  resume.type='button';
  resume.className='button primary';
  resume.textContent='Cargar sesión actual';
  resume.addEventListener('click',()=>{
   try{sessionStorage.removeItem(key);}catch{}
   // Una página enviada por POST se recupera con GET, sin reenviar datos.
   location.replace(location.href);
  });
  card.append(title,explanation,resume);
  document.body.replaceChildren(card);
  document.title=title.textContent+' | Ópticas Amaru';
  title.focus();
 }

 function headers(values={}){
  return {...values,[header]:context};
 }

 function resource(path){
  if(typeof path!=='string'||!/^\/(api|archivos)\//.test(path))return path;
  const url=new URL(path,location.origin);
  if(url.origin!==location.origin)return path;
  url.searchParams.set(field,context);
  return url.pathname+url.search+url.hash;
 }

 function accept(next,{keepCart=false}={}){
  if(!keepCart)clearPurchase();
  context=next;
  remember(next);
  channel?.postMessage('changed');
 }

 async function transition(action){
  transitioning=true;
  try{return await action();}
  finally{transitioning=false;}
 }

 async function refresh(){
  if(blocked||checking||transitioning||document.hidden)return;
  checking=true;
  const expected=context;
  try{
   const response=await fetch('/api/session-context/',{headers:headers(),credentials:'same-origin',cache:'no-store'});
   if(response.headers.get('X-Amaru-Session-Changed')==='1'&&expected===context&&!transitioning)stop();
  }catch{
   // La API sigue comprobando el contexto cuando vuelve la conexión.
  }finally{checking=false;}
 }

 window.AmaruSession={
  headers,resource,accept,transition,stop,shared,
  get context(){return context;},
  get blocked(){return blocked;},
 };
 const previous=read();
 if(previous&&previous!==context){stop();return;}
 if(!previous)clearPurchase();
 remember(context);

 // Django Admin y las vistas de formulario clásico envían la misma huella en su POST.
 addEventListener('submit',event=>{
  const form=event.target;
  if(blocked){event.preventDefault();return;}
  if(form.method!=='post'||new URL(form.action,location.href).origin!==location.origin)return;
  let input=form.elements.namedItem(field);
  if(!input){
   input=document.createElement('input');
   input.type='hidden';
   input.name=field;
   form.append(input);
  }
  input.value=context;
 },true);
 // El selector de usuarios de Django Admin realiza búsquedas asíncronas.
 window.django?.jQuery?.ajaxPrefilter((options,original,request)=>{
  const url=new URL(options.url,location.href);
  if(url.origin!==location.origin||url.pathname!=='/admin/autocomplete/')return;
  request.setRequestHeader(header,context);
  request.fail(()=>{if(request.getResponseHeader('X-Amaru-Session-Changed')==='1')stop();});
 });
 channel?.addEventListener('message',refresh);
 window.addEventListener('focus',refresh);
 window.addEventListener('pageshow',refresh);
 document.addEventListener('visibilitychange',refresh);
 timer=setInterval(refresh,15000);
})();
