"""API de sesión y permisos de Django. Ningún identificador sustituye la autorización."""
import logging
import re
import secrets
from datetime import date, datetime, time, timedelta
from django.utils import timezone
from pathlib import Path
from django.conf import settings
from django.contrib import admin
from .presentation import account_label
from django.contrib.auth import authenticate, login, logout
from django.core import signing
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction, IntegrityError
from django.db.models import Exists, F, OuterRef, Q
from .initial_documents import reference_response
from django.http import HttpResponse, FileResponse
from django.shortcuts import get_object_or_404, redirect
from django.middleware.csrf import get_token
from django.views.decorators.csrf import csrf_protect
from uuid import uuid4
from django.utils.decorators import method_decorator
from rest_framework import viewsets, serializers, permissions, status
from rest_framework.decorators import api_view, permission_classes, action
from rest_framework.response import Response
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError
from .models import *
from .serializers import *
from .services import audit, record_consent, convert_quote, accept_receipt
from .session_context import current_context, PUBLIC_CONTEXT

logger=logging.getLogger(__name__)

OPEN_INQUIRY_STATES = ('Nueva', 'En revisión')


@api_view(['GET'])
def staff_summary(request):
    from .commercial import PAYMENTS_FOR_REVIEW, stock_with_availability

    checks = (
        ('inquiries', 'view_inquiry', Inquiry.objects.filter(status__in=OPEN_INQUIRY_STATES)),
        ('quotes', 'view_quote', Quote.objects.filter(approved=False, order__isnull=True)),
        ('payments', 'view_transferpayment', TransferPayment.objects.filter(state__in=PAYMENTS_FOR_REVIEW)),
        ('workers', 'change_union', UnionMembership.objects.filter(state=UnionMembership.State.PENDING).filter(
            Q(accepted_at__isnull=False) | Q(origin='qr_worker'))),
        ('ready', 'view_order', Order.objects.filter(status='Disponible para retiro')),
        ('stock', 'view_inventory', stock_with_availability(Inventory.objects.filter(variant__active=True))
         .filter(available_units__gt=0, available_units__lte=F('minimum'))),
    )
    return Response({key: rows.count() for key, permission, rows in checks
                     if request.user.has_perm('gestion.' + permission)})


class ModelAccess(permissions.BasePermission):
    def has_permission(self,request,view):
        model=view.queryset.model
        if not request.user.is_authenticated: return False
        operation={'POST':'add','PUT':'change','PATCH':'change','DELETE':'delete'}.get(request.method,'view')
        return request.user.has_perm(f'gestion.{operation}_{model._meta.model_name}')


class Records(viewsets.ModelViewSet):
    permission_classes=[ModelAccess]
    http_method_names=['get','post','patch','head','options']
    def get_queryset(self):
        return self.queryset.order_by('-pk')
    def perform_create(self,serializer):
        with transaction.atomic():
            actor={'actor':self.request.user} if any(f.name=='actor' for f in serializer.Meta.model._meta.fields) else {}
            obj=serializer.save(**actor)
            if isinstance(obj,Client): record_consent(obj,self.request.user)
            audit(self.request.user,'Registro creado mediante API',obj)
    def perform_update(self,serializer):
        with transaction.atomic():
            # Bloqueo real: volver a validar contra la versión actual, no la leída antes del PATCH.
            serializer.instance=serializer.Meta.model.objects.select_for_update().get(pk=serializer.instance.pk)
            serializer.validate(dict(serializer.validated_data))
            obj=serializer.save()
            if isinstance(obj,Client): record_consent(obj,self.request.user)
            audit(self.request.user,'Actualización mediante API',obj)


class Clients(Records):
    queryset=Client.objects.select_related('agreement')
    serializer_class=ClientSerializer
    def get_queryset(self):
        qs=super().get_queryset()
        q=self.request.query_params.get('q','').strip()
        return qs.filter(Q(rut__icontains=q.replace('.','').upper())|Q(name__icontains=q)) if q else qs


class Prescriptions(Records):
    queryset=Prescription.objects.select_related('client')
    serializer_class=PrescriptionSerializer
    http_method_names=['get','post','head','options']


