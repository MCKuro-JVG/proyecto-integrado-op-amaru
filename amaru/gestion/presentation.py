"""Rótulos para los datos iniciales. Los valores internos se siguen usando en búsquedas y enlaces."""

import re

from . import initial_texts as initial


# Estos rótulos sirven también antes de ejecutar actualizar_textos. Nunca se usan
# para iniciar sesión, asignar permisos ni identificar a quien firma un convenio.
_INITIAL_ACCOUNTS = {
    'admin_demo': 'Administrador', 'administrador_demo': 'Administrador',
    'personal_demo': 'Vendedor', 'vendedor_demo': 'Vendedor', 'taller_demo': 'Taller',
    'representante_demo': 'Representante', 'representante_qr_demo': 'Representante',
    'sindicato_demo': 'Representante', 'trabajador_demo': 'Trabajador asociado',
    'cliente_demo': 'Cliente particular', 'cliente_comercial_demo': 'Cliente de convenio',
    'vendedor_comercial_demo': 'Vendedor', 'administrador_comercial_demo': 'Administrador',
}
_INITIAL_ROLES = {role.casefold(): role for role in (*_INITIAL_ACCOUNTS.values(), 'Cliente', 'Personal', 'Representante del convenio', 'Administración')}
_AGREEMENTS = {key.casefold(): value for key, value in initial.PREVIOUS_AGREEMENTS.items()}


def account_label(user, role=''):
    if not user or not user.is_authenticated:
        return ''
    username = user.get_username()
    name = user.get_full_name()
    key = username.casefold()
    fallback = _INITIAL_ACCOUNTS.get(key, role or 'Mi cuenta')
    if not name or name.casefold() == key:
        if key in _INITIAL_ACCOUNTS or key.endswith('_demo') or key.endswith('@demo.example'):
            return fallback
        return username
    if name.casefold() in ('demo', 'representante ficticio qr'):
        return fallback
    label = re.fullmatch(r'demo[ ·:–-]+(.+)', name, re.I)
    if label and label[1].casefold() in _INITIAL_ROLES:
        return _INITIAL_ROLES[label[1].casefold()]
    return initial.PREVIOUS_CLIENTS.get(name, name)


def agreement_label(name):
    key = ' '.join(name.casefold().split())
    if key in _AGREEMENTS:
        return _AGREEMENTS[key]
    # Variaciones de las organizaciones de la carga antigua. Conservar el
    # nombre propio de la empresa, incluso si incluye la palabra «prueba».
    match = re.fullmatch(r'demo(?: acad[eé]mica)?(?:\s*[·:–-]\s*|\s+)(.+)', key)
    if match:
        return {
            'convenio de prueba': initial.AGREEMENT, 'sindicato de prueba': 'Sindicato',
            'convenio comercial ficticio': initial.COMMERCIAL_AGREEMENT,
            'convenio qr doble': initial.QR_AGREEMENT,
        }.get(match[1], name)
    return name


SECURITY_MODELS = {'DEMO Seguridad': 'Seguridad', 'DEMO Full Face': 'Clip Full Face'}

INITIAL_SKUS = {
    'PARTICULAR', 'SEGURIDAD', 'CRISTAL', 'PART-PAGO', 'PART-RECETA',
    'PART-PAGO-01', 'PART-RECETA-01',
    *(f'COM-{code}{color}' for code in ('DISP', 'BAJO', 'CERO') for color in ('', '-NEGRO', '-AZUL')),
}


def display_sku(sku):
    prefix, _, suffix = sku.partition('-')
    return suffix if prefix == 'DEMO' and suffix in INITIAL_SKUS else sku


def security_label(key, value):
    if key == 'frame' and value == 'Accesorio ficticio':
        return 'Accesorio'
    if key == 'security_model' and isinstance(value, str):
        return SECURITY_MODELS.get(value, value)
    return value


# Equivalencias exactas de la carga anterior para la consulta de históricos.
# Los campos originales se conservan para auditoría.
LEGACY_ACTIONS = {
    'Inventario entry · +15 unidades · Stock ficticio para demostración académica': 'Entrada de inventario · +15 unidades · Saldo inicial',
    'Inventario entry · +2 unidades · Saldo inicial ficticio': 'Entrada de inventario · +2 unidades · Saldo inicial',
    'Inventario entry · +30 unidades · Saldo inicial ficticio': 'Entrada de inventario · +30 unidades · Saldo inicial',
    'Inventario exit · -1 unidades · Salida ficticia por muestra': 'Salida de inventario · −1 unidad',
    'Cliente DEMO creado': 'Ficha de cliente creada',
    'Cotización DEMO creada': 'Cotización inicial creada',
    'Receta DEMO cargada': 'Referencia de receta cargada',
    'Checkout académico confirmado desde el carrito': 'Compra confirmada desde el carrito',
    'Monto confirmado y transferencia académica solicitada': 'Monto confirmado y solicitud de pago registrada',
    'Configuración académica de transferencia y reservas actualizada': 'Configuración de transferencia y reservas actualizada',
    'Aceptación electrónica simple del convenio académico': 'Aceptación electrónica simple del convenio',
    'Cuenta académica ficticia de representante QR preparada': 'Cuenta de representante preparada',
}


def display_notes(value):
    from .initial_texts import PAYMENT_NOTES
    if value == 'DEMO · Cotización de prueba académica, valor ficticio.':
        return 'Valor de referencia sin vigencia comercial.'
    if value.startswith('DEMO COMERCIAL · '):
        return PAYMENT_NOTES.get(value.removeprefix('DEMO COMERCIAL · '), value)
    return value


def display_payment_details(data):
    labels = {
        'recipient': ('Titular', 'Ópticas Amaru · DEMOSTRACIÓN', 'Ópticas Amaru'),
        'bank': ('Banco', 'Banco ficticio · SIN OPERACIÓN', 'Banco no habilitado'),
        'account_type': ('Tipo de cuenta', 'Cuenta de demostración', 'Cuenta no operativa'),
        'account_number': ('Número de cuenta', 'DEMO-NO-OPERATIVA', 'No disponible'),
        'holder_rut': ('RUT del titular', 'DEMO-SIN-RUT-BANCARIO', 'No informado'),
    }
    titles = {'email': 'Correo', 'reserve_hours': 'Horas de reserva'}
    lines = []
    for field, value in data.items():
        title = titles.get(field, field)
        if field in labels:
            title, old, new = labels[field]
            if value == old:
                value = new
        lines.append(f'{title} · {value if value != "" else "—"}')
    if data.get('account_number') in ('DEMO-NO-OPERATIVA', 'No disponible'):
        lines.append('No realices transferencias a esta cuenta.')
    return '\n'.join(lines)


def display_benefit(data):
    from .initial_texts import BENEFIT_TERMS
    names = {'DEMO · Aporte ficticio': 'Aporte del convenio', 'DEMO · Descuento 10 %': 'Descuento 10 %'}
    titles = {'name': 'Beneficio', 'kind': 'Tipo', 'conditions': 'Condiciones', 'discount': 'Descuento'}
    values = data.copy()
    if values.get('name') in names:
        values['name'] = names[values['name']]
        if values.get('conditions') == 'Condición exclusivamente ficticia para demostración académica.':
            values['conditions'] = BENEFIT_TERMS
    return '\n'.join(f'{titles.get(k, k)} · {v}' for k, v in values.items())
