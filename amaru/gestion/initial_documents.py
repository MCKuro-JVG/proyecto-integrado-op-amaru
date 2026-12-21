"""Copias sin validez de los cuatro PNG generados por las cargas iniciales anteriores."""
from hashlib import sha256
from io import BytesIO

from django.http import FileResponse
from PIL import Image, ImageDraw, ImageFont


# Solo se ofrecen copias si coinciden la cuenta inicial y el archivo completo.
# Las URL sin el parámetro de presentación siguen entregando el original.
RECIPE = 'edba24b8be6eaf327f79568400b6a2ef5a6c029a835592624e19565e416d061b'
VOUCHERS = {
    '17696623de2e31c19acfbce9903fd3a42ba2730492e3810028308c25f4d2b541',
    'b6bf4881c6e2814dcfa90b4f2b3111c3d012b9d5306801756f8dbf2c1b0589f3',
    '231adee4292c409214744e6fa84937a9599cc11daa7d7dc0a5c5099c8165fee2',
}


def reference_png(kind):
    title, notice = {
        'receta': ('Referencia de receta', 'Sin validez como receta. No contiene datos de pacientes.'),
        'comprobante': ('Comprobante de referencia', 'Sin validez bancaria. No acredita una transferencia.'),
    }[kind]
    image = Image.new('RGB', (720, 184), 'white')
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 7, 184), fill='#ff7e70')
    draw.text((34, 45), title, font=ImageFont.load_default(size=28), fill='#753934')
    draw.text((34, 100), notice, font=ImageFont.load_default(size=21), fill='#593d39')
    buffer = BytesIO()
    image.save(buffer, 'PNG')
    return buffer.getvalue()


def reference_response(request, obj, kind, *, attachment=False):
    """Se invoca después de comprobar acceso y registrar la consulta."""
    if request.GET.get('presentacion') != '1' or not obj.file.name.lower().endswith('.png'):
        return None
    if kind == 'receta':
        if not obj.client.user_id or obj.client.user.username != 'cliente_demo':
            return None
        expected = RECIPE
    else:
        if obj.sha256 not in VOUCHERS or obj.submitted_by.username != 'cliente_comercial_demo':
            return None
        expected = obj.sha256
    with obj.file.storage.open(obj.file.name, 'rb') as original:
        if sha256(original.read(32768)).hexdigest() != expected:
            return None
    response = FileResponse(BytesIO(reference_png(kind)), as_attachment=attachment,
                            filename=f'{kind}-referencia.png', content_type='image/png')
    response['Cache-Control'] = 'private, no-store'
    response['Referrer-Policy'] = 'no-referrer'
    response['X-Content-Type-Options'] = 'nosniff'
    return response