class Products(Records):
    queryset=Product.objects.all()
    serializer_class=ProductSerializer
    def get_permissions(self):
        return [permissions.AllowAny()] if self.request.method in ('GET','HEAD','OPTIONS') else super().get_permissions()
    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response['Cache-Control'] = 'private, no-store'
        return response

    def get_queryset(self):
        from .unions import membership_for
        client = self.catalog_client
        queryset = super().get_queryset().filter(active=True).select_related('brand', 'model', 'stock_category')
        if self.action in ('list', 'retrieve'):
            from django.db.models import Prefetch
            from .stock import catalog_variants
            queryset = queryset.prefetch_related(Prefetch(
                'stock_variants', queryset=catalog_variants(), to_attr='catalog_variants'))
        mining = self.request.query_params.get('scope') == 'mining'
        if mining:
            if not client or not membership_for(client):
                raise PermissionDenied('El catálogo minero requiere una afiliación vigente.')
            queryset = queryset.filter(mining_only=True)
        elif (not self.kwargs.get('pk') and not self.request.query_params.get('ids')) or not client or not membership_for(client):
            queryset = queryset.filter(mining_only=False)
        queryset = catalog_query(queryset, self.request)
        if self.action == 'list' and self.request.query_params.get('featured') == '1':
            return queryset[:8]
        return queryset

    @property
    def catalog_client(self):
        if not hasattr(self, '_catalog_client'):
            user = self.request.user
            self._catalog_client = Client.objects.select_related('agreement').filter(
                user=user, active=True).first() if user.is_authenticated else None
        return self._catalog_client

    def get_serializer_context(self):
        from .benefits import eligible
        context = super().get_serializer_context()
        client = self.catalog_client
        if client and self.action in ('list', 'retrieve'):
            context['catalog_benefits'] = tuple(eligible(client).order_by('pk'))
        return context
    @action(detail=True,methods=['get'])
    def image(self,request,pk=None):
        product=self.get_object()
        if product.mining_only:
            if not product.mining_image:
                return Response(status=404)
            response = FileResponse(product.mining_image.open('rb'), content_type='image/png' if product.mining_image.name.lower().endswith('.png') else 'image/jpeg')
            response['Cache-Control'] = 'private, no-store'
            return response
        if not product.image: return Response(status=404)
        if settings.R2_ENABLED: return redirect(product.image.url)
        return FileResponse(product.image.open('rb'),content_type='image/png' if product.image.name.lower().endswith('.png') else 'image/jpeg')

    @action(detail=True, methods=['get'], url_path=r'variant-image/(?P<variant_pk>[0-9]+)')
    def variant_image(self, request, pk=None, variant_pk=None):
        product = self.get_object()
        variant = get_object_or_404(product.stock_variants.exclude(image=''), pk=variant_pk, active=True)
        content_type = 'image/png' if variant.image.name.lower().endswith('.png') else 'image/jpeg'
        return FileResponse(variant.image.open('rb'), content_type=content_type)


def catalog_query(products, request):
    search = request.query_params.get("q", "").strip()[:180]
    category = request.query_params.get("category", "")
    if search:
        products = products.filter(Q(name__icontains=search) | Q(sku__icontains=search))
    if category:
        products = products.filter(category=category)
    stock_category = request.query_params.get('stock_category')
    if stock_category:
        if not stock_category.isdecimal():
            raise ValidationError('La categoría no es válida.')
        products = products.filter(stock_category_id=stock_category)
    ids = request.query_params.get('ids')
    if ids is not None:
        identifiers = ids.split(',')
        if len(identifiers) > 20 or any(not v.isascii() or not v.isdecimal() or len(v) > 18 for v in identifiers):
            raise ValidationError('Identificadores de catálogo no válidos.')
        products = products.filter(pk__in=identifiers)
    return products


class CatalogManagement(Records):
    queryset = Product.objects.all()
    serializer_class = ProductSerializer

    def get_queryset(self):
        return catalog_query(super().get_queryset(), self.request)

    @action(detail=True, methods=['get'])
    def image(self, request, pk=None):
        product = self.get_object()
        image = product.mining_image if product.mining_only else product.image
        if not image:
            return Response(status=404)
        response = FileResponse(image.open('rb'), content_type='image/png' if image.name.lower().endswith('.png') else 'image/jpeg')
        response['Cache-Control'] = 'private, no-store'
        return response


