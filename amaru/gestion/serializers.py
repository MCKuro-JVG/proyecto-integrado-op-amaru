"""Contratos de la API; los identificadores de archivos privados no son URLs públicas."""
from django.utils import timezone
from django.core.exceptions import ValidationError as ModelValidationError
from rest_framework import serializers
from .models import *
from .validators import normalize_rut
from .initial_rules import field_label, label


class DisplaySerializer(serializers.ModelSerializer):
    related_labels = {
        'brand_name': 'Brand', 'model_name': 'ProductModel', 'supplier_name': 'Supplier',
        'category_name': 'StockCategory', 'stock_category_name': 'StockCategory', 'product_name': 'Product',
    }

    def to_representation(self, obj):
        data = super().to_representation(obj)
        for key, value in data.items():
            related = self.related_labels.get(key)
            data[key] = label(related, 'name', value) if related else field_label(obj, key, value)
        return data

    def update(self, instance, validated_data):
        # Guardar otro campo no debe reemplazar el texto original por su rótulo.
        for key, value in list(validated_data.items()):
            if isinstance(value, str):
                original = getattr(instance, key, None)
                if value != original and value == field_label(instance, key, original):
                    validated_data[key] = original
        return super().update(instance, validated_data)


class ClientSerializer(DisplaySerializer):

    class Meta:
        model=Client
        fields=['id','rut','name','phone','email','category','agreement','consent','active','created_at','updated_at']
        read_only_fields=['created_at','updated_at']
    def validate_rut(self,value):
        try: value=normalize_rut(value)
        except ModelValidationError as exc: raise serializers.ValidationError('Ingresa un RUT válido.') from exc
        qs=Client.objects.filter(rut=value)
        if self.instance: qs=qs.exclude(pk=self.instance.pk)
        if qs.exists(): raise serializers.ValidationError('El RUT ya está registrado.')
        return value
    def validate(self,data):
        category=data.get('category',getattr(self.instance,'category',None))
        if category=='convenio' and not data.get('agreement',getattr(self.instance,'agreement_id',None)):
            raise serializers.ValidationError({'agreement':'Seleccione un convenio.'})
        if category=='particular': data['agreement']=None
        return data


class PrescriptionSerializer(serializers.ModelSerializer):
    status=serializers.CharField(read_only=True)
    file=serializers.FileField(write_only=True,required=True)
    class Meta:
        model=Prescription
        fields=['id','client','issued_on','file','physical_reference','status','created_at']
        read_only_fields=['created_at']
    def validate_issued_on(self,value):
        if value>timezone.localdate(): raise serializers.ValidationError('La fecha no puede ser futura.')
        return value
    def validate_file(self,value):
        from .validators import validate_document
        validate_document(value)
        return value


