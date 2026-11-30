"""Autenticación por usuario o correo con límites compartidos entre procesos."""
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend
from django.contrib.auth.views import LoginView
from django.core.cache import cache
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac

from .models import AccessThrottle, ClientRegistration

LOGIN_RETRY_MESSAGE = 'Demasiados intentos. Espera unos minutos antes de volver a ingresar.'


def origin_key(request):
    # Se usa la dirección del servidor web, sin confiar en cabeceras enviadas por el cliente.
    return request.META.get('REMOTE_ADDR', '')


def locked_counter(scope, identity, now):
    key = salted_hmac('amaru.auth.' + scope, identity, algorithm='sha256').hexdigest()
    counter, _ = AccessThrottle.objects.select_for_update().get_or_create(key=key, defaults={'expires_at': now})
    if counter.expires_at <= now:
        counter.attempts = 0
    return counter


def record_failure(counter, now, seconds):
    counter.attempts += 1
    if counter.attempts == 1:
        counter.expires_at = now + timedelta(seconds=seconds)
    counter.save(update_fields=['attempts', 'expires_at'])


class EmailBackend(ModelBackend):
    def user_can_authenticate(self, user):
        return super().user_can_authenticate(user) and not ClientRegistration.objects.filter(
            user=user, approved_at__isnull=True,
        ).exists()

    def check_credentials(self, identifier, password):
        User = get_user_model()
        field = 'email__iexact' if '@' in identifier else 'username__iexact'
        try:
            user = User.objects.get(**{field: identifier})
        except (User.DoesNotExist, User.MultipleObjectsReturned):
            User().set_password(password)
            return None
        if user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None

    def authenticate(self, request, username=None, password=None, **kwargs):
        identifier = (username or '').strip().casefold()
        if not identifier or not password:
            return None
        if request is None:
            return self.check_credentials(identifier, password)

        now = timezone.now()
        # La limpieza es periódica y solo elimina contadores sin vigencia.
        if cache.add('amaru.expired_auth_attempts', True, 3600):
            AccessThrottle.objects.filter(expires_at__lt=now - timedelta(days=1)).delete()
        address = origin_key(request)
        with transaction.atomic():
            source = locked_counter('origin', address, now)
            pair = locked_counter('account-origin', address + '\n' + identifier, now)
            limit = settings.LOGIN_FAILURE_LIMIT
            locked_until = [counter.expires_at for counter, cap in ((pair, limit), (source, 30)) if counter.attempts >= cap]
            if locked_until:
                request.amaru_retry_after = max(1, int((max(locked_until) - now).total_seconds()))
                return None
            user = self.check_credentials(identifier, password)
            if user:
                pair.delete()
                return user
            record_failure(source, now, 300)
            blocked = pair.attempts + 1 >= limit
            if blocked:
                pair.expires_at = now + timedelta(seconds=settings.LOGIN_LOCK_SECONDS)
            record_failure(pair, now, settings.LOGIN_LOCK_SECONDS)
            if blocked:
                request.amaru_retry_after = settings.LOGIN_LOCK_SECONDS
            return None


class LimitedLoginView(LoginView):
    def form_invalid(self, form):
        if not getattr(self.request, 'amaru_retry_after', None):
            return super().form_invalid(form)
        form.add_error(None, LOGIN_RETRY_MESSAGE)
        response = super().form_invalid(form)
        response.status_code = 429
        response['Retry-After'] = self.request.amaru_retry_after
        return response