class Quotes(Records):
    queryset = (Quote.objects.select_related('client', 'prescription', 'agreement')
                .prefetch_related('lines__product')
                .annotate(converted=Exists(Order.objects.filter(quote_id=OuterRef('pk')))))
    serializer_class=QuoteSerializer

    def get_queryset(self):
        queryset = super().get_queryset()
        if self.action != 'list':
            return queryset

        filters = self.request.query_params
        if filters.get('estado') == 'pendientes':
            queryset = queryset.filter(approved=False, converted=False)
        rut = filters.get('rut', '').strip()
        if rut:
            compact = rut.replace('.', '').replace(' ', '')
            if '-' not in compact and re.fullmatch(r'[0-9]{7,8}[0-9kK]', compact):
                compact = f'{compact[:-1]}-{compact[-1]}'
            try:
                queryset = queryset.filter(client__rut=normalize_rut(compact))
            except DjangoValidationError as exc:
                raise ValidationError({'rut': exc.messages}) from exc

        folio = filters.get('folio', '').strip().upper()
        if folio:
            match = re.fullmatch(r'COT-([0-9]{6,18})(?:-([0-9A-F]{12}))?', folio)
            if not match:
                raise ValidationError({'folio': 'Ingresa el folio COT completo o su número, por ejemplo COT-000001.'})
            queryset = queryset.filter(pk=int(match[1]))
            if match[2]:
                quote = queryset.first()
                if not quote or quote.folio != folio:
                    queryset = queryset.none()

        dates = {}
        for key in ('desde', 'hasta'):
            if filters.get(key):
                try:
                    day = date.fromisoformat(filters[key])
                    # The upper bound is exclusive, so it includes the full final day.
                    if key == 'hasta':
                        day += timedelta(days=1)
                    dates[key] = timezone.make_aware(datetime.combine(day, time.min))
                except (ValueError, OverflowError) as exc:
                    raise ValidationError({key: 'Ingresa una fecha válida.'}) from exc
        if dates.get('desde') and dates.get('hasta') and dates['desde'] >= dates['hasta']:
            raise ValidationError({'hasta': 'La fecha final debe ser igual o posterior a la inicial.'})
        if 'desde' in dates:
            queryset = queryset.filter(created_at__gte=dates['desde'])
        if 'hasta' in dates:
            queryset = queryset.filter(created_at__lt=dates['hasta'])

        # Folios encode the primary key as their numeric component.
        ordering = {
            'fecha-desc': ('-created_at', '-pk'), 'fecha-asc': ('created_at', 'pk'),
            'folio-asc': ('pk',), 'folio-desc': ('-pk',),
        }
        order = filters.get('orden', 'fecha-desc')
        if order not in ordering:
            raise ValidationError({'orden': 'Ordenamiento no válido.'})
        return queryset.order_by(*ordering[order])

    @action(detail=True,methods=['post'],url_path='items')
    def items(self,request,pk=None):
        if not request.user.has_perm('gestion.change_quote'): raise PermissionDenied()
        class LineInput(serializers.Serializer):
            product=serializers.PrimaryKeyRelatedField(queryset=Product.objects.filter(active=True))
            quantity=serializers.IntegerField(min_value=1,max_value=999)
            unit_price=serializers.DecimalField(max_digits=12,decimal_places=0,min_value=0)
        data=LineInput(data=request.data);data.is_valid(raise_exception=True)
        with transaction.atomic():
            q=Quote.objects.select_for_update().get(pk=self.get_object().pk)
            if q.approved or Order.objects.filter(quote=q).exists():raise ValidationError('Solo se pueden incorporar productos a un borrador sin OT.')
            try:
                with transaction.atomic():QuoteLine.objects.create(quote=q,**data.validated_data)
            except IntegrityError:raise ValidationError('Este producto ya pertenece a la cotización.')
            q.amount=sum(line.quantity*line.unit_price for line in q.lines.all());q.save()
            audit(request.user,'Producto incorporado a cotización',q)
        return Response(self.get_serializer(q).data)
    @action(detail=True,methods=['post'],url_path='convert')
    def convert(self,request,pk=None):
        if not request.user.has_perm('gestion.add_order'): raise PermissionDenied()
        q=self.get_object()
        try:
            obj=convert_quote(q.pk,request.user,request.data.get('inventory') or None)
        except (DjangoValidationError,Inventory.DoesNotExist) as exc:
            raise ValidationError(getattr(exc,'messages',['Inventario no válido.']))
        return Response(OrderSerializer(obj).data)


class OwnedRead(permissions.BasePermission):
    def has_permission(self,request,view):
        from .membership import representative_for
        return request.user.is_authenticated and representative_for(request.user) is None


