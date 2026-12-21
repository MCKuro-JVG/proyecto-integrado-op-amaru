"""Rótulos para los datos iniciales. Los valores internos se siguen usando en búsquedas y enlaces."""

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
