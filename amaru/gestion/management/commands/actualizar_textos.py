"""Actualización opcional y reversible de textos propios de las cargas iniciales."""
from pathlib import Path

from django.apps import apps
from django.conf import settings
from django.core import signing
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from gestion.initial_rules import rules

SALT = 'gestion.actualizar_textos.v1'


def changes():
    for model, filters, fields in rules():
        for row in model.objects.filter(**filters).values('pk', *fields):
            # Comprobar igualdad exacta, aun con una intercalación que ignore tildes o mayúsculas.
            delta = {key: pair for key, pair in fields.items() if row[key] == pair[0]}
            if delta:
                yield model._meta.label, row['pk'], delta


class Command(BaseCommand):
    help = 'Muestra los cambios sin escribir. --aplicar RUTA guarda el respaldo. --restaurar RUTA lo revierte.'

    def add_arguments(self, parser):
        mode = parser.add_mutually_exclusive_group()
        mode.add_argument('--aplicar', type=Path)
        mode.add_argument('--restaurar', type=Path)

    @transaction.atomic
    def handle(self, *args, **options):
        restore = options['restaurar']
        path = restore or options['aplicar']
        database = str(settings.DATABASES['default']['NAME'])
        if restore:
            try:
                backup = signing.loads(path.read_text(encoding='utf-8'), salt=SALT)
            except (OSError, signing.BadSignature) as error:
                raise CommandError('Respaldo no disponible o firma inválida.') from error
            if backup['database'] != database:
                raise CommandError('El respaldo pertenece a otra base de datos.')
            rows = backup['rows']
        else:
            rows = list(changes())
        for label, pk, fields in rows:
            self.stdout.write(f"{label} #{pk} · {', '.join(fields)}")
        if not path or not rows:
            self.stdout.write(f'Registros detectados: {len(rows)}. Sin cambios.')
            return
        if not restore:
            if path.resolve().is_relative_to(settings.BASE_DIR.parent.resolve()):
                raise CommandError('Elige una ruta privada fuera del proyecto para guardar el respaldo.')
            try:
                with path.open('x', encoding='utf-8') as stream:
                    path.chmod(0o600)
                    stream.write(signing.dumps({'database': database, 'rows': rows}, salt=SALT, compress=True))
            except OSError as error:
                raise CommandError('No se pudo crear el respaldo. Usa una ruta nueva y privada.') from error
        old, new = (1, 0) if restore else (0, 1)
        for label, pk, fields in rows:
            model = apps.get_model(label)
            row = model.objects.select_for_update().filter(pk=pk).values(*fields).first()
            if not row or any(row[key] != pair[old] for key, pair in fields.items()):
                raise CommandError(f'{label} #{pk} cambió. Se canceló la operación para conservar los datos.')
            model.objects.filter(pk=pk).update(**{key: pair[new] for key, pair in fields.items()})
        self.stdout.write(f'Registros actualizados: {len(rows)}.')