class Orders(viewsets.ReadOnlyModelViewSet):
    queryset=Order.objects.select_related('client','prescription','quote')
    serializer_class=OrderSerializer
    permission_classes=[OwnedRead]
    def get_queryset(self):
        qs=self.queryset.order_by('-pk')
        u=self.request.user
        if not u.has_perm('gestion.view_order'): qs=qs.filter(client__user=u, client__active=True)
        state=self.request.query_params.get('status')
        return qs.filter(status=state) if state else qs
    @action(detail=True,methods=['post'])
    def state(self,request,pk=None):
        if not request.user.has_perm('gestion.change_order'): raise PermissionDenied()
        with transaction.atomic():
            obj=Order.objects.select_for_update().get(pk=self.get_object().pk)
            value=request.data.get('status')
            if obj.status in ('Entregada','Cancelada') or not isinstance(value,str) or value not in dict(Order.STATES) or value in ('Entregada','Cancelada'):
                raise ValidationError('Estado inválido. La entrega se registra desde el documento.')
            before=obj.status;obj.status=value;obj.save()
            from .pickup import sync_order_state
            sync_order_state(obj, before, request.user)
            audit(request.user,f'{before} → {value}',obj)
        return Response(self.get_serializer(obj).data)
    @action(detail=True,methods=['get'])
    def preview(self,request,pk=None):
        obj=self.get_object()
        if not request.user.has_perm('gestion.add_receipt') and obj.client.user_id!=request.user.pk:
            raise PermissionDenied()
        config=SiteConfiguration.objects.first()
        terms=config.display_terms if config else SiteConfiguration._meta.get_field('warranty_terms').get_default()
        from .pickup import requires_pickup
        payload={'pickup_required': requires_pickup(obj), 'order':obj.pk,'terms':terms,'client':obj.client.display_name,'rut':obj.client.rut,
                 'product':obj.characteristics,'status':obj.status,'updated':obj.updated_at.isoformat()}
        # Sello del servidor: evita confirmar condiciones distintas de las revisadas.
        return Response({**payload,'review_token':signing.dumps(payload,salt='delivery-review')})
    @action(detail=True,methods=['post'])
    def deliver(self,request,pk=None):
        obj=self.get_object()
        if not request.user.has_perm('gestion.add_receipt') and obj.client.user_id!=request.user.pk:
            raise PermissionDenied()
        token=request.data.get('review_token','')
        if not isinstance(token,str) or len(token)>16000:raise ValidationError('La revisión del documento no es válida.')
        try:
            reviewed=signing.loads(token,salt='delivery-review',max_age=600)
        except (signing.BadSignature,TypeError): raise ValidationError('Vuelva a revisar el documento; la revisión expiró o no es válida.')
        if reviewed['order']!=obj.pk: raise ValidationError('La revisión corresponde a otro pedido.')
        if request.data.get('accepted') is not True: raise ValidationError('Debe confirmar la recepción.')
        signature=request.data.get('signature','')
        if not signature: raise ValidationError('Dibuje la firma simple de recepción.')
        pickup_proof=request.data.get('pickup_proof','')
        if not isinstance(pickup_proof,str) or len(pickup_proof)>2000:
            raise ValidationError('La validación del retiro no es válida.')
        try:
            receipt=accept_receipt(obj.pk,request.user,True,signature,terms=reviewed['terms'],
                expected_updated=reviewed['updated'],observations=request.data.get('observations',''),pickup_proof=pickup_proof)
        except DjangoValidationError as exc: raise ValidationError(exc.messages)
        except Exception:
            logger.exception('Entrega no completada para OT %s',obj.pk)
            return Response({'detail':'No se pudo confirmar la respuesta de entrega. Consulte el estado antes de reintentar.'},status=503)
        return Response(ReceiptSerializer(receipt).data)


class Warranties(Records):
    queryset=Warranty.objects.select_related('order__client')
    serializer_class=WarrantySerializer


class Inquiries(viewsets.GenericViewSet):
    queryset=Inquiry.objects.all()
    serializer_class=InquirySerializer
    permission_classes=[ModelAccess]
    def get_permissions(self):
        return [permissions.AllowAny()] if self.action=='create' else super().get_permissions()
    def get_queryset(self):
        qs=self.queryset.select_related('client','agreement').order_by('-created_at')
        state=self.request.query_params.get('status','')
        scope = self.request.query_params.get('scope')
        if scope == 'agenda':
            qs = qs.filter(kind='agenda')
            history = self.request.query_params.get('period') == 'all'
            if not history and not self.request.query_params.get('day') and not self.request.query_params.get('reference'):
                qs = qs.filter(day__gte=timezone.localdate())
            qs = qs.order_by('-day', '-slot', '-pk') if history else qs.order_by('day', 'slot', 'pk')
            client = self.request.query_params.get('client')
            if client:
                if not re.fullmatch(r'[0-9]{1,18}', client):
                    raise ValidationError('Ficha de cliente inválida.')
                qs = qs.filter(client_id=client)
        elif scope == 'requests':
            qs = qs.exclude(kind='agenda')
        verification=self.request.query_params.get('verification','')
        if verification=='all': qs=qs.exclude(verification_state='')
        elif verification: qs=qs.filter(verification_state=verification)
        day=self.request.query_params.get('day','')
        agreement = self.request.query_params.get('agreement', '')
        reference = self.request.query_params.get('reference', '').strip().upper()
        if reference:
            match = re.fullmatch(r'AT-([0-9]{1,18})', reference)
            if not match:
                raise ValidationError('Ingresa una referencia de atención válida.')
            qs = qs.filter(pk=int(match[1]))
        if agreement:
            if not re.fullmatch(r'[0-9]{1,18}', agreement):
                raise ValidationError('Convenio no válido.')
            qs = qs.filter(agreement_id=agreement)
        if state == 'pendientes': qs=qs.filter(status__in=OPEN_INQUIRY_STATES)
        elif state: qs=qs.filter(status=state)
        if day:
            from datetime import date
            try: parsed=date.fromisoformat(day)
            except ValueError: raise ValidationError('Fecha de filtro inválida.')
            qs = qs.filter(day=parsed) if scope == 'agenda' else qs.filter(created_at__date=parsed)
        return qs
    def list(self,request):
        rows=self.paginate_queryset(self.get_queryset())
        return self.get_paginated_response(self.get_serializer(rows,many=True).data)
    def retrieve(self,request,pk=None):
        return Response(self.get_serializer(self.get_object()).data)
    @method_decorator(csrf_protect)
    def create(self,request):
        return create_inquiry(request)
    def partial_update(self,request,pk=None):
        from .agenda import change_appointment, lock_agenda

        selected = self.get_object()
        with transaction.atomic():
            if selected.kind == 'agenda':
                agenda = lock_agenda()
                obj = Inquiry.objects.select_for_update().get(pk=selected.pk)
                change_appointment(agenda, obj, request.data, request.user)
            else:
                obj = Inquiry.objects.select_for_update().get(pk=selected.pk)
                value = request.data.get('status')
                if not isinstance(value, str) or value not in dict(Inquiry.STATES):
                    raise ValidationError('Estado inválido.')
                obj.status = value
                obj.actor = request.user
                obj.save(update_fields=['status', 'actor', 'updated_at'])
                audit(request.user, 'Solicitud: ' + value, obj)
        return Response(self.get_serializer(obj).data)