class ProductSerializer(DisplaySerializer):
    stock_category_name=serializers.CharField(source='stock_category.name',read_only=True,allow_null=True)
    brand_name = serializers.CharField(source='brand.name', read_only=True, default='')
    model_name = serializers.CharField(source='model.name', read_only=True, default='')
    image_url=serializers.SerializerMethodField()
    image=serializers.ImageField(write_only=True,required=False)
    class Meta:
        model=Product
        fields=['id','sku','display_sku','name','category','description','lens_type','variants','crystal','treatments','color','reference_price','direct_checkout','requires_prescription','image','image_url','active','mining_only','brand','brand_name','model','model_name','stock_category','stock_category_name','material']

    def to_representation(self, product):
        data = super().to_representation(product)
        variants = getattr(product, 'catalog_variants', None)
        if variants is None:
            return data
        from .stock import catalog_availability
        options = catalog_availability(product)
        data['available_variants'] = [label for label, (_, quantity) in options.items() if quantity > 0]
        data['variant_options'] = [{
            'label': label, 'available_quantity': quantity, 'color': variant.color if variant else '',
            'size': variant.size if variant else '',
            'image_url': f'/api/products/{product.pk}/variant-image/{variant.pk}/'
                         if variant and variant.active and variant.image else None,
        } for label, (variant, quantity) in options.items()]
        data['availability'] = 'available' if data['available_variants'] else 'out'
        if product.reference_price is not None:
            from .benefits import calculate
            _, amount, benefit = calculate(None, [{'product': product, 'price': product.reference_price,
                'quantity': 1}], available=self.context.get('catalog_benefits', ()), unit_preview=True)
            data['catalog_price'] = str(amount)
            data['catalog_benefit'] = label('AgreementBenefit', 'name', benefit.get('name'))
        return data
    def validate(self, data):
        if self.instance and data.get('sku', self.instance.sku) != self.instance.sku:
            raise serializers.ValidationError({'sku': 'El código del producto se conserva para mantener el historial.'})
        model = data.get('model', getattr(self.instance,'model',None))
        brand = data.get('brand', getattr(self.instance,'brand',None))
        if model and model.brand_id != getattr(brand,'pk',None):
            raise serializers.ValidationError({'model':'Selecciona un modelo de la marca indicada.'})
        if self.instance and 'variants' in data:
            used = self.instance.stock_variants.exclude(label='').values_list('label',flat=True)
            if any(label not in data['variants'] for label in used):
                raise serializers.ValidationError({'variants':'Conserva las variantes inventariables. Puedes desactivarlas desde Inventario.'})
        return data
    def get_image_url(self,obj):
        view = self.context.get('view')
        prefix = 'catalog-management' if view and view.basename == 'catalog-management' else 'products'
        return f'/api/{prefix}/{obj.pk}/image/' if (obj.mining_image if obj.mining_only else obj.image) else None

    def image_fields(self, data, instance=None):
        upload = data.pop('image', None)
        mining = data.get('mining_only', getattr(instance, 'mining_only', False))
        if instance and mining != instance.mining_only:
            data['image'] = ''
            data['mining_image'] = ''
        if upload:
            data['mining_image' if mining else 'image'] = upload
        return data

    def create(self, validated_data):
        return super().create(self.image_fields(validated_data))

    def update(self, instance, validated_data):
        return super().update(instance, self.image_fields(validated_data, instance))

    def validate_variants(self, value):
        if not isinstance(value, list) or len(value) > 20 or any(not isinstance(v, str) or not 1 <= len(v.strip()) <= 80 for v in value):
            raise serializers.ValidationError('Indica hasta 20 variantes de entre 1 y 80 caracteres.')
        labels = [v.strip() for v in value]
        if len({v.casefold() for v in labels}) != len(labels):
            raise serializers.ValidationError('Las variantes deben ser diferentes.')
        return labels

    def validate_name(self, value):
        matches = Product.objects.filter(name__iexact=value.strip())
        if self.instance:
            matches = matches.exclude(pk=self.instance.pk)
        if matches.exists():
            raise serializers.ValidationError("Ya hay un producto con ese nombre.")
        return value.strip()

    def validate_image(self,value):
        from .validators import validate_document
        validate_document(value)
        return value


