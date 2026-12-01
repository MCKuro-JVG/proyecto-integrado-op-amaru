"""Restablecimiento de contraseña con las vistas y tokens de Django."""
from django.conf import settings
from django.contrib.auth.forms import PasswordResetForm
from django.contrib.auth.tokens import default_token_generator
from django.contrib.auth.views import INTERNAL_RESET_SESSION_TOKEN, PasswordResetConfirmView, PasswordResetView
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, render
from django.urls import reverse, reverse_lazy
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from django.views.decorators.cache import never_cache

from .auth import locked_counter, origin_key, record_failure
from .models import Client, ClientRegistration
from .registration import REVIEW_PERMISSION
from .services import audit


class CustomerRecoveryForm(PasswordResetForm):
    def get_users(self, email):
        from .unions import safe_personal_user
        for user in super().get_users(email):
            if (safe_personal_user(user)
                    and Client.objects.filter(user=user, active=True).exists()
                    # El alta inmediata valida el formato, pero no acredita el control del buzón.
                    and ClientRegistration.objects.filter(user=user, approved_at__isnull=False, email__iexact=email)
                    .exclude(activation_method=ClientRegistration.ActivationMethod.SELF_SERVICE).exists()):
                yield user


class CustomerRecoveryView(PasswordResetView):
    template_name = 'recovery_form.html'
    email_template_name = 'recovery_email.txt'
    subject_template_name = 'recovery_subject.txt'
    form_class = CustomerRecoveryForm
    success_url = reverse_lazy('password_reset_done')

    def form_valid(self, form):
        from django.http import HttpResponseRedirect
        from django.utils import timezone

        now = timezone.now()
        with transaction.atomic():
            counter = locked_counter('recovery-origin', origin_key(self.request), now)
            allowed = counter.attempts < 8
            if allowed:
                record_failure(counter, now, 900)
        if allowed and settings.AMARU_SMTP_ENABLED:
            return super().form_valid(form)
        return HttpResponseRedirect(self.get_success_url())


class CustomerResetView(PasswordResetConfirmView):
    template_name = 'recovery_confirm.html'
    success_url = reverse_lazy('password_reset_complete')

    @transaction.atomic
    def form_valid(self, form):
        from .unions import safe_personal_user
        # Dos solicitudes simultáneas no pueden volver a usar el mismo enlace.
        user = self.user.__class__.objects.select_for_update().get(pk=self.user.pk)
        token = self.request.session.get(INTERNAL_RESET_SESSION_TOKEN, '')
        if (not safe_personal_user(user) or not Client.objects.filter(user=user, active=True).exists()
                or ClientRegistration.objects.filter(user=user, approved_at__isnull=True).exists()
                or not self.token_generator.check_token(user, token)):
            self.validlink = False
            return self.render_to_response(self.get_context_data())
        form.user = user
        return super().form_valid(form)


@never_cache
def prepare_customer_reset(request, pk):
    """Genera un enlace privado después de verificar identidad y control del correo."""
    from .unions import safe_personal_user
    if not request.user.has_perms([REVIEW_PERMISSION, 'gestion.view_client']):
        raise PermissionDenied
    client = get_object_or_404(Client.objects.select_related('user'), pk=pk, active=True, user__is_active=True,
                              user__is_staff=False, user__is_superuser=False)
    user = client.user
    if not safe_personal_user(user) or ClientRegistration.objects.filter(user=user, approved_at__isnull=True).exists():
        raise PermissionDenied
    link = None
    error = None
    if request.method == 'POST':
        if request.POST.get('verified') == 'yes':
            uid = urlsafe_base64_encode(force_bytes(user.pk))
            token = default_token_generator.make_token(user)
            link = request.build_absolute_uri(reverse('password_reset_confirm', args=[uid, token]))
            audit(request.user, 'Enlace de recuperación generado tras verificar identidad', client)
        else:
            error = 'Confirma la verificación antes de generar el enlace.'
    response = render(request, 'admin/gestion/customer_reset.html', {'client': client, 'link': link, 'error': error})
    # Conserva el origen en POST del mismo sitio para la comprobación CSRF.
    response['Referrer-Policy'] = 'same-origin'
    return response
