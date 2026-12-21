from io import BytesIO
from pathlib import Path
import base64
import hashlib
import uuid
import logging
from PIL import Image,ImageChops
from django.conf import settings
from django.core.files.base import ContentFile
from django.core.exceptions import ValidationError
from django.db import transaction
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,Image as PDFImage
from xml.sax.saxutils import escape
from .models import *

DIRECT_PURCHASE_SERVICE = 'Compra de catálogo'

def audit(user,action,obj):
    Audit.objects.create(actor=user if user and user.is_authenticated else None,action=action[:200],model=obj._meta.model_name,record_id=obj.pk)
def record_consent(client,user):
    client.consent_at=timezone.now();client.save()
    Consent.objects.create(client=client,authorized=client.consent,actor=user if user and user.is_authenticated else None)
    audit(user,'Consentimiento autorizado' if client.consent else 'Consentimiento no autorizado',client)
@transaction.atomic
def convert_quote(quote_id,user,inventory_id=None,*,payment_approval=False):
    q=Quote.objects.select_for_update().get(pk=quote_id)
    if Order.objects.filter(quote=q).exists(): return Order.objects.get(quote=q)
    if not q.approved: raise ValidationError('La cotización debe estar aprobada por el cliente.')
    needs_recipe = not q.lines.exists() or q.lines.filter(product__requires_prescription=True).exists()
    # Solo la revisión del voucher de una compra académica directa admite una OT sin receta.
    academic_direct_payment = (
        needs_recipe and payment_approval and settings.ACADEMIC_CHECKOUT_WITHOUT_PRESCRIPTION
        and Inquiry.objects.filter(purchase_quote=q, purchase_mode='compra', service=DIRECT_PURCHASE_SERVICE).exists()
    )
    if needs_recipe and not academic_direct_payment and (
        not q.prescription or not q.prescription.valid or q.prescription.client_id != q.client_id
    ):
        raise ValidationError('Adjunte una receta vigente del cliente antes de generar la OT.')
    payment = TransferPayment.objects.filter(quote=q).first()
    if payment and payment.state != 'approved' and not (payment_approval and payment.state in ('review', 'submitted')):
        raise ValidationError('El pago debe ser aprobado antes de generar la orden.')
    from .stock import reserve_quote
    if q.lines.exists():
        reserve_quote(q, user, paid=bool(payment), for_payment=bool(payment))
    item=None
    if inventory_id:
        item=Inventory.objects.select_for_update().get(pk=inventory_id)
        if item.quantity<1: raise ValidationError('No hay stock disponible.')
        if q.lines.filter(product__stock_variants__stock__isnull=False).exists():
            raise ValidationError('La cotización ya utiliza variantes inventariables. Conserva una única reserva.')
        from .stock import move
        move(item.pk,user,kind='exit',quantity=1,reason='Insumo asociado a OT',operation=uuid.uuid4(),reference=q.folio)
    o=Order.objects.create(quote=q,client=q.client,prescription=q.prescription,category=q.category,agreement=q.agreement,product_type=q.product_type,characteristics=q.characteristics,notes=q.notes,actor=user,inventory=item)
    if q.request:
        q.request.status='Derivada a Orden de Trabajo';q.request.save();audit(user,'Derivación a OT',q.request)
    audit(user,'Creación de OT · Registrada',o)
    return o