@api_view(['POST'])
@permission_classes([permissions.AllowAny])
@csrf_protect
def public_attention(request):
    if not isinstance(request.data, dict) or request.data.get('kind') not in ('agenda', 'contacto'):
        raise ValidationError('Selecciona atención o contacto.')
    return create_inquiry(request)


def create_inquiry(request):
    from .attention import check_submission_rate
    from .services import receive_inquiry
    check_submission_rate(request)
    form = InquirySerializer(data=request.data)
    form.is_valid(raise_exception=True)
    try:
        obj, created = receive_inquiry(form.validated_data, request.user,
                                       submitted_code=str(request.data.get('agreement_code', '')).strip().lower())
    except IntegrityError:
        return Response({'detail': 'Ese horario ya tiene una solicitud. Selecciona otro.'}, status=409)
    from .agenda import AppointmentStatus, appointment_confirmation

    result = {'reference': str(obj.token), 'public_reference': obj.public_reference, 'created': created,
              'detail': 'La afiliación queda pendiente de validar.' if obj.kind == 'registro' and obj.agreement_id
                        else 'Solicitud registrada con éxito.'}
    if obj.kind == 'agenda':
        result['appointment'] = appointment_confirmation(obj)
        result['detail'] = ('¡Tu atención ha sido agendada correctamente!' if obj.status == AppointmentStatus.CONFIRMED
                            else 'Esta atención ya está registrada. Revisa su estado.')
    return Response(result, status=201 if created else 200, headers={'Cache-Control': 'no-store'})


class Receipts(viewsets.ReadOnlyModelViewSet):
    queryset=Receipt.objects.select_related('order__client')
    serializer_class=ReceiptSerializer
    permission_classes=[OwnedRead]
    def get_queryset(self):
        qs=self.queryset.order_by('-created_at')
        return qs if self.request.user.has_perm('gestion.view_receipt') else qs.filter(order__client__user=self.request.user)
    @action(detail=True,methods=['get'],url_path='pdf')
    def pdf(self,request,pk=None):
        obj=self.get_object()
        return private_file(request,obj,obj.pdf)


def private_file(request,obj,file):
    if not file: return Response(status=404)
    audit(request.user,'Acceso a documento privado',obj)
    if isinstance(obj, Prescription):
        copy = reference_response(request, obj, 'receta', attachment=True)
        if copy is not None:
            return copy
    if settings.R2_ENABLED:
        response=Response({'url':file.url,'expires_in':settings.R2_URL_SECONDS})
    else: response=FileResponse(file.open('rb'),as_attachment=True,filename=Path(file.name).name)
    response['Cache-Control']='private, no-store'
    response['Referrer-Policy']='no-referrer'
    return response


@api_view(['GET'])
def prescription_file(request,pk):
    obj=get_object_or_404(Prescription,pk=pk)
    if not request.user.has_perm('gestion.view_prescription') and obj.client.user_id!=request.user.pk: raise PermissionDenied()
    return private_file(request,obj,obj.file)


class Audits(viewsets.ReadOnlyModelViewSet):
    queryset=Audit.objects.all()
    serializer_class=AuditSerializer
    permission_classes=[ModelAccess]


