"""Inventario de solo lectura para las cuentas particulares del esquema anterior."""
from collections import Counter

from django.core.management.base import BaseCommand

from gestion.models import Client, ClientRegistration
from gestion.registration import LEGACY_RESULTS, legacy_registration_state


class Command(BaseCommand):
    help = 'Clasifica cuentas pendientes del esquema anterior sin mostrar datos personales ni cambiar su estado.'

    def handle(self, *args, **options):
        rows = ClientRegistration.objects.filter(approved_at__isnull=True).select_related('user')
        counts = Counter()
        for registration in rows.iterator():
            client = Client.objects.filter(rut=registration.rut).first()
            counts[legacy_registration_state(registration, registration.user, client)] += 1

        self.stdout.write(f'Pendientes anteriores: {sum(counts.values())}')
        for key, label in LEGACY_RESULTS.items():
            self.stdout.write(f'{label}: {counts[key]}')
        disabled = ClientRegistration.objects.filter(approved_at__isnull=False, user__is_active=False).count()
        self.stdout.write(f'Cuentas activadas anteriormente con usuario deshabilitado: {disabled}')