class QuoteSerializer(DisplaySerializer):
    folio=serializers.CharField(read_only=True)
    client_name = serializers.CharField(source='client.display_name', read_only=True)
    client_rut = serializers.CharField(source='client.rut', read_only=True)
    agreement_name = serializers.CharField(source='agreement.display_name', read_only=True, allow_null=True)
    converted = serializers.BooleanField(read_only=True, default=False)
    confirmed_at = serializers.DateTimeField(read_only=True)
    benefit_snapshot = serializers.JSONField(read_only=True)
    original_amount = serializers.DecimalField(max_digits=12,decimal_places=0,read_only=True)
    lines=serializers.SerializerMethodField()
    class Meta:
        model=Quote
        fields=['id','folio','client','prescription','product_type','category','agreement','characteristics','amount','approved','notes','notes_display','created_at','updated_at','lines','client_name','client_rut','agreement_name','converted','confirmed_at','benefit_snapshot','original_amount']
        read_only_fields=['created_at','updated_at']
    def get_lines(self,obj):
        return [{'product':l.product_id,'name':label('Product', 'name', l.product_name or l.product.name),'variant':l.variant,'quantity':l.quantity,'unit_price':str(l.unit_price)} for l in obj.lines.all()]
    def validate(self,data):
        if self.instance and self.instance.confirmed_at:
            raise serializers.ValidationError('La cotización ya tiene un monto confirmado para pago. Conserva su historial.')
        if self.instance and Order.objects.filter(quote=self.instance).exists():
            raise serializers.ValidationError('La cotización ya tiene una OT; conserva su versión.')
        client=data.get('client',getattr(self.instance,'client',None))
        if client and not client.active:raise serializers.ValidationError('El cliente está inactivo.')
        p=data.get('prescription',getattr(self.instance,'prescription',None))
        if p and p.client_id!=client.pk: raise serializers.ValidationError('La receta pertenece a otro cliente.')
        if data.get('amount',getattr(self.instance,'amount',0))<0: raise serializers.ValidationError('Monto negativo.')
        if self.instance and self.instance.lines.exists() and 'amount' in data:
            expected=sum(line.quantity*line.unit_price for line in self.instance.lines.all())
            if data['amount']!=expected:raise serializers.ValidationError('El monto debe coincidir con el detalle de productos.')
        category=data.get('category',getattr(self.instance,'category',None))
        if category=='convenio' and not data.get('agreement',getattr(self.instance,'agreement',None)):
            raise serializers.ValidationError('Seleccione convenio.')
        if category=='particular': data['agreement']=None
        agreement = data.get('agreement', getattr(self.instance, 'agreement', None))
        previous = getattr(self.instance, 'agreement', None)
        if previous and hasattr(previous, 'union') and (agreement != previous or client != self.instance.client):
            raise serializers.ValidationError('La cotización conserva su titular y convenio de origen.')
        if agreement and hasattr(agreement, 'union') and not (self.instance and previous == agreement):
            from .unions import membership_for
            member = membership_for(client)
            if not member or member.union.agreement_id != agreement.pk:
                raise serializers.ValidationError('El cliente no tiene una afiliación vigente para este convenio.')
        chars=data.get('characteristics',getattr(self.instance,'characteristics',{}))
        if not isinstance(chars,dict) or len(str(chars))>4000: raise serializers.ValidationError('Características inválidas.')
        product_type=data.get('product_type',getattr(self.instance,'product_type',None))
        required=['frame','crystal','focus'] if product_type=='particular' else ['security_model','security_color','focus']
        if any(not isinstance(chars.get(k),str) or not chars[k].strip() or len(chars[k])>180 for k in required):
            raise serializers.ValidationError('Complete las características del producto: '+', '.join(required))
        return data


class OrderSerializer(serializers.ModelSerializer):
    folio=serializers.CharField(read_only=True)
    client_name=serializers.CharField(source='client.display_name',read_only=True)
    class Meta:
        model=Order
        fields=['id','folio','client','client_name','prescription','quote','product_type','characteristics','status','created_at','updated_at']
        read_only_fields=fields


class WarrantySerializer(serializers.ModelSerializer):
    folio=serializers.CharField(read_only=True)
    class Meta:
        model=Warranty
        fields=['id','folio','order','kind','reason','description','status','justification','damaged_frame_destination','created_at','updated_at']
        read_only_fields=['created_at','updated_at']
    def validate(self,data):
        status=data.get('status',getattr(self.instance,'status',None))
        if status in ('Aprobada','Rechazada') and not data.get('justification',getattr(self.instance,'justification','')).strip():
            raise serializers.ValidationError('Registre la resolución de la revisión.')
        if self.instance and 'order' in data and data['order']!=self.instance.order:
            raise serializers.ValidationError('No se puede reasignar una garantía.')
        return data