class Inventories(Records):
    queryset=Inventory.objects.all()
    serializer_class=InventorySerializer

    @transaction.atomic
    def perform_create(self, serializer):
        from .stock import move

        quantity = serializer.validated_data.get('quantity', 0)
        item = serializer.save(quantity=0)
        if quantity:
            movement = move(item.pk, self.request.user, kind='entry', quantity=quantity,
                            reason='Saldo inicial desde inventario anterior', operation=uuid4())
            item.quantity = movement.after
        audit(self.request.user, 'Registro de inventario creado mediante API', item)

    @transaction.atomic
    def perform_update(self, serializer):
        from .stock import move
        obj=Inventory.objects.select_for_update().get(pk=serializer.instance.pk)
        values=dict(serializer.validated_data)
        quantity=values.pop('quantity',obj.quantity)
        if quantity != obj.quantity:
            import uuid
            move(obj.pk,self.request.user,kind='adjustment',quantity=quantity,reason='Ajuste desde inventario anterior',operation=uuid.uuid4())
        serializer.instance=obj
        serializer.validated_data.pop('quantity',None)
        serializer.save()


class Agreements(Records):
    queryset=Agreement.objects.select_related('union')
    serializer_class=AgreementSerializer

    def get_queryset(self):
        queryset = super().get_queryset()
        if self.action == 'list' and self.request.query_params.get('tipo') == 'tradicional':
            queryset = queryset.filter(union__isnull=True)
        return queryset

    @action(detail=True, methods=['post'], url_path='manage-code', permission_classes=[permissions.IsAuthenticated])
    @transaction.atomic
    def manage_code(self, request, pk=None):
        if not request.user.has_perm('gestion.change_agreement'):
            raise PermissionDenied()
        agreement = get_object_or_404(Agreement.objects.select_for_update(), pk=pk)
        if agreement.has_managed_union:
            raise ValidationError('Los sindicatos con cuentas se administran desde su panel.')
        operation = request.data.get('operation')
        if operation == 'rotate':
            previous = agreement.code
            agreement.code = secrets.token_hex(10)
            agreement.code_enabled = True
            event = 'regenerado' if previous else 'creado'
        elif operation == 'revoke' and agreement.code:
            agreement.code = None
            agreement.code_enabled = False
            event = 'revocado'
        elif operation in ('enable', 'disable') and agreement.code:
            agreement.code_enabled = operation == 'enable'
            event = 'habilitado' if agreement.code_enabled else 'desactivado'
        else:
            raise ValidationError('Acción no válida para el estado del código.')
        try:
            with transaction.atomic():
                agreement.save(update_fields=['code', 'code_enabled'])
        except IntegrityError as exc:
            raise ValidationError('No se pudo asignar un código único. Intenta de nuevo.') from exc
        audit(request.user, f'Código de convenio: {event}', agreement)
        return Response(self.get_serializer(agreement).data, headers={'Cache-Control': 'private, no-store'})

    @action(detail=True, methods=['get'], url_path='code-history')
    def code_history(self, request, pk=None):
        if not request.user.has_perm('gestion.change_agreement'):
            raise PermissionDenied()
        agreement = self.get_object()
        events = Audit.objects.filter(model='agreement', record_id=agreement.pk).filter(
            Q(action__startswith='Código de convenio:') | Q(action='Registro creado mediante API')
        ).order_by('-at', '-pk')
        page = self.paginate_queryset(events)
        return self.get_paginated_response(AuditSerializer(page, many=True).data)

    @action(detail=True, methods=['get'])
    def qr(self, request, pk=None):
        from io import BytesIO
        from urllib.parse import urlencode
        import qrcode
        from .attention import public_configuration

        agreement = self.get_object()
        base = public_configuration(request)['url']
        if not base or not agreement.code_available:
            raise ValidationError('Se requiere un convenio vigente con código y una dirección HTTPS configurada.')
        url = base.split('?', 1)[0] + '?' + urlencode({'origen': 'qr', 'convenio': agreement.code})
        if request.query_params.get('image') == 'png':
            output = BytesIO()
            qrcode.make(url, box_size=10, border=4).save(output, format='PNG')
            response = HttpResponse(output.getvalue(), content_type='image/png')
        else:
            response = Response({'url': url})
        response['Cache-Control'] = 'no-store'
        return response


class VerificationInput(serializers.Serializer):
    approved = serializers.BooleanField()
    identity_verified = serializers.BooleanField(default=False)
    method = serializers.ChoiceField(choices=['nomina', 'responsable', 'presencial'])
    note = serializers.CharField(max_length=500, min_length=5)


@api_view(['POST'])
def verify_agreement(request, pk):
    if not request.user.has_perms(['gestion.change_agreement', 'gestion.view_inquiry']):
        raise PermissionDenied()
    form = VerificationInput(data=request.data)
    form.is_valid(raise_exception=True)
    values = form.validated_data
    inquiry = review_membership(request.user, pk, values)
    return Response(InquirySerializer(inquiry).data)


class VerificationConflict(APIException):
    status_code = 409