def accept_receipt(order_id,user,accepted,signature,terms=None,expected_updated=None,observations='',pickup_proof=''):
    existing=Receipt.objects.filter(order_id=order_id).first()
    if existing:
        from .pickup import requires_pickup
        if pickup_proof or requires_pickup(existing.order):
            raise ValidationError('La entrega ya está completada.')
        return existing
    key=uuid.uuid4()
    attempt=DeliveryAttempt.objects.create(key=key,order_id=order_id,
        pdf_key=f'comprobantes/{key.hex}.pdf',signature_key=f'firmas/{key.hex}.png' if signature else '')
    try:
        receipt=_accept_receipt_atomic(order_id,user,accepted,signature,attempt,terms,expected_updated,observations,pickup_proof)
    except Exception:
        cleaned=True
        for field,name in [('pdf',attempt.pdf_key),('signature',attempt.signature_key)]:
            if not name:continue
            storage=Receipt._meta.get_field(field).storage
            try:
                if not Receipt.objects.filter(**{field:name}).exists():storage.delete(name)
            except Exception:
                cleaned=False;logging.getLogger(__name__).exception('Compensación pendiente: %s',attempt.key)
        DeliveryAttempt.objects.filter(pk=key).update(state='failed' if cleaned else 'cleanup_pending')
        raise
    try:DeliveryAttempt.objects.filter(pk=key).update(state='complete')
    except Exception:logging.getLogger(__name__).exception('Entrega confirmada; diario pendiente de reconciliación: %s',key)
    return receipt


@transaction.atomic
def _accept_receipt_atomic(order_id,user,accepted,signature,attempt,terms,expected_updated,observations,pickup_proof):
    order=Order.objects.select_for_update().get(pk=order_id)
    from .pickup import consume_locked, requires_pickup
    if Receipt.objects.filter(order=order).exists():
        if pickup_proof or requires_pickup(order):
            raise ValidationError('La entrega ya está completada.')
        return Receipt.objects.get(order=order)
    if expected_updated and order.updated_at.isoformat()!=expected_updated: raise ValidationError('El pedido cambió. Revise nuevamente el documento.')
    if order.status!='Disponible para retiro': raise ValidationError('La OT debe estar disponible para retiro.')
    if not accepted and not signature: raise ValidationError('Dibuje su firma o marque Recibí Conforme.')
    content=None
    if signature:
        try:
            prefix,data=signature.split(',',1)
            if prefix!='data:image/png;base64' or len(data)>300000: raise ValueError()
            raw=base64.b64decode(data,validate=True)
            image=Image.open(BytesIO(raw)); image.verify()
            if image.format!='PNG': raise ValueError()
            image=Image.open(BytesIO(raw))
            if image.width>2048 or image.height>2048:raise ValueError()
            white=Image.new('RGBA',image.size,'white');white.alpha_composite(image.convert('RGBA'))
            bounds=ImageChops.difference(white.convert('RGB'),Image.new('RGB',image.size,'white')).getbbox()
            if not bounds or bounds[2]-bounds[0]<8 or bounds[3]-bounds[1]<3:raise ValueError()
            content=raw
        except Exception: raise ValidationError('La firma no es una imagen PNG válida.')
    quote = Quote.objects.select_for_update().get(pk=order.quote_id)
    from .stock import dispatch_quote, reserve_quote
    payment = TransferPayment.objects.filter(quote=quote).first()
    if payment and payment.state != 'approved':
        raise ValidationError('El pago debe estar aprobado antes de la entrega.')
    if not payment and not quote.stock_reservations.exists():
        reserve_quote(quote, user, paid=True)
    dispatch_quote(quote, user)
    consume_locked(order, user, pickup_proof)
    config=SiteConfiguration.objects.first() or SiteConfiguration.objects.create()
    receipt=Receipt.objects.create(order=order,method='Firma en pantalla' if content else 'Recibí Conforme',terms=terms if terms is not None else config.display_terms,observations=str(observations)[:2000],actor=user)
    if content:
        receipt.signature.save(Path(attempt.signature_key).name,ContentFile(content))
        if receipt.signature.name!=attempt.signature_key:raise ValidationError('Colisión de archivo; reintente la entrega.')
    buffer=BytesIO();styles=getSampleStyleSheet()
    logo = settings.BASE_DIR.parent / 'frontend_amaru' / 'img' / 'logo-amaru-oficial.jpg'
    title = PDFImage(str(logo), width=142, height=142*488/948) if logo.is_file() else Paragraph('Ópticas Amaru', styles['Title'])
    story = [title, Paragraph('Comprobante de recepción conforme', styles['Heading2']), Spacer(1, 18)]
    lines=[f'Orden: {order.folio}',f'Cliente: {order.client.display_name}',f'RUT: {order.client.rut}',f'Producto: {order.get_product_type_display()}',* [f'{k}: {v}' for k,v in order.characteristics_display],f'Fecha: {timezone.localtime(receipt.created_at).strftime("%d/%m/%Y %H:%M:%S")}',f'Método de aceptación: {receipt.method}']
    for line in lines: story += [Paragraph(escape(line),styles['BodyText']),Spacer(1,8)]
    story += [Paragraph('Condiciones de garantía aceptadas',styles['Heading2']),Paragraph(escape(receipt.terms).replace('\n','<br/>'),styles['BodyText'])]
    story += [Spacer(1,10),Paragraph('Observaciones: '+escape(receipt.observations),styles['BodyText']),Spacer(1,10),Paragraph('Firma electrónica simple. No corresponde a firma electrónica avanzada.',styles['BodyText'])]
    if content: story += [Spacer(1,14),PDFImage(BytesIO(content),width=240,height=100)]
    SimpleDocTemplate(buffer,title='Comprobante de recepción conforme',author='Ópticas Amaru',pagesize=A4,rightMargin=45,leftMargin=45,topMargin=45,bottomMargin=45).build(story)
    receipt.pdf.save(Path(attempt.pdf_key).name,ContentFile(buffer.getvalue()))
    if receipt.pdf.name!=attempt.pdf_key:raise ValidationError('Colisión de archivo; reintente la entrega.')
    receipt.sha256=hashlib.sha256(buffer.getvalue()).hexdigest();receipt.save()
    order.status='Entregada';order.save();audit(user,'Recepción conforme · Entregada',order);audit(user,'Comprobante generado',receipt)
    return receipt


