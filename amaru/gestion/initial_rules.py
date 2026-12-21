"""Equivalencias de la carga inicial para lectura y actualización opcional."""
from functools import lru_cache

from . import initial_texts as initial


def rules():
    # Importar al utilizar las reglas, una vez registrados los modelos de Django.
    from django.contrib.auth.models import User
    from .models import (Agreement, AgreementBenefit, Brand, Client, Inquiry, Inventory,
                         Product, ProductModel, SiteConfiguration, StockCategory, Supplier,
                         TransferConfiguration)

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
    for old, new in initial.PREVIOUS_AGREEMENTS.items():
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



@lru_cache(maxsize=1)
def _labels():
    """Índice de textos exactos. No consulta la base de datos."""
    labels = {}
    for model, filters, fields in rules():
        if model.__name__ == 'User':
            continue
        for key, (old, new) in fields.items():
            # Varios productos compartían descripción, pero tienen un texto nuevo distinto.
            sku = filters.get('sku') if key == 'description' else None
            labels[model.__name__, key, old, sku] = new
    return labels


def label(model, field, value, sku=None):
    if not isinstance(value, str) or not value:
        return value
    if model == 'Agreement' and field == 'name':
        from .presentation import agreement_label
        return agreement_label(value)
    if model == 'Product' and field == 'description':
        return _labels().get((model, field, value, sku), value)
    from .presentation import reference_label
    shown = _labels().get((model, field, value, None), value)
    return reference_label(model, field, shown)


def field_label(obj, field, value):
    return label(type(obj).__name__, field, value, getattr(obj, 'sku', None))