def review_membership(user, pk, values, organization_id=None, *, expected='pendiente'):
    with transaction.atomic():
        candidates = Inquiry.objects.filter(agreement__isnull=False)
        if organization_id is not None:
            candidates = candidates.filter(agreement_id=organization_id)
        reference = get_object_or_404(candidates, pk=pk)
        agreement = Agreement.objects.select_for_update().get(pk=reference.agreement_id)
        inquiry = Inquiry.objects.select_for_update().get(pk=pk)
        if inquiry.verification_state != expected:
            raise VerificationConflict('La solicitud ya fue revisada.')
        if organization_id is not None and not agreement.available:
            raise PermissionDenied('El convenio no está vigente.')
        if values['approved']:
            if hasattr(agreement, 'union'):
                raise ValidationError('Gestiona la vinculación desde el Panel del Sindicato.')
            if not agreement.available or (inquiry.agreement_role == 'carga' and not agreement.allow_dependents):
                raise ValidationError('El convenio no admite esta aprobación actualmente.')
            requires_identity = inquiry.origin in ('qr_worker', 'manual_code', 'administrative')
            if requires_identity and not values.get('identity_verified'):
                raise ValidationError('Verifica expresamente la identidad y la autorización de vinculación antes de aprobar.')
            if inquiry.client_id:
                client = get_object_or_404(Client.objects.select_for_update(), pk=inquiry.client_id)
            elif requires_identity:
                if not user.has_perm('gestion.change_client'):
                    raise PermissionDenied('Ópticas Amaru debe verificar y asociar la ficha antes de aprobar.')
                client = Client.objects.select_for_update().filter(rut=inquiry.registration_rut).first()
                if client and not client.active:
                    raise ValidationError('La ficha existente está inactiva. Requiere su revisión independiente.')
                if client is None:
                    client = Client.objects.create(rut=inquiry.registration_rut, name=inquiry.name, phone=inquiry.phone,
                        email=inquiry.email, category='convenio', agreement=agreement, consent=False)
                    audit(user, 'Ficha creada tras verificar registro QR e identidad', client)
                inquiry.client = client
            else:
                raise ValidationError('La solicitud necesita una ficha verificada.')
            if client.agreement_id and client.agreement_id != agreement.pk:
                raise VerificationConflict('La ficha tiene otro convenio. Revisa la vinculación antes de aprobar.')
            if requires_identity and client.union_memberships.filter(state='active').exists():
                raise VerificationConflict('La ficha tiene una afiliación sindical activa. Revisa el traslado por separado.')
            client.agreement = agreement
            client.category = 'convenio'
            client.save(update_fields=['agreement', 'category', 'updated_at'])
        inquiry.verification_state = 'aprobada' if values['approved'] else 'rechazada'
        inquiry.verification_method = values['method']
        inquiry.verification_note = values['note']
        inquiry.verified_by = user
        inquiry.verified_at = timezone.now()
        inquiry.save(update_fields=['client', 'verification_state', 'verification_method', 'verification_note', 'verified_by', 'verified_at', 'updated_at'])
        audit(user, 'Verificación de convenio: ' + inquiry.verification_state, inquiry)
    return inquiry


@api_view(['GET', 'POST'])
def client_agreement(request, pk):
    if not request.user.has_perms(['gestion.view_client', 'gestion.view_agreement']):
        raise PermissionDenied()
    if request.method == 'POST':
        return record_visit(request, pk, by_agreement=True)
    client = get_object_or_404(Client.objects.select_related('agreement'), pk=pk)
    from .unions import membership_for
    membership = membership_for(client)
    if request.method == 'GET' and membership:
        return Response({'agreement': membership.union.agreement.display_name, 'available': True,
                         'verified': True, 'role': membership.role, 'pending': False})
    pending = client.union_memberships.select_related('union__agreement').order_by('-changed_at').first()
    if request.method == 'GET' and pending:
        return Response({'agreement': pending.union.agreement.display_name, 'available': pending.union.agreement.available,
                         'verified': False, 'role': pending.role, 'pending': pending.state == 'pending'})
    latest = client.inquiries.filter(agreement_id=client.agreement_id).exclude(
        verification_state='').order_by('-created_at', '-pk').first() if client.agreement_id else None
    from .membership import verified_agreement
    return Response({'agreement': client.agreement.display_name if client.agreement else None,
        'available': client.agreement.available if client.agreement else False,
        'verified': bool(verified_agreement(client)), 'role': latest.agreement_role if latest else None,
        'pending': client.inquiries.filter(verification_state='pendiente').exists()})


@api_view(['POST'])
def client_visit(request, pk):
    return record_visit(request, pk, by_agreement=False)


@transaction.atomic
def record_visit(request, pk, *, by_agreement):
    from .membership import verified_agreement
    if not request.user.has_perms(['gestion.view_client', 'gestion.add_request']):
        raise PermissionDenied()
    client = get_object_or_404(Client.objects.select_related('agreement'), pk=pk, active=True)
    agreement = verified_agreement(client, lock=True) if by_agreement else None
    if by_agreement and not agreement:
        raise ValidationError('El cliente necesita una afiliación vigente y validada.')
    service = 'Atención presencial por convenio' if agreement else 'Atención presencial particular'
    row = Inquiry.objects.create(idempotency_key=uuid4(), client=client, agreement=agreement, origin='in_person',
        name=client.name, phone=client.phone, email=client.email, kind='presencial', status='Contactada',
        service=service, reason=service, actor=request.user)
    audit(request.user, service + ' registrada', row)
    return Response({'detail': 'Atención registrada.', 'public_reference': row.public_reference}, status=201)