@transaction.atomic
def receive_inquiry(data, actor, *, submitted_code=None, organization_qr=None, staff_registration=False):
    """Entrada pública: no cambia fichas existentes ni crea cuentas de usuario."""
    from datetime import timedelta
    from rest_framework.exceptions import APIException
    class Conflict(APIException):
        status_code=409
    booking = data['kind'] == 'agenda'
    customer = None
    if data['kind'] in ('agenda', 'contacto', 'lentes') and actor and actor.is_authenticated:
        customer = Client.objects.filter(user=actor, active=True).select_related('agreement').first()
    if booking:
        from .agenda import AppointmentMode, AppointmentStatus, lock_agenda, next_seat
        from .membership import verified_agreement

        agenda = lock_agenda()
        if customer:
            data = {**data, 'registration_rut': customer.rut}
    registration = data['kind'] == 'registro' and data.get('agreement') is not None
    if registration and not organization_qr:
        agreement = Agreement.objects.select_for_update().get(pk=data['agreement'].pk)
        if (agreement.has_managed_union or not agreement.available
                or (data.get('agreement_role') == 'carga' and not agreement.allow_dependents)
                or (not staff_registration and (not agreement.code_available or agreement.code != submitted_code))):
            raise Conflict('El convenio ya no está disponible para este registro.')
    previous=Inquiry.objects.filter(idempotency_key=data['idempotency_key']).first()
    def checked_retry(row):
        # Un reintento conserva su reserva y nunca devuelve la confirmación de otra cuenta.
        owner_id = actor.pk if actor and actor.is_authenticated else None
        if (((booking or row.kind == 'agenda') and row.actor_id != owner_id)
                or any(getattr(row, key) != value for key, value in data.items())):
            raise Conflict('La referencia de envío ya fue utilizada. Recarga el formulario.')
        return row, False

    if previous:
        return checked_retry(previous)
    if booking:
        seat = next_seat(agenda, data['day'], data['slot'], data.get('registration_rut', ''), data['phone'])
    else:
        fields = {key: data.get(key, '') for key in ('kind', 'name', 'phone', 'email', 'service', 'reason', 'registration_rut')}
        fields.update(day=data.get('day'), slot=data.get('slot'), agreement=data.get('agreement'))
        recent = Inquiry.objects.filter(**fields, created_at__gte=timezone.now() - timedelta(minutes=5))
        if recent.exclude(status__in=['Cerrada', 'Cancelada']).exists():
            raise Conflict('Ya se recibió una solicitud equivalente recientemente. Espera antes de repetirla.')
    defaults = dict(data)
    if registration and data.get('privacy_version') and not staff_registration:
        defaults['privacy_accepted_at'] = timezone.now()
    if customer:
        defaults['client'] = customer
    if booking:
        agreement = verified_agreement(customer) if customer else None
        # El QR indica el canal de entrada. La modalidad exige una afiliación previa.
        if organization_qr and agreement != data['agreement']:
            agreement = None
        if agreement and not organization_qr:
            defaults['agreement'] = agreement
        defaults['appointment_mode'] = AppointmentMode.AGREEMENT if agreement else AppointmentMode.PRIVATE
        defaults['status'] = AppointmentStatus.CONFIRMED
        defaults['actor'] = actor if actor and actor.is_authenticated else None
    defaults['origin'] = ('administrative' if staff_registration else 'manual_code' if submitted_code and registration
        else 'qr_general' if data.get('source') == 'qr'
        else 'administrative' if actor and actor.is_authenticated and actor.has_perm('gestion.view_inquiry') else 'web')
    if data.get("agreement"):
        agreement = Agreement.objects.select_for_update().get(pk=data["agreement"].pk)
        if organization_qr:
            from .organization_qr import validate_qr
            validate_qr(agreement, **organization_qr)
            defaults['origin'] = 'qr_worker' if organization_qr['purpose'] == 'worker' else 'qr_inquiry'
            defaults['privacy_accepted_at'] = timezone.now()
        elif not registration and (not agreement.code_available
                or (submitted_code is not None and agreement.code != submitted_code)
                or (data.get("agreement_role") == "carga" and not agreement.allow_dependents)):
            raise Conflict("El convenio ya no está disponible para este registro.")
        if data['kind'] == 'registro':
            defaults["verification_state"] = "pendiente"
            if Inquiry.objects.filter(agreement=agreement, kind='registro', registration_rut=data['registration_rut'],
                                      verification_state__in=('pendiente', 'aprobada', 'inactiva')).exists():
                raise Conflict('Ya existe una afiliación para esos datos. Solicita su revisión.')
    obj,created=Inquiry.objects.get_or_create(idempotency_key=data['idempotency_key'],defaults=defaults)
    if not created:
        return checked_retry(obj)
    if obj.kind == 'registro' and not registration:
        client,new=Client.objects.get_or_create(rut=obj.registration_rut,defaults={
            'name':obj.name,'phone':obj.phone,'email':obj.email,'category':'particular','consent':False,'active':False})
        obj.client=client;obj.save(update_fields=['client'])
        if new: audit(actor,'Ficha pública pendiente de revisión; sin cuenta autenticada',client)
    elif registration and not organization_qr and actor and actor.is_authenticated:
        own = Client.objects.filter(rut=obj.registration_rut, user=actor, active=True).first()
        if own:
            obj.client = own
            obj.save(update_fields=['client'])
    if booking:
        AppointmentReservation.objects.create(inquiry=obj, day=obj.day, slot=obj.slot, seat=seat)
    if obj.agreement_id and (organization_qr or not booking):
        audit(actor, ('QR de organización: registro recibido' if obj.kind == 'registro' else 'QR de organización: consulta recibida')
              if organization_qr else 'Código de convenio: solicitud recibida', obj.agreement)
    audit(actor, 'Atención confirmada: ' + obj.source if booking else 'Solicitud pública recibida: ' + obj.source, obj)
    return obj,True
