"""Textos de los registros iniciales, compartidos por la carga y su actualización."""

PRODUCTS = {
    'DEMO-PARTICULAR': ('Lentes particulares', 'Armazones y lentes ópticos. Consulta la disponibilidad en la óptica.'),
    'DEMO-SEGURIDAD': ('Lentes de seguridad', 'Lentes de seguridad y opciones de protección visual.'),
    'DEMO-CRISTAL': ('Cristales', 'Cristales monofocales o multifocales.'),
    'DEMO-PART-PAGO': ('Lentes particulares Niebla', 'Armazón Niebla en color carey. Sin venta comercial.'),
    'DEMO-PART-RECETA': ('Armazón particular Trébol', 'Armazón Trébol en color negro. Sin venta comercial.'),
    **{'DEMO-COM-' + code: ('Accesorio ' + code, 'Accesorio de referencia. Sin venta comercial.')
       for code in ('DISP', 'BAJO', 'CERO')},
}
AGREEMENT = 'Convenio de atención óptica'
COMMERCIAL_AGREEMENT = 'Convenio de beneficios ópticos'
QR_AGREEMENT = 'Convenio de registro y consultas'
PREVIOUS_AGREEMENTS = {
    'DEMO · Convenio de prueba': AGREEMENT,
    'DEMO ACADÉMICA · Convenio comercial ficticio': COMMERCIAL_AGREEMENT,
    'DEMO ACADÉMICA · Convenio QR doble': QR_AGREEMENT,
}
PREVIOUS_CLIENTS = {
    'DEMO Cliente de prueba': 'Cliente particular',
    'DEMO ACADÉMICA · Cliente comercial ficticio': 'Cliente de convenio',
}
PREVIOUS_EMAILS = {
    'cliente@demo.example': 'cliente@example.invalid',
    'cliente_comercial_demo@example.invalid': 'convenio@example.invalid',
}
BENEFIT_TERMS = 'Sujeto a las condiciones del convenio. Sin vigencia comercial.'
QR_BENEFIT = 'Orientación de atención por QR'
QR_DESCRIPTION = 'Información sobre el registro y las consultas del convenio.'
QR_TERMS = 'La pertenencia requiere validación. Sin vigencia comercial.'
PAYMENT_NOTES = {
    'pending': 'Solicitud de pago pendiente',
    'submitted': 'Solicitud con comprobante enviado',
    'approved': 'Solicitud con revisión favorable',
    'rejected': 'Solicitud con comprobante rechazado',
}
