"""Comprueba que la sesión vigente coincida con la que abrió la pantalla."""
from django.contrib.sessions.middleware import SessionMiddleware
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render
from django.utils.crypto import constant_time_compare, salted_hmac
from django.views.decorators.http import require_safe


HEADER = 'X-Amaru-Session'
FIELD = 'amaru_context'
PUBLIC_CONTEXT = 'public'
PROBE_PATH = '/api/session-context/'
SAFE_METHODS = {'GET', 'HEAD', 'OPTIONS'}
PASSIVE_API = {'/api/union/portal/', '/api/attention-qr/'}
MESSAGE = 'La sesión cambió o venció. La operación de esta pestaña se detuvo.'


def current_context(request):
    user = getattr(request, 'user', None)
    if user is None or not user.is_authenticated:
        return PUBLIC_CONTEXT
    # La huella no revela la clave de sesión y carece de valor sin la cookie autenticada.
    identity = f'{user.pk}:{request.session.session_key}'
    return salted_hmac('amaru.tab.context.v1', identity, algorithm='sha256').hexdigest()


def template_context(request):
    return {'amaru_session_context': current_context(request)}


def context_conflict(request, *, json_response):
    request.amaru_skip_session_save = True
    if json_response:
        response = JsonResponse({'code': 'session_changed', 'detail': MESSAGE}, status=409)
    else:
        response = render(request, 'session_conflict.html', {'session_message': MESSAGE}, status=409)
    response['Cache-Control'] = 'no-store'
    response['X-Amaru-Session-Changed'] = '1'
    return response


def is_browser(request):
    # Los navegadores envían estos metadatos. Los clientes directos conservan el contrato REST.
    return any(request.headers.get(name) for name in ('Sec-Fetch-Site', 'Sec-Fetch-Mode', 'Origin', 'Referer'))


class SessionContextMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        account_response = (request.path_info.startswith(('/api/', '/archivos/'))
                            or request.path_info == '/admin/autocomplete/'
                            or response.get('Content-Type', '').startswith('text/html'))
        if account_response and request.user.is_authenticated:
            response['Cache-Control'] = 'private, no-store'
        return response

    def process_view(self, request, view_func, view_args, view_kwargs):
        api = request.path_info.startswith('/api/')
        autocomplete = request.path_info == '/admin/autocomplete/'
        private_file = request.path_info.startswith('/archivos/')
        unsafe = request.method not in SAFE_METHODS
        if not (api or autocomplete or private_file or unsafe):
            return None
        expected = request.headers.get(HEADER)
        browser = is_browser(request)
        if expected is None and (api or private_file) and not unsafe:
            expected = request.GET.get(FIELD)
        if expected is None and unsafe and not api:
            expected = request.POST.get(FIELD)
        if expected is None and (
            request.path_info == '/api/session/' and not unsafe
            or not browser and request.path_info != PROBE_PATH
        ):
            return None
        if expected is None or not constant_time_compare(expected, current_context(request)):
            return context_conflict(request, json_response=autocomplete or api and (unsafe or not request.GET.get(FIELD)))
        if not unsafe and request.headers.get('X-Amaru-Background') == '1' and (
            request.path_info in PASSIVE_API
            or (request.path_info.startswith('/api/organization-qrs/') and request.path_info.endswith('/registrations/'))
        ):
            request.amaru_skip_session_save = True
        return None


class ActivitySessionMiddleware(SessionMiddleware):
    def process_response(self, request, response):
        # Comprobar una pestaña o rechazarla no renueva la sesión ni reenvía su cookie.
        if getattr(request, 'amaru_skip_session_save', False):
            return response
        return super().process_response(request, response)


@require_safe
def probe(request):
    request.amaru_skip_session_save = True
    response = HttpResponse(status=204)
    response['Cache-Control'] = 'no-store'
    return response
