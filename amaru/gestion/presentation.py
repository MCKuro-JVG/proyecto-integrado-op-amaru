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
    if re.match(r'DEMO Personal de ', name, re.I):
        return role or 'Personal'
    return person_label(name)


def person_label(name):
    if name.casefold() == 'cliente de prueba':
        return 'Cliente particular'
    if name in initial.PREVIOUS_CLIENTS:
        return initial.PREVIOUS_CLIENTS[name]
    # Los nombres importados llevan un prefijo en mayúsculas. Conservar apellidos
    # y nombres comerciales que solo se parecen a ese prefijo.
    name = re.sub(r'^DEMO (?:ACADÉMICA · |· )?', '', name)
    name = re.sub(r'^Demostraci[oó]n Ficticia\b', 'Consulta', name, flags=re.I)
    return re.sub(r'(?<=\w) fictici[oa]\b', '', name, flags=re.I)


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
        }.get(match[1], _organization_name(name))
    return _organization_name(name)


def _organization_name(name):
    name = re.sub(r'^demo[ ·:–-]+(?=sindicato\b|convenio\b)', '', name, flags=re.I)
    name = re.sub(r'\b(convenio|sindicato) ficticio\b', r'\1', name, flags=re.I)
    return re.sub(r'^Sindicato (?:de )?prueba\b', 'Sindicato', name, flags=re.I)


def reference_label(model, field, value):
    """Presentar las variantes importadas sin modificar documentos ni contactos."""
    if field == 'name':
        if model in ('Client', 'ClientRegistration', 'Inquiry', 'UnionMembership'):
            return person_label(value)
        if model in ('Inventory', 'Product'):
            return re.sub(r'^(Armazón|Lentes?) (?:ficticios?|demo)\b', r'\1', value, flags=re.I)
        if model in ('Brand', 'AgreementBenefit'):
            value = value.removeprefix('DEMO · ')
            if model == 'AgreementBenefit':
                return re.sub(r' de prueba$', ' de referencia', value, flags=re.I)
    if model == 'Agreement' and field == 'contact_name':
        return re.sub(r'^Representante ficticio\b', 'Representante', value, flags=re.I)
    if model in ('Quote', 'Order', 'Request') and field == 'notes':
        return display_notes(value)
    if model == 'Inquiry' and field == 'service' and value.casefold() == 'prueba académica':
        return 'Consulta de atención'
    if (model, field) in {('Inquiry', 'reason'), ('Union', 'institutional_details'),
                          ('AgreementBenefit', 'description')}:
        value = re.sub(r'\bPrueba acad[eé]mica\b', 'Consulta de referencia', value, flags=re.I)
        value = re.sub(r' (?:fictici[oa]|acad[eé]mic[oa]) de prueba\b', ' de referencia', value, flags=re.I)
        return re.sub(r' (?:fictici[oa]s?|acad[eé]mica)\b', ' de referencia', value, flags=re.I)
    if model == 'PaymentReview' and field == 'observations':
        if value == 'Comprobante académico recibido para revisión.':
            return 'Comprobante recibido para revisión.'
        if value == 'Revisión ficticia preparada para demostración académica.':
            return 'Revisión registrada sin movimiento de fondos.'
        return re.sub(r' (?:de prueba académica|fictici[oa]|académica)\b', ' de referencia', value, flags=re.I)
    if model == 'Union' and field == 'review_note':
        return review_label(value)
    if model == 'StockMovement' and field == 'reason':
        return movement_label(value)
    return value


def movement_label(value):
    if value in ('Stock ficticio para demostración académica', 'Saldo inicial ficticio'):
        return 'Saldo inicial de inventario'
    if value == 'Salida ficticia por muestra':
        return 'Salida de inventario'
    return re.sub(r' fictici[oa](?: de prueba)?\b', ' de referencia', value, flags=re.I)


def review_label(note):
    """Conservar el contexto de las verificaciones antiguas del registro sindical."""
    note = re.sub(r'^Prueba ficticia\b(?= .* de registro en )', 'Registro de referencia', note, flags=re.I)
    return re.sub(r'^Revisi[oó]n ficticia de ', 'Revisión de referencia de ', note, flags=re.I)


def action_label(action):
    if action in LEGACY_ACTIONS:
        return LEGACY_ACTIONS[action]
    if action.startswith('Sindicato activado tras revisión · '):
        prefix, delimiter, note = action.partition(' · ')
        return prefix + delimiter + review_label(note)
    if re.fullmatch(r'\w+ de \w+ ficticia de prueba de \w+', action, re.I):
        return re.sub(' ficticia de prueba de ', ' de referencia de ', action, flags=re.I)
    if action.startswith('Inventario '):
        prefix, delimiter, reason = action.rpartition(' · ')
        return prefix + delimiter + movement_label(reason)
    return action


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
    if re.fullmatch(r'Solicitud de catálogo #\d+\. [^.]+ académico [^.]+ cliente\.', value):
        return value.replace(' académico ', ' ')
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
