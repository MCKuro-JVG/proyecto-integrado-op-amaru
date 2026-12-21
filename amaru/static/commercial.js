/* Interfaz comercial. Django calcula importes, permisos y existencias. */
window.AmaruCommercial=function(ctx){
 'use strict';
 const {api,esc,head,panel,input,select,area,check,form,table,btn,link,note,currency,date,dialog,close,message,has,session,screen,params,pages,list}=ctx;
 const hidden=(name,value)=>`<input type="hidden" name="${name}" value="${esc(value)}">`;
 const paymentStates=[['','Todos'],['pending','Pendiente de pago'],['submitted','Comprobante enviado'],['review','En revisión'],['approved','Pago aprobado'],['rejected','Pago rechazado'],['cancelled','Cancelado']];
 const benefitTypes=[['percent','Descuento porcentual'],['fixed','Descuento fijo'],['price','Precio preferencial unitario'],['catalog','Catálogo exclusivo'],['mining','Lentes mineros'],['family','Cargas familiares'],['evaluation','Evaluación visual'],['contribution','Aporte de organización'],['other','Otro']];
 const tabs=[['resumen','Resumen'],['productos','Productos'],['variantes','Variantes'],['brands','Marcas'],['product-models','Modelos'],['stock-categories','Categorías'],['suppliers','Proveedores'],['entry','Entradas'],['exit','Salidas'],['adjustment','Ajustes'],['historial','Kardex'],['alertas','Alertas'],['reportes','Reportes']];
 const managed={brands:['Marcas','brand'], 'product-models':['Modelos','productmodel'], 'stock-categories':['Categorías','stockcategory'],suppliers:['Proveedores','supplier']};
 // Solo se traducen los textos exactos de los registros iniciales. Conservamos los originales.
 const itemLabels=new Map([
  ...['DISP','BAJO','CERO'].map(code=>['DEMO · Accesorio ficticio '+code,'Accesorio '+code]),
  ...['Lentes particulares','Lentes de seguridad','Cristales','Lentes particulares Niebla','Armazón particular Trébol'].map(name=>['DEMO · '+name,name])
 ]);
 const itemLabel=value=>itemLabels.get(value)??value;
 const benefitLabels=new Map([['DEMO · Aporte ficticio','Aporte del convenio'],['DEMO · Descuento 10 %','Descuento 10 %']]);
 const reviewLabels=new Map([
  ['Revisión ficticia preparada para demostración académica.','Revisión registrada sin movimiento de fondos.'],
  ['Comprobante académico recibido para revisión.','Comprobante recibido para revisión.']
 ]);
 const reviewLabel=value=>reviewLabels.get(value)??value;
 const movementLabels=new Map([
  ['Stock ficticio para demostración académica','Saldo inicial de inventario'],
  ['Saldo inicial ficticio','Saldo inicial de inventario'],['Salida ficticia por muestra','Salida de inventario']
 ]);
 const chosen=(key)=>params.get(key)||'';
 let currentPayment=null;
 const checkoutSteps=stage=>'<ol class="checkout-steps" aria-label="Etapas de compra">'+['Carrito','Transferencia','Comprobante'].map((label,index)=>'<li '+(index+1===stage?'aria-current="step"':'')+'><span>'+ (index+1)+'</span>'+label+'</li>').join('')+'</ol>';
 async function checkoutPage(id){await paymentDetail(id,false,true);}
 async function myPayments(){
  const data=await api('payments/');
  return panel('Mis compras y pagos',note('El comprobante se revisa antes de aprobar el pago. Puedes retomar aquí un pago iniciado desde el carrito.')+
   table(['Folio / Productos','Fecha','Total','Estado del pedido','Estado del pago','Observaciones','Acciones'],data.results.map(p=>[
    esc(p.folio)+'<br>'+p.items.map(i=>esc(itemLabel(i.name))+' × '+i.quantity).join('<br>'),esc(date(p.created_at)),currency(p.amount),esc(p.order?p.order.folio+' · '+p.order.state:'Pendiente de aprobación del pago'),esc(p.state_label),esc(reviewLabel(p.history.at(-1)?.observations)||'Sin observaciones'),
    link('Ver pago y comprobantes','carrito.html?pago='+p.id)+(p.vouchers.length?link('Descargar último comprobante',p.vouchers.at(-1).url+'?presentacion=1'):'')]))+
   (data.next?link('Ver todos mis pagos','pagos.html'):''));
 }
 const options=rows=>rows.map(r=>[r.id,r.name]);
 const actionBar=body=>'<div class="actions commercial-actions">'+body+'</div>';
 const controls=(brands,categories,suppliers)=>form('commerce-stock-search',hidden('vista',chosen('vista')||'productos')+
  input('q','Buscar por ID, SKU, código de barras, nombre, marca, modelo, categoría o proveedor','search',chosen('q'),'maxlength="180" autocomplete="off"')+
  select('stock','Disponibilidad',[['','Todas'],['available','Disponible'],['low','Stock bajo'],['empty','Agotado'],['inconsistent','Inconsistente']],chosen('stock'))+
  select('active','Estado',[['','Todos'],['true','Activo'],['false','Inactivo']],chosen('active'))+
  select('brand','Marca',[['','Todas'],...options(brands)],chosen('brand'))+
  select('category_id','Categoría',[['','Todas'],...options(categories)],chosen('category_id'))+
  select('supplier','Proveedor',[['','Todos'],...options(suppliers)],chosen('supplier')),'Buscar');

 async function benefitsPage(own=false){
  const data=await api(own?'my-benefits/':'benefits/?'+new URLSearchParams([...params].filter(([k])=>['agreement','page'].includes(k))));
  const rows=own?data:data.results;
  screen.innerHTML=head(own?'Mis beneficios':'Beneficios del convenio',own?'Condiciones disponibles según tu afiliación y la vigencia del convenio.':'Configura las condiciones autorizadas de cada organización.')+
   (own?'':actionBar(link('Volver a convenios','convenios.html')+(has('add_agreementbenefit')?btn('Crear beneficio','commerce-benefit-new',chosen('agreement')):'')))+
   note('Los descuentos monetarios se calculan en el servidor. Se utiliza el beneficio de mayor descuento, sin acumulación.')+
   '<div class="cards">'+rows.map(b=>panel(b.name,`<p>${esc(b.agreement_name)}</p><p>${esc(b.description)}</p><p>${esc(benefitTypes.find(t=>t[0]===b.kind)?.[1])} ${b.value!=null?esc(b.kind==='percent'?b.value+' %':currency(b.value)):''}</p><p>Vigencia: ${esc(b.starts_on||'Sin inicio')} a ${esc(b.ends_on||'Sin término')}</p><p>${esc(b.conditions)}</p>`+
    (own?'':`<p>${b.active?'Activo':'Inactivo'}</p>`+(has('change_agreementbenefit')?btn('Editar beneficio','commerce-benefit-edit',b.id):'')))).join('')+'</div>'+
   (!rows.length?note('No hay beneficios disponibles para esta vista.'):'')+(own?'':pages(data));
 }
 async function benefitForm(id,agreement){
  const [b,agreements,categories,products]=await Promise.all([id?api('benefits/'+id+'/'):Promise.resolve({agreement}),api('agreements/'),api('stock-categories/'),api('catalog-management/')]);
  dialog(id?'Editar beneficio':'Crear beneficio',note('Usa las condiciones aprobadas por la óptica.')+
   form('commerce-benefit',hidden('id',id||'')+input('name','Nombre','text',b.name)+select('agreement','Convenio',options(agreements.results),b.agreement)+
    area('description','Descripción',b.description)+select('kind','Tipo de beneficio',benefitTypes,b.kind)+input('value','Porcentaje o monto CLP','number',b.value??'','min="0" max="999999999" step="0.01"')+
    select('role','Beneficiarios',[['all','Titular y cargas'],['titular','Titular'],['carga','Carga familiar']],b.role||'all')+
    select('category','Categoría aplicable',[['','Todas'],...options(categories.results)],b.category)+
    '<div class="field wide"><label for="benefit-products">Productos aplicables (sin selección, todos)</label><select id="benefit-products" name="products" multiple>'+products.results.map(p=>'<option value="'+p.id+'" '+(b.products?.includes(p.id)?'selected':'')+'>'+esc(p.name)+'</option>').join('')+'</select></div>'+
    input('starts_on','Fecha de inicio','date',b.starts_on,'')+input('ends_on','Fecha de término','date',b.ends_on,'')+area('conditions','Condiciones de utilización',b.conditions)+
    select('active','Estado',[['false','Inactivo'],['true','Activo']],String(b.active??false))+
    select('public_visible','Publicación en QR de consultas',[['false','Privado: no publicar'],['true','Autorizado para mostrar públicamente']],String(b.public_visible??false))));
 }

 async function inventoryPage(){
  const view=chosen('vista')||'resumen';
  screen.innerHTML=head('Inventario','Administra existencias, variantes y movimientos registrados.')+
   '<nav class="actions inventory-tabs" aria-label="Secciones de inventario">'+tabs.filter(([v])=>v!=='productos'||has('view_product')).map(([v,l])=>`<a class="button soft" ${view===v?'aria-current="page"':''} href="inventario.html?vista=${v}">${l}</a>`).join('')+'</nav>';
  if(managed[view]){
   const [title,model]=managed[view],data=await list(view+'/');
   screen.innerHTML+=panel(title,(has('add_'+model)?btn('Crear '+title.toLowerCase(),'commerce-master-new',view):'')+
    table(['Nombre','Detalle','Estado','Acciones'],data.results.map(r=>[esc(r.name),esc(r.brand_name||r.contact||r.rut||''),r.active?'Activo':'Inactivo',has('change_'+model)?btn('Editar','commerce-master-edit',view+':'+r.id):''])))+pages(data);return;
  }
  if(view==='historial'){
   const query=new URLSearchParams([...params].filter(([k])=>['item','kind','desde','hasta'].includes(k)));
   const data=await list('stock-movements/?'+query);
   screen.innerHTML+=panel('Historial de movimientos',form('commerce-movement-search',input('item','ID de artículo','number',chosen('item'),'min="1"')+
    select('kind','Movimiento',[['','Todos'],['entry','Entrada'],['exit','Salida'],['adjustment','Ajuste']],chosen('kind'))+input('desde','Desde','date',chosen('desde'),'')+input('hasta','Hasta','date',chosen('hasta'),''),'Buscar')+
    table(['Fecha','Producto / SKU','Movimiento','Entrada','Salida','Stock anterior','Stock final','Referencia','Responsable','Motivo'],data.results.map(m=>[
     esc(date(m.created_at)),esc(m.name)+'<br>'+esc(m.display_sku||m.sku),esc({entry:'Entrada',exit:'Salida',adjustment:'Ajuste'}[m.kind]||m.kind),m.delta>0?m.delta:'—',m.delta<0?-m.delta:'—',m.before,m.after,esc(m.reference),esc(m.actor_name),esc(m.display_sku!==m.sku?movementLabels.get(m.reason)??m.reason:m.reason)])))+pages(data);return;
  }
  if(view==='resumen'){
   const [s,recent]=await Promise.all([api('stock/summary/'),has('view_stockmovement')?api('stock-movements/'):null]);
   const values=[['Productos',s.products],['Unidades físicas',s.physical],['Disponibles',s.available],['Reservadas',s.reserved],['Stock bajo',s.low],['Agotados',s.empty],['Inconsistencias',s.inconsistent]];
   if(s.value!==undefined)values.push(['Valor a costo',currency(s.value)]);
   screen.innerHTML+='<div class="stats">'+values.map(([l,n])=>`<article class="stat"><div>${l}</div><strong>${esc(n)}</strong></article>`).join('')+'</div>'+
    (recent?panel('Movimientos recientes',table(['Fecha','Producto','Tipo','Cantidad','Stock final'],recent.results.slice(0,8).map(m=>[esc(date(m.created_at)),esc(m.name),esc({entry:'Entrada',exit:'Salida',adjustment:'Ajuste'}[m.kind]||m.kind),m.delta,m.after]))):'')+
    note('Las reservas vencidas dejan de bloquear existencias. Las aprobadas se conservan hasta entrega o revisión administrativa.');return;
  }
  if(view==='reportes'){
   screen.innerHTML+=panel('Reportes de existencias',link('Descargar inventario CSV','/api/stock/report/')+link('Consultar Kardex','inventario.html?vista=historial')+note('El CSV muestra existencias físicas, reservadas, disponibles y mínimas.'));return;
  }
  if(view==='productos'&&has('view_product')){
   const data=await list('catalog-management/?'+new URLSearchParams({q:chosen('q')}));
   screen.innerHTML+=panel('Productos del catálogo',
    form('commerce-stock-search',hidden('vista','productos')+input('q','Nombre o SKU del producto','search',chosen('q'),''),'Buscar productos')+
    actionBar(link('Administrar catálogo','catalogo.html?gestion=1')+link('Ver variantes','inventario.html?vista=variantes'))+
    table(['ID','Producto','SKU','Marca','Modelo','Precio de venta','Estado'],data.results.map(p=>[
     p.id,esc(p.name),esc(p.display_sku||p.sku),esc(p.brand_name||'—'),esc(p.model_name||'—'),p.reference_price==null?'Por confirmar':currency(p.reference_price),
     p.active?'Activo':'Inactivo'])))+pages(data);return;
  }
  const query=new URLSearchParams([...params].filter(([k])=>['q','stock','active','brand','category_id','supplier'].includes(k)));
  if(view==='alertas'&&!query.get('stock'))query.set('stock','low');
  const [data,brands,categories,suppliers]=await Promise.all([list('stock/?'+query),api('brands/'),api('stock-categories/'),api('suppliers/')]);
  screen.innerHTML+=panel('Buscar existencias',controls(brands.results,categories.results,suppliers.results)+(view==='alertas'?link('Ver agotados','inventario.html?vista=alertas&stock=empty'):'')+link('Limpiar filtros','inventario.html?vista='+view));
  if(view==='variantes')screen.innerHTML+=actionBar((has('view_product')?link('Administrar catálogo','catalogo.html?gestion=1'):'')+(has('add_productvariant')?btn('Crear variante inventariable','commerce-variant-new'):''));
  const canMove=has('add_stockmovement');
  screen.innerHTML+=panel('Existencias',table(['Identificadores','Producto / Variante','Marca / Modelo','Categoría / Proveedor','Ubicación / Precios','Físico','Reservado','Disponible','Mínimo','Estado','Acciones'],data.results.map(r=>[
   'Artículo '+r.id+(r.product_id?' · Producto '+r.product_id:'')+'<br>SKU '+esc(r.display_sku||r.sku||'—')+'<br>Barras '+esc(r.barcode||'—'),
   esc(r.product_name||r.name)+'<br><small>'+esc([r.display_product_code||r.product_code,r.variant_label,r.color,r.size].filter(Boolean).join(' · '))+'</small>',
   esc([r.brand_name,r.model_name].filter(Boolean).join(' · ')),esc([r.category_name,r.supplier_name].filter(Boolean).join(' · ')),
   esc(r.location||'—')+'<br>'+ (r.sale_price==null?'Precio por confirmar':'Venta '+currency(r.sale_price))+
    (r.unit_cost!=null?'<br>Costo '+currency(r.unit_cost):''),r.quantity,r.reserved,r.available,r.minimum,
   r.deficit?'Inconsistente · déficit de '+r.deficit:!r.active?'Inactivo':r.available===0?'Agotado':r.available<=r.minimum?'Stock bajo':'Disponible',
   actionBar((canMove?btn(['entry','exit','adjustment'].includes(view)?{entry:'Registrar entrada',exit:'Registrar salida',adjustment:'Ajustar stock'}[view]:'Registrar movimiento','commerce-move',r.id+':'+view):'')+
    (has('change_inventory')?btn('Configurar','commerce-stock-config',r.id):'')+
    (r.variant?link('Imprimir etiqueta','/api/stock/'+r.id+'/label/'):'')+link('Kardex','inventario.html?vista=historial&item='+r.id))])))+pages(data);
 }
 async function masterForm(route,id){
  const row=id?await api(route+'/'+id+'/'):{};
  let body=hidden('route',route)+hidden('id',id||'')+input('name','Nombre','text',row.name)+select('active','Estado',[['true','Activo'],['false','Inactivo']],String(row.active??true));
  if(route==='product-models'){const brands=await api('brands/');body+=select('brand','Marca',options(brands.results),row.brand);}
  if(route==='suppliers')body+=input('rut','RUT','text',row.rut,'')+input('phone','Teléfono','tel',row.phone,'')+input('email','Correo','email',row.email,'')+input('address','Dirección','text',row.address,'')+input('contact','Contacto','text',row.contact,'')+area('notes','Observaciones',row.notes);
  dialog(id?'Editar registro':'Crear registro',form('commerce-master',body));
 }
 async function variantForm(){
  const [products,suppliers]=await Promise.all([api('catalog-management/'),api('suppliers/')]);
  dialog('Crear variante inventariable',note('La cantidad inicial se registra después en Entradas. El SKU identifica esta variante y el código de barras es un dato independiente.')+
   form('commerce-variant',select('product','Producto',options(products.results))+input('label','Variante (vacío para modelo único)','text','','maxlength="80"')+
    input('sku','SKU de variante','text','','required maxlength="60"')+input('barcode','Código de barras (opcional)','text','','maxlength="80"')+
    select('supplier','Proveedor',[['','Sin proveedor'],...options(suppliers.results)])+input('color','Color','text','','maxlength="80"')+input('size','Tamaño','text','','maxlength="60"')+
    input('image','Fotografía JPG o PNG de esta variante','file','','accept="image/jpeg,image/png"')));
 }
 async function movementForm(id,view){
  const [item,suppliers]=await Promise.all([api('stock/'+id+'/'),api('suppliers/')]);
  const kinds=[['entry','Entrada'],['exit','Salida'],['adjustment','Ajuste físico']];
  dialog('Registrar movimiento',note(item.name+' · Físico '+item.quantity+' · Reservado '+item.reserved+' · Disponible '+item.available)+
   form('commerce-move',hidden('id',id)+hidden('operation',crypto.randomUUID())+select('kind','Tipo',kinds,kinds.some(([v])=>v===view)?view:'entry')+
    input('quantity','Cantidad (en ajuste, stock físico contado)','number','','required min="0" max="1000000" step="1"')+
    select('supplier','Proveedor',[['','No corresponde'],...options(suppliers.results)])+
    (has('change_transferconfiguration')?input('unit_cost','Costo unitario CLP (entrada)','number','','min="0" step="1"'):'')+
    input('reference','Documento o pedido de referencia','text','','maxlength="180"')+
    input('reason','Motivo obligatorio','text','','required minlength="5" maxlength="240"')));
 }
 async function stockConfig(id){
  const row=await api('stock/'+id+'/');
  const variant=row.variant?await api('variants/'+row.variant+'/'):null;
  dialog('Configurar existencias',form('commerce-stock-config',hidden('id',id)+input('minimum','Stock mínimo','number',row.minimum,'required min="0" step="1"')+
    input('location','Ubicación física','text',row.location,'maxlength="120"')+area('notes','Observaciones',row.notes)+
    (variant?hidden('variant',variant.id)+input('barcode','Código de barras','text',variant.barcode,'maxlength="80"')+select('active','Estado de variante',[['true','Activa'],['false','Inactiva']],String(variant.active))+
    input('image','Reemplazar fotografía JPG o PNG','file','','accept="image/jpeg,image/png"'):'')));
 }
 async function paymentsPage(){
  if(params.get('pago')){await paymentDetail(params.get('pago'),false);return;}
  const query=new URLSearchParams([...params].filter(([k])=>['q','rut','folio','desde','hasta','state'].includes(k)));
  const data=await list('payments/?'+query);
  if(!has('view_transferpayment')){
   screen.innerHTML=head('Mis pagos','Consulta cada compra, sus comprobantes y el estado de revisión.')+
    link('Seguir comprando','catalogo.html')+panel('Historial de compras',table(
     ['Folio / Productos','Fecha','Total','Pedido','Pago','Observaciones','Comprobantes'],data.results.map(p=>[
      esc(p.folio)+'<br>'+p.items.map(item=>esc(itemLabel(item.name))+' × '+item.quantity).join('<br>'),
      esc(date(p.created_at)),currency(p.amount),esc(p.order?.state||'Pendiente de aprobación'),
      esc(p.state_label),esc(reviewLabel(p.history.at(-1)?.observations)||'—'),
      link('Ver pago y comprobantes','carrito.html?pago='+p.id)+
       (p.vouchers.length?link('Descargar último comprobante',p.vouchers.at(-1).url+'?presentacion=1'):'')])) )+pages(data);
   return;
  }
  screen.innerHTML=head(has('view_transferpayment')?'Pagos y comprobantes':'Mis pagos','Las transferencias bancarias no están habilitadas.')+
   note('Revisa los comprobantes enviados para registrar el resultado del pago.')+
   (has('change_transferconfiguration')?btn('Configurar transferencia y reservas','commerce-bank'):'')+
   panel('Buscar pagos',form('commerce-payment-search',input('q','Nombre o referencia de pago','search',chosen('q'),'')+input('rut','RUT del cliente','text',chosen('rut'),'')+
    input('folio','Folio de cotización o pedido','text',chosen('folio'),'')+input('desde','Fecha desde','date',chosen('desde'),'')+input('hasta','Fecha hasta','date',chosen('hasta'),'')+
   select('state','Estado',[...paymentStates,['for_review','Por revisar']],chosen('state')),'Buscar')+link('Limpiar filtros','pagos.html'))+
   panel('Pagos registrados',table(['Referencia / Cotización','Cliente / RUT','Convenio','Monto esperado','Declarado','Fecha','Estado','Acciones'],data.results.map(p=>[
    esc(p.reference)+'<br>'+esc(p.folio),esc(p.client_name)+'<br>'+esc(p.rut),esc(p.agreement||'Particular'),currency(p.amount),p.vouchers.length?currency(p.vouchers.at(-1).declared_amount):'—',
    esc(date(p.created_at)),esc(p.state_label),link('Ver pago y comprobantes','pagos.html?pago='+p.id)])))+pages(data);
 }
 // Los pagos conservan su configuración original. Estos valores no son datos bancarios.
 function bankValue(key,value){
  const disabled={
   recipient:['Ópticas Amaru · DEMOSTRACIÓN','Ópticas Amaru'],
   bank:['Banco ficticio · SIN OPERACIÓN','Banco no habilitado'],
   account_type:['Cuenta de demostración','Cuenta no operativa'],
   account_number:['DEMO-NO-OPERATIVA','No disponible'],
   holder_rut:['DEMO-SIN-RUT-BANCARIO','No informado']
  };
  return disabled[key]&&value===disabled[key][0]?disabled[key][1]:value;
 }
 async function paymentDetail(id,modal=true,checkout=false){
  const p=await api('payments/'+id+'/');currentPayment=p;
  const bankLabels={recipient:'Titular',bank:'Banco',account_type:'Tipo de cuenta',account_number:'Número de cuenta',holder_rut:'RUT del titular',email:'Correo'};
  const bankRows=Object.entries(bankLabels).map(([key,label])=>[label,bankValue(key,p.bank[key])]).filter(([,value])=>value);
  bankRows.push(['Referencia de pago',p.reference]);
  const copyIcon=(label,value)=>`<button type="button" class="button soft button-compact copy-button" data-op="commerce-copy" data-id="${esc(value)}" aria-label="Copiar ${esc(label.toLowerCase())}" title="Copiar ${esc(label.toLowerCase())}"><span aria-hidden="true" class="copy-icon"></span></button>`;
  const copyText=[...bankRows,['Monto total (CLP)',p.amount]].map(([label,value])=>`${label}: ${value}`).join('\n');
  let body=(checkout?checkoutSteps(['pending','rejected'].includes(p.state)?2:3):'')+note('Esta cuenta no está habilitada. No realices transferencias a esta cuenta.')+
   '<div class="transfer-layout">'+panel('Transferencia bancaria','<dl class="transfer-data">'+bankRows.map(([label,value])=>
    `<div><dt>${esc(label)}</dt><dd><span>${esc(value)}</span>${copyIcon(label,value)}</dd></div>`).join('')+'</dl>'+
    `<div class="actions"><button type="button" class="button soft" data-op="commerce-copy" data-id="${esc(copyText)}">Copiar todos los datos</button><span data-copy-status role="status"></span></div>`)+
   panel('Resumen del pago',`<dl class="transfer-summary"><div><dt>Folio</dt><dd>${esc(p.folio)}</dd></div><div><dt>Cliente</dt><dd>${esc(p.client_name)}</dd></div>
    <div><dt>Estado</dt><dd><strong data-payment-state>${esc(p.state_label)}</strong></dd></div><div><dt>Subtotal</dt><dd>${currency(p.original_amount)}</dd></div>
    <div><dt>Descuento${p.benefit.name?' · '+esc(benefitLabels.get(p.benefit.name)??p.benefit.name):''}</dt><dd>${currency(p.benefit.discount||0)}</dd></div>
    <div class="transfer-total"><dt>Total final</dt><dd><strong>${currency(p.amount)}</strong>${copyIcon('monto total',p.amount)}</dd></div></dl>`)+ '</div>';
  if(['submitted','review'].includes(p.state))body+=note('Tu comprobante está siendo revisado por Óptica Amaru. Subirlo no significa que el pago esté aprobado.');
  if(p.state==='rejected')body+=note('La óptica solicitó un nuevo comprobante: '+(reviewLabel(p.history.at(-1)?.observations)||'Revisa el archivo y vuelve a enviarlo.'));
  if(!has('view_transferpayment')&&['pending','rejected'].includes(p.state))body+=panel('Subir comprobante de transferencia',form('commerce-voucher',hidden('id',id)+hidden('checkout',checkout?'1':'')+
   input('declared_amount','Monto declarado CLP','number',p.amount,'required min="0" step="1"')+
   '<div class="voucher-picker wide"><span class="document-icon" aria-hidden="true"></span><div><label for="voucher-file">Seleccionar comprobante</label><p id="voucher-formats">JPG, JPEG, PNG o PDF · Máximo 5 MB</p><input id="voucher-file" aria-describedby="voucher-formats" type="file" name="file" required accept=".jpg,.jpeg,.png,.pdf"><div class="voucher-preview" data-voucher-preview role="status"></div></div></div>','Enviar comprobante de pago'));
  body+=panel('Productos y pedido',table(['Producto','Variante','Cantidad','Precio unitario'],p.items.map(line=>[esc(itemLabel(line.name)),esc(line.variant||'Modelo único'),line.quantity,currency(line.unit_price)]))+
   note(p.order?p.order.folio+' · '+p.order.state:'Pendiente de aprobación del pago y creación de la orden.'));
  if(p.vouchers.length)body+=panel('Comprobantes',table(['Fecha','Monto declarado','Archivo privado'],p.vouchers.map(v=>[
   esc(date(v.created_at)),currency(v.declared_amount),actionBar(
    '<a class="button soft" target="_blank" rel="noopener noreferrer" href="'+esc(v.url+'?vista=1&presentacion=1')+'">Ver comprobante</a>'+
    link('Descargar comprobante',v.url+'?presentacion=1'))])));
  if(has('change_transferpayment')&&p.vouchers.length&&!['approved','cancelled'].includes(p.state))body+=actionBar(btn('Aprobar pago','commerce-review-choice','approved')+btn('Rechazar pago','commerce-review-choice','rejected')+btn('Solicitar nuevo comprobante','commerce-review-choice','rejected'));
  if(has('change_transferpayment')&&!['approved','cancelled'].includes(p.state))body+=panel('Revisión autorizada',note('Revisa el monto y el comprobante. Este registro no acredita una transferencia bancaria.')+
   form('commerce-review',hidden('id',id)+hidden('expected_state',p.state)+hidden('voucher',p.vouchers.at(-1)?.id||'')+
    select('state','Decisión',p.vouchers.length?[['review','En revisión'],['approved','Aprobar pago'],['rejected','Rechazar y solicitar nuevo comprobante'],['cancelled','Cancelar pago']]:[['cancelled','Cancelar pago']])+
    area('observations','Observaciones o motivo de rechazo')+check('bank_checked','Verifiqué el monto con el respaldo bancario disponible.')+
    check('confirmed','Confirmo esta decisión y sus efectos sobre la reserva.'),'Registrar revisión'));
  body+=panel('Historial de revisión',table(['Fecha','Estado','Observaciones'],p.history.map(r=>[esc(date(r.created_at)),esc(paymentStates.find(([key])=>key===r.state)?.[1]||r.state),esc(reviewLabel(r.observations))])));
  if(modal)dialog('Pago mediante transferencia bancaria',body);
  else screen.innerHTML=head(checkout?'Finalizar compra':'Pago mediante transferencia bancaria','Detalle del pago y revisión del comprobante.')+actionBar(link(checkout?'Volver a mi carrito':'Volver a pagos',checkout?'carrito.html':'pagos.html')+link('Mis pedidos','consulta.html'))+body;
 }
 async function bankForm(){
  const data=await api('transfer-configuration/');
  dialog('Configuración de transferencia',note('Los datos de pago que se muestran al cliente no permiten transferencias. La habilitación requiere autorización de la empresa.')+
   form('commerce-bank',input('recipient','Destinatario','text',data.recipient)+input('bank','Banco','text',data.bank)+input('account_type','Tipo de cuenta','text',data.account_type)+
    input('account_number','Número de cuenta','text',data.account_number)+input('holder_rut','RUT del titular','text',data.holder_rut)+input('email','Correo','email',data.email,'')+
    input('reserve_hours','Duración de reserva pendiente (horas)','number',data.reserve_hours,'required min="1" max="720"')));
 }
 async function confirmForm(id){
  const q=await api('quotes/'+id+'/');
  dialog('Confirmar monto y solicitar transferencia',note(q.folio+' · '+q.client_name+' · Total actual '+currency(q.amount))+
   form('commerce-confirm-payment',hidden('id',id)+check('prescription_reviewed','Revisé la receta vigente cuando corresponde.')+
    check('confirmed','Confirmé los precios, disponibilidad, cantidades y condiciones con el cliente.'),'Confirmar monto y reservar existencias'));
 }
 async function submit(event){
  const f=event.target;event.preventDefault();if(f.dataset.busy==='1'||!f.reportValidity())return;
  const data=Object.fromEntries(new FormData(f)),button=f.querySelector('[type=submit]'),feedback=f.querySelector('.form-feedback');
  f.dataset.busy='1';f.setAttribute('aria-busy','true');button.disabled=true;feedback.textContent='Procesando y guardando en el servidor…';
  try{
   const kind=f.dataset.form;
   if(kind==='commerce-stock-search'||kind==='commerce-movement-search'||kind==='commerce-payment-search'){
    const query=new URLSearchParams(Object.entries(data).filter(([,v])=>v!==''));
    if(kind==='commerce-movement-search')query.set('vista','historial');
    location.href=(kind==='commerce-payment-search'?'pagos':'inventario')+'.html?'+query;return;
   }
   if(kind==='commerce-benefit'){
    const id=data.id;delete data.id;data.active=data.active==='true';data.public_visible=data.public_visible==='true';data.value=data.value===''?null:data.value;data.category=data.category||null;
    data.starts_on=data.starts_on||null;data.ends_on=data.ends_on||null;data.products=new FormData(f).getAll('products').map(Number);
    await api('benefits/'+(id?id+'/':''),{method:id?'PATCH':'POST',body:data});close();await benefitsPage();
   }else if(kind==='commerce-master'){
    const {route,id,...payload}=data;payload.active=payload.active==='true';await api(route+'/'+(id?id+'/':''),{method:id?'PATCH':'POST',body:payload});close();await inventoryPage();
   }else if(kind==='commerce-variant'){
    const payload=new FormData(f);if(!payload.get('supplier'))payload.delete('supplier');if(!payload.get('image').size)payload.delete('image');
    await api('variants/',{method:'POST',body:payload});close();await inventoryPage();
   }else if(kind==='commerce-stock-config'){
    const {id,variant,barcode,active,image,...payload}=data;await api('stock/'+id+'/',{method:'PATCH',body:payload});
    if(variant){const values=new FormData();values.set('barcode',barcode);values.set('active',active);if(image?.size)values.set('image',image);await api('variants/'+variant+'/',{method:'PATCH',body:values});}close();await inventoryPage();
   }else if(kind==='commerce-move'){
    const {id,...payload}=data;payload.quantity=Number(payload.quantity);payload.supplier=payload.supplier||null;if(!payload.unit_cost)delete payload.unit_cost;
    await api('stock/'+id+'/movement/',{method:'POST',body:payload});close();await inventoryPage();
   }else if(kind==='commerce-bank'){
    await api('transfer-configuration/',{method:'PATCH',body:data});close();await paymentsPage();
   }else if(kind==='commerce-confirm-payment'){
    const result=await api('quotes/'+data.id+'/confirm-payment/',{method:'POST',body:{confirmed:!!data.confirmed,prescription_reviewed:!!data.prescription_reviewed}});
    close();location.href='pagos.html?pago='+result.id;return;
   }else if(kind==='commerce-cancel-order'){
    if(!data.confirmed)throw new Error('Confirma la cancelación antes de continuar.');
    await api('orders/'+data.id+'/cancel/',{method:'POST',body:{reason:data.reason,confirmed:true}});
    close();location.reload();return;
   }else if(kind==='commerce-voucher'){
    const file=f.elements.file.files[0];if(file.size>5*1024*1024)throw new Error('El archivo supera el límite de 5 MB.');
    const body=new FormData(f);body.delete('id');body.delete('checkout');await api('payments/'+data.id+'/voucher/',{method:'POST',body});
    await paymentDetail(data.id,false,data.checkout==='1');message('Comprobante recibido. Queda pendiente de revisión.');return;
   }else if(kind==='commerce-review'){
    if(!data.confirmed)throw new Error('Confirma la decisión antes de continuar.');
    delete data.confirmed;if(!data.voucher)delete data.voucher;data.bank_checked=!!data.bank_checked;
    await api('payments/'+data.id+'/review/',{method:'POST',body:data});await paymentDetail(data.id,false);
   }
   message('Operación registrada correctamente.');
  }catch(error){feedback.textContent=error.message;}
  finally{delete f.dataset.busy;f.removeAttribute('aria-busy');button.disabled=false;}
 }
 async function click(button){
  const id=button.dataset.id;
  switch(button.dataset.op){
   case 'commerce-benefit-new':await benefitForm(null,id);break;
   case 'commerce-benefit-edit':await benefitForm(id);break;
   case 'commerce-master-new':await masterForm(id);break;
   case 'commerce-master-edit':{const [route,pk]=id.split(':');await masterForm(route,pk);break;}
   case 'commerce-variant-new':await variantForm();break;
   case 'commerce-stock-config':await stockConfig(id);break;
   case 'commerce-move':{const [pk,view]=id.split(':');await movementForm(pk,view);break;}
   case 'commerce-bank':await bankForm();break;
   case 'commerce-confirm-payment':await confirmForm(id);break;
   case 'commerce-review-choice':{const f=screen.querySelector('[data-form=commerce-review]');f.elements.state.value=id;f.elements.observations.focus();f.scrollIntoView({block:'center',behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'});break;}
   case 'commerce-cancel-order':dialog('Cancelar orden',note('Libera las reservas de la orden. Si existe un pago aprobado, se conserva su historial y la administración debe revisar su devolución.')+
    form('commerce-cancel-order',hidden('id',id)+input('reason','Motivo de cancelación','text','','required minlength="5" maxlength="240"')+check('confirmed','Confirmo la cancelación de esta orden.'),'Cancelar orden'));break;
   case 'commerce-copy':{
    await navigator.clipboard.writeText(id);
    const status=button.closest('.transfer-layout')?.querySelector('[data-copy-status]');
    if(status){
     status.textContent='Copiado';button.dataset.copied='true';
     clearTimeout(status.copyTimer);clearTimeout(button.copyTimer);
     status.copyTimer=setTimeout(()=>{status.textContent='';},1800);
     button.copyTimer=setTimeout(()=>{delete button.dataset.copied;},1800);
    }else message('Copiado');
    break;
   }
  }
 }
 document.addEventListener('change',event=>{
  const field=event.target;
  if(!field.matches('[data-form="commerce-voucher"] input[type=file]'))return;
  const preview=field.form.querySelector('[data-voucher-preview]'),file=field.files[0];preview.replaceChildren();
  if(!file)return;
  preview.textContent=file.name+' · '+(file.size/1024).toFixed(0)+' KB. Puedes seleccionar otro archivo para reemplazarlo.';
  if(['image/jpeg','image/png'].includes(file.type)&&file.size<=5*1024*1024){const img=document.createElement('img');img.alt='Vista previa del comprobante seleccionado';const url=URL.createObjectURL(file);img.onload=img.onerror=()=>URL.revokeObjectURL(url);img.src=url;preview.append(img);}
 });
 return {itemLabel,benefitsPage,inventoryPage,paymentsPage,checkoutPage,checkoutSteps,myPayments,submit,click};
};
