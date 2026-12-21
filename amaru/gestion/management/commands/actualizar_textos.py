"""Actualización opcional y reversible de textos propios de las cargas iniciales."""
from pathlib import Path

from django.apps import apps
from django.conf import settings
from django.contrib.auth.models import User
from django.core import signing
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from gestion import initial_texts as initial
from gestion.models import (Agreement, AgreementBenefit, Brand, Client, Inquiry, Inventory,
                            Product, ProductModel, SiteConfiguration, StockCategory, Supplier,
                            TransferConfiguration)

SALT = 'gestion.actualizar_textos.v1'


def rules():
    # No tocar documentos emitidos, movimientos, auditoría, pagos ni sus instantáneas.
    yield SiteConfiguration, {}, {
        'warranty_terms': ('DEMO ACADÉMICO: Las condiciones comerciales, plazos y exclusiones de garantía deben ser confirmados por Ópticas Amaru. Este comprobante registra la recepción del producto. Las solicitudes de garantía se ingresan para evaluación del taller. No se establece una cobertura comercial definitiva en este prototipo.',
                           SiteConfiguration._meta.get_field('warranty_terms').get_default())}
    bank = dict(recipient='Ópticas Amaru · DEMOSTRACIÓN', bank='Banco ficticio · SIN OPERACIÓN',
                account_type='Cuenta de demostración', account_number='DEMO-NO-OPERATIVA',
                holder_rut='DEMO-SIN-RUT-BANCARIO')
    yield TransferConfiguration, {'pk': 1}, {
        key: (old, TransferConfiguration._meta.get_field(key).get_default()) for key, old in bank.items()}

    # Se conservan los nombres de usuario, correos de acceso, roles y contraseñas.
    for username, role in [('admin_demo', 'Administrador'), ('personal_demo', 'Vendedor'), ('cliente_demo', 'Cliente')]:
        yield User, {'username': username, 'email': username+'@demo.example', 'last_name': role}, {
            'first_name': ('DEMO', '')}
    for username, role in [('cliente_comercial_demo', 'Cliente'), ('vendedor_comercial_demo', 'Vendedor'),
                           ('administrador_comercial_demo', 'Administrador'), ('representante_qr_demo', 'Representante del convenio')]:
        old = 'Representante ficticio QR' if username == 'representante_qr_demo' else ''
        yield User, {'username': username, 'email': username+'@example.invalid', 'last_name': ''}, {
            'first_name': (old, role)}
    yield Client, {'user__username': 'cliente_demo', 'rut': '12345678-5', 'name': 'DEMO Cliente de prueba'}, {
        'name': ('DEMO Cliente de prueba', 'Cliente particular'),
        'email': ('cliente@demo.example', 'cliente@example.invalid')}
    commercial = {'name': ('DEMO ACADÉMICA · Cliente comercial ficticio', 'Cliente de convenio'),
                  'email': ('cliente_comercial_demo@example.invalid', 'convenio@example.invalid')}
    yield Client, {'user__username': 'cliente_comercial_demo', 'rut': '99000000-K', 'name': commercial['name'][0]}, commercial
    yield Inquiry, {'client__user__username': 'cliente_comercial_demo', 'registration_rut': '99000000-K',
                    'service': 'Demostración', 'kind': 'registro', 'name': commercial['name'][0]}, {
        **commercial, 'service': ('Demostración', 'Registro de convenio'),
        'reason': ('Afiliación ficticia preparada para revisión académica', 'Solicitud de afiliación al convenio')}

    old_commercial = 'DEMO ACADÉMICA · Convenio comercial ficticio'
    for old, new in [('DEMO · Convenio de prueba', initial.AGREEMENT),
                     (old_commercial, initial.COMMERCIAL_AGREEMENT),
                     ('DEMO ACADÉMICA · Convenio QR doble', initial.QR_AGREEMENT)]:
        yield Agreement, {'name': old, 'union__isnull': True}, {'name': (old, new)}
    for old, new in [('DEMO · Descuento 10 %', 'Descuento 10 %'), ('DEMO · Aporte ficticio', 'Aporte del convenio')]:
        yield AgreementBenefit, {'agreement__name': old_commercial, 'name': old}, {
            'name': (old, new), 'conditions': ('Condición exclusivamente ficticia para demostración académica.', initial.BENEFIT_TERMS)}
    yield AgreementBenefit, {'name': 'DEMO · Orientación de atención QR',
                             'description': 'Información ficticia para comprobar el portal de consultas.'}, {
        'name': ('DEMO · Orientación de atención QR', initial.QR_BENEFIT),
        'description': ('Información ficticia para comprobar el portal de consultas.', initial.QR_DESCRIPTION),
        'conditions': ('Ejemplo académico sin beneficios comerciales reales. La pertenencia requiere validación.', initial.QR_TERMS)}

    old_products = {
        'DEMO-PARTICULAR': ('DEMO · Lentes particulares', 'Referencia académica de armazón y lentes ópticos; sin disponibilidad comercial confirmada.'),
        'DEMO-SEGURIDAD': ('DEMO · Lentes de seguridad', 'Referencia académica para orientación de lentes de seguridad.'),
        'DEMO-CRISTAL': ('DEMO · Cristales', 'Referencia académica de cristales monofocales o multifocales.'),
        'DEMO-PART-PAGO': ('DEMO · Lentes particulares Niebla', 'Producto ficticio para demostración académica. Sin venta comercial.'),
        'DEMO-PART-RECETA': ('DEMO · Armazón particular Trébol', 'Producto ficticio para demostración académica. Sin venta comercial.'),
        **{'DEMO-COM-'+code: ('DEMO · Accesorio ficticio '+code, 'Producto ficticio sin utilización comercial.')
           for code in ('DISP', 'BAJO', 'CERO')},
    }
    for sku, (name, description) in old_products.items():
        new_name, new_description = initial.PRODUCTS[sku]
        yield Product, {'sku': sku}, {'name': (name, new_name), 'description': (description, new_description)}
        for suffix in ([' Negro', ' Azul'] if sku.startswith('DEMO-COM-') else ['']):
            yield Inventory, {'variant__product__sku': sku, 'name': name+suffix}, {
                'name': (name+suffix, new_name+suffix), 'location': ('Estante ficticio A1', 'Estante A1')}
    for name in ('Armazón de seguridad', 'Repuesto varilla'):
        yield Inventory, {'variant__isnull': True, 'name': 'DEMO · '+name}, {'name': ('DEMO · '+name, name)}
    yield Brand, {'name': 'Marca Ficticia Amaru Demo'}, {'name': ('Marca Ficticia Amaru Demo', 'Línea Amaru')}
    yield ProductModel, {'brand__name': 'Marca Ficticia Amaru Demo'}, {'name': ('Modelo Ficticio A100', 'Modelo A100')}
    yield StockCategory, {'name': 'Accesorios de demostración'}, {'name': ('Accesorios de demostración', 'Accesorios ópticos')}
    yield Supplier, {'email': 'proveedor@example.invalid', 'name': 'Proveedor Ficticio de Demostración'}, {
        'name': ('Proveedor Ficticio de Demostración', 'Proveedor de accesorios ópticos'),
        'contact': ('Contacto ficticio', 'Contacto comercial')}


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