class InquirySerializer(DisplaySerializer):
    public_reference = serializers.CharField(read_only=True)
    appointment_mode_label = serializers.CharField(source='get_appointment_mode_display', read_only=True)
    rut = serializers.SerializerMethodField()

    def get_rut(self, row):
        return row.registration_rut or (row.client.rut if row.client else '')

    kind_label = serializers.CharField(source='get_kind_display', read_only=True)
    origin_label = serializers.CharField(source='get_origin_display', read_only=True)
    managed_union = serializers.BooleanField(source='agreement.has_managed_union', read_only=True, default=False)
    agreement_code = serializers.CharField(required=False, allow_blank=True, max_length=24, write_only=True)
    agreement_name = serializers.CharField(source='agreement.display_name', read_only=True, allow_null=True)
    website=serializers.CharField(required=False,allow_blank=True,write_only=True,max_length=200)
    class Meta:
        model=Inquiry
        fields=['id','token','public_reference','idempotency_key','kind','kind_label','name','phone','email','service','reason','contact_authorized','day','slot','status','created_at','source','origin','origin_label','registration_rut','rut','appointment_mode_label','client','product','prescription','agreement_code','agreement','agreement_name','managed_union','agreement_role','verification_state','verification_method','verification_note','verified_at','website']
        read_only_fields=['token','status','created_at','client','product','prescription','agreement','origin','verification_state','verification_method','verification_note','verified_at']
        extra_kwargs={'idempotency_key':{'validators':[]},'email':{'required':False,'allow_blank':True},'reason':{'trim_whitespace':True}}
    def validate(self,data):
        if data.pop('website',''): raise serializers.ValidationError('No se pudo registrar la solicitud.')
        if data['kind'] in ('compra', 'presencial'):
            raise serializers.ValidationError('Envía esta solicitud desde el módulo correspondiente.')
        if data['kind']=='agenda':
            if not data.get('day') or not data.get('slot'): raise serializers.ValidationError('Seleccione fecha y horario.')
            if data['day']<timezone.localdate(): raise serializers.ValidationError('La fecha no puede ser pasada.')
            if data['slot'].second or data['slot'].microsecond:
                raise serializers.ValidationError('Selecciona un horario disponible.')
        else: data.update(day=None,slot=None)
        if len(data['name'].strip())<3 or len(data['reason'].strip())<5:
            raise serializers.ValidationError('Complete nombre y motivo de la consulta.')
        import re
        phone=data['phone']
        if not re.fullmatch(r'\+?[0-9 ()-]{8,29}',phone) or not 8<=len(re.sub(r'\D','',phone))<=15:
            raise serializers.ValidationError('Teléfono inválido: utilice entre 8 y 15 dígitos.')
        if not data.get('contact_authorized'): raise serializers.ValidationError('Debe autorizar el contacto para gestionar esta solicitud.')
        rut=data.get('registration_rut','')
        if data['kind']=='registro' or (data['kind']=='agenda' and rut):
            try: data['registration_rut']=normalize_rut(rut)
            except ModelValidationError as exc: raise serializers.ValidationError({'registration_rut':'Ingresa un RUT válido.'}) from exc
        elif rut: raise serializers.ValidationError({'registration_rut':'El RUT solo se solicita para el registro o el agendamiento.'})
        code = data.pop("agreement_code", "").strip().lower()
        role = data.get("agreement_role", "")
        if code:
            agreement = Agreement.objects.filter(code=code).first()
            if data["kind"] != "registro" or not agreement or not agreement.code_available:
                raise serializers.ValidationError({"agreement_code": "Ingresa un código de convenio válido."})
            if role not in ("titular", "carga") or (role == "carga" and not agreement.allow_dependents):
                raise serializers.ValidationError({"agreement_role": "Selecciona una calidad permitida para el convenio."})
            data["agreement"] = agreement
        elif role:
            raise serializers.ValidationError({"agreement_code": "Ingresa el código de convenio."})
        return data


class ReceiptSerializer(serializers.ModelSerializer):
    order_folio=serializers.CharField(source='order.folio',read_only=True)
    client_name=serializers.CharField(source='order.client.display_name',read_only=True)
    class Meta:
        model=Receipt
        fields=['id','order','order_folio','client_name','method','terms','observations','sha256','created_at']


class AuditSerializer(serializers.ModelSerializer):
    class Meta:
        model=Audit
        fields=['id','actor','action','action_display','model','record_id','at']


class InventorySerializer(DisplaySerializer):
    class Meta:
        model=Inventory
        fields=['id','name','category','quantity','notes']


class AgreementSerializer(DisplaySerializer):
    managed_union = serializers.BooleanField(read_only=True, source='has_managed_union')
    code = serializers.SerializerMethodField()

    def get_code(self, agreement):
        request = self.context['request']
        if request.user.has_perm('gestion.change_agreement') and not agreement.has_managed_union:
            return agreement.code
        return None

    class Meta:
        model=Agreement
        fields = ['id', 'name', 'active', 'code', 'starts_on', 'ends_on', 'contact_name', 'contact_email', 'allow_dependents', 'available', 'managed_union', 'code_enabled', 'code_available']
        read_only_fields = ['code', 'available', 'code_enabled', 'code_available']

    def validate(self, data):
        if self.instance and self.instance.has_managed_union:
            raise serializers.ValidationError('Administra este convenio desde Gestión de sindicatos.')
        start = data.get('starts_on', getattr(self.instance, 'starts_on', None))
        end = data.get('ends_on', getattr(self.instance, 'ends_on', None))
        if start and end and end < start:
            raise serializers.ValidationError({'ends_on': 'La fecha de término debe ser posterior o igual al inicio.'})
        return data