def session_payload(request):
    user=request.user
    client=Client.objects.select_related('agreement').filter(user=user).first() if user.is_authenticated else None
    from .membership import representative_for, verified_agreement
    from .unions import membership_for, representative_union
    union = representative_union(user) if user.is_authenticated else None
    membership = membership_for(client) if client and client.active else None
    representative = representative_for(user) if user.is_authenticated else None
    django_admin = admin.site.has_permission(request) and (
        user.is_superuser or user.has_perm('auth.view_user')
        or user.has_perm('gestion.change_siteconfiguration')
    )
    staff_groups = set(user.groups.filter(name__in=('Administrador', 'Vendedor', 'Taller')).values_list('name', flat=True)) if user.is_authenticated else set()
    staff = user.is_authenticated and (user.is_superuser or staff_groups
        or user.has_perm('gestion.view_client') or user.has_perm('gestion.view_transferpayment'))
    agreement = verified_agreement(client) if client and client.active else None
    role = ''
    if staff:
        role = ('Administrador' if user.is_superuser or 'Administrador' in staff_groups else
                'Taller' if 'Taller' in staff_groups else 'Vendedor' if 'Vendedor' in staff_groups else 'Personal')
    elif union or representative:
        role = 'Representante'
    elif user.is_authenticated:
        role = 'Trabajador asociado' if agreement else 'Cliente'
    organization = representative.agreement if representative else agreement
    return {'union': bool(union), 'mining': bool(membership), 'representative': bool(representative), 'authenticated':user.is_authenticated,'django_admin': django_admin,'username':user.get_username() if user.is_authenticated else None,
        'staff': bool(staff), 'display_name': client.display_name if client and client.active else account_label(user, role),
        'client_active': bool(client and client.active), 'has_benefits': bool(agreement),
        'academic_checkout_without_prescription': settings.ACADEMIC_CHECKOUT_WITHOUT_PRESCRIPTION,
        'client_id':client.pk if client and client.active else None,'permissions':sorted(user.get_all_permissions()) if user.is_authenticated else [],
        'role_label': role, 'organization_name': organization.display_name if organization else '',
        'context': current_context(request), 'csrf':get_token(request),
        'storage':'r2' if settings.R2_ENABLED else 'local-private'}


@api_view(['GET'])
@permission_classes([permissions.AllowAny])
def session(request):
    response=Response(session_payload(request))
    response['Cache-Control']='no-store'
    return response


@api_view(['POST'])
@permission_classes([permissions.AllowAny])
@csrf_protect
def sign_in(request):
    from .auth import LOGIN_RETRY_MESSAGE
    class Credentials(serializers.Serializer):
        username=serializers.CharField(max_length=254)
        password=serializers.CharField(max_length=1024,trim_whitespace=False)
    credentials=Credentials(data=request.data);credentials.is_valid(raise_exception=True)
    user=authenticate(request,**credentials.validated_data)
    retry_after = getattr(request, 'amaru_retry_after', None)
    if retry_after:
        return Response({'detail': LOGIN_RETRY_MESSAGE}, status=429, headers={'Retry-After': str(retry_after)})
    if not user: return Response({'detail':'El usuario o la contraseña no son correctos.'},status=400)
    login(request,user)
    return Response({'detail':'Sesión iniciada.', **session_payload(request)}, headers={'Cache-Control': 'no-store'})


@api_view(['POST'])
def sign_out(request):
    logout(request)
    return Response({'detail':'Sesión cerrada.', 'context': PUBLIC_CONTEXT}, headers={'Cache-Control': 'no-store'})


@api_view(['GET','PATCH'])
def configuration(request):
    if not request.user.has_perm('gestion.change_siteconfiguration'): raise PermissionDenied()
    obj=SiteConfiguration.objects.first()
    if request.method=='PATCH':
        terms=request.data.get('warranty_terms','')
        if not isinstance(terms,str):raise ValidationError('Las condiciones deben ser texto.')
        terms=terms.strip()
        if not terms or len(terms)>12000: raise ValidationError('Condiciones requeridas, máximo 12000 caracteres.')
        with transaction.atomic():
            obj=obj or SiteConfiguration()
            obj.warranty_terms=terms;obj.save(update_fields=['warranty_terms'] if obj.pk else None);audit(request.user,'Condiciones de garantía actualizadas',obj)
    return Response({'warranty_terms':obj.display_terms if obj else SiteConfiguration._meta.get_field('warranty_terms').get_default()})
