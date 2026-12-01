"""Sirve el HTML y CSS existentes con el cliente de la API en vez del motor DEMO."""
import os
import re
from django.conf import settings
from django.contrib.staticfiles import finders
from django.http import FileResponse, HttpResponse, Http404
from .session_context import current_context


SHARED_PAGES = {
    'pagos.html': ('gestion.view_transferpayment', 'Mis pagos'),
    'mis_beneficios.html': ('', 'Mis beneficios'),
    'representante.html': ('', 'Acceso de representantes'),
    'recepcion.html': ('gestion.add_receipt', 'Retiro de lentes'),
    'documentos.html': ('gestion.view_receipt', 'Mis documentos'),
}


def interface(request,page='index.html'):
    root=settings.BASE_DIR.parent/'frontend_amaru'
    path=root/page
    if not re.fullmatch(r'[a-z_]+\.html',page) or not path.is_file(): raise Http404
    if page in {'registro.html','privacidad.html'} and getattr(settings,'ATTENTION_PUBLIC_ONLY',False): raise Http404
    shared = SHARED_PAGES.get(page)
    # La gestión usa el marco del personal existente únicamente con el permiso del catálogo.
    manage_catalog = (page == 'catalogo.html' and request.GET.get('gestion') == '1'
                      and not getattr(settings, 'ATTENTION_PUBLIC_ONLY', False)
                      and request.user.has_perm('gestion.view_product'))
    if manage_catalog:
        html = (root / 'dashboard.html').read_text(encoding='utf-8')
        html = html.replace('data-page="dashboard"', 'data-page="catalogo"')
        html = html.replace('<span>/ Resumen</span>', '<span>/ Administración de catálogo</span>')
        html = re.sub(r'<title>[^<]+</title>', '<title>Administración de catálogo · Ópticas Amaru</title>', html)
    elif shared and (not shared[0] or not request.user.has_perm(shared[0])):
        _, title = shared
        html = (root / 'consulta.html').read_text(encoding='utf-8')
        html = html.replace('data-page="consulta"', f'data-page="{path.stem}"')
        html = re.sub(r'<title>[^<]+</title>', f'<title>{title} · Ópticas Amaru</title>', html)
    else:
        html=path.read_text(encoding='utf-8')
    html=re.sub(r'<script src="js/(?:storage|app)\.js[^\"]*" defer></script>','',html)
    html=html.replace('</head>', f'<meta name="amaru-session-context" content="{current_context(request)}">'
        '<link rel="stylesheet" href="/static/session_context.css?v=f448fa689efb">'
        '<script src="/static/session_context.js?v=61d107628c5c" defer></script></head>')
    html=html.replace('</head>','<script src="/static/organization_qr.js?v=d096540c4a8f" defer></script></head>')
    html=html.replace('</head>','<script src="/static/commercial.js?v=ebbc6991570c" defer></script></head>')
    html=html.replace('</head>','<script src="/static/password_visibility.js" defer></script></head>')
    html=html.replace('</head>','<link rel="stylesheet" href="/static/attention.css?v=515c69e71a50">'+'<script src="/static/server.js?v=38a0b42b9f1e" defer></script></head>')
    html=re.sub(r'(href|src)="((?:css|img|js)/)',r'\1="/static/interfaz/\2',html)
    html=re.sub(r'<div class="demo-banner">.*?</div>','<div class="demo-banner">APLICACIÓN ACADÉMICA · Datos en el servidor · Sin envíos de correo o mensajes · Use datos ficticios</div>',html)
    html=re.sub(r'bootstrap\.js\?v=[a-z0-9]+', 'bootstrap.js?v=async1', html)
    html=html.replace('Personal · DEMO ↗','Acceso del personal ↗')
    html=html.replace('Datos ficticios guardados solo en este navegador. El acceso DEMO no es autenticación.',
                      'Usa datos ficticios. La aplicación guarda los registros en el servidor.')
    if 'id="public-nav"' in html and not getattr(settings, 'ATTENTION_PUBLIC_ONLY', False):
        # El cliente comparte la misma navegación en pagos, pedidos y catálogo.
        items = [('index.html', 'Inicio'), ('consulta.html', 'Mis pedidos'), ('carrito.html', 'Carrito'),
                 ('privacidad.html', 'Privacidad'), ('formulario_remoto.html?tipo=contacto', 'Contacto')]
        links = ''.join(f'<a href="{url}" {"aria-current=page class=current" if page == url else ""}>{label}</a>'
                        for url, label in items)
        links += '<a data-convenios-nav href="portal_convenios.html">Convenios</a><a data-signup-nav href="/app/registro.html">Crear cuenta</a>'
        html = re.sub(r'(<nav id="public-nav"[^>]*>).*?(</nav>)', lambda match: match[1]+links+match[2], html, count=1, flags=re.DOTALL)
        html = re.sub(r'<a class="staff-entry"[^>]*>.*?</a>', '', html, count=1, flags=re.DOTALL)
        html = html.replace('</header>', '<div data-account-nav><a class="button primary" href="/app/consulta.html?vista=acceso">Iniciar sesión</a></div></header>', 1)
        html = re.sub(r'<div class="demo-banner">.*?</div>', '', html, count=1)
        html = html.replace('Puedes reintentar sin borrar los datos de la demostración.', 'Puedes volver a intentar.')
        html = html.replace('Activa JavaScript para utilizar este prototipo interactivo.', 'Activa JavaScript para utilizar esta página.')
        html = re.sub(r'<footer class="public-footer">.*?</footer>', '<footer class="public-footer">Ópticas Amaru · Atención en línea</footer>', html)
    html=html.replace('Ópticas Amaru · Prototipo académico independiente · Sin reservas ni mensajes reales','Ópticas Amaru · Atención en línea · Aplicación académica')
    response=HttpResponse(html)
    response['Cache-Control']='no-store'
    return response


def favicon(request):
    path = finders.find(os.path.join("interfaz", "img", "favicon.ico"))
    if not path:
        raise Http404
    return FileResponse(open(path, "rb"), content_type="image/x-icon")
