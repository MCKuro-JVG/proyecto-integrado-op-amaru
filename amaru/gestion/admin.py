from django import forms
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import path, reverse
from django.utils.html import format_html
from django.contrib.auth.models import User,Group
from django.contrib.auth.admin import UserAdmin,GroupAdmin
from .models import *
from .forms import DisplayForm
from .initial_rules import field_label, label
from .services import audit,record_consent
from .presentation import account_label, display_benefit, display_payment_details


def account_link(user):
    if not user:
        return None
    label = account_label(user)
    return format_html('<a href="{}">{} · #{}</a>', reverse('admin:auth_user_change', args=[user.pk]), label, user.pk)


admin.site.site_header='Administración de Ópticas Amaru'
admin.site.site_title='Ópticas Amaru'
admin.site.index_title='Gestión del sistema'
admin.site.site_url = '/app/dashboard.html'
class LoggedAdmin(admin.ModelAdmin):
    form = DisplayForm

    def save_model(self,request,obj,form,change):
        super().save_model(request,obj,form,change);audit(request.user,'Actualización administrativa' if change else 'Registro administrativo',obj)
    def delete_model(self,request,obj):
        audit(request.user,'Eliminación administrativa',obj);super().delete_model(request,obj)
    def delete_queryset(self,request,queryset):
        for obj in queryset:audit(request.user,'Eliminación administrativa',obj)
        super().delete_queryset(request,queryset)
class ClientAdmin(LoggedAdmin):
    list_display=['rut','client_label','category','consent','consent_at']

    @admin.display(description='Nombre', ordering='name')
    def client_label(self, obj):
        return obj.display_name

    search_fields=['rut','name','email']
    list_filter=['active','category','agreement']
    exclude = ('user',)
    readonly_fields = ('cuenta',)

    @admin.display(description='Cuenta de usuario')
    def cuenta(self, obj):
        return account_link(obj.user)

    change_form_template = 'admin/gestion/client/change_form.html'

    def get_urls(self):
        from .recovery import prepare_customer_reset
        return [path('<int:pk>/restablecer/', self.admin_site.admin_view(prepare_customer_reset),
                     name='gestion_client_reset')] + super().get_urls()

    def save_model(self,request,obj,form,change):
        super().save_model(request,obj,form,change);record_consent(obj,request.user)
class AuditAdmin(admin.ModelAdmin):
    list_display=['at','responsable','accion','model','record_id']
    list_select_related = ('actor',)
    fields = ('at', 'responsable', 'accion', 'model', 'record_id')
    readonly_fields = fields

    @admin.display(description='Responsable', ordering='actor')
    def responsable(self, obj):
        return obj.actor_display

    @admin.display(description='Acción', ordering='action')
    def accion(self, obj):
        return obj.action_display

    search_fields=['action','model','record_id','actor__username']
    list_filter=['model','at']
    def has_add_permission(self,request):return False
    def has_change_permission(self,request,obj=None):return False
    def has_delete_permission(self,request,obj=None):return False
class ReadOnlyAdmin(admin.ModelAdmin):
    # Las fichas de consulta comparten las etiquetas con el panel del personal.
    # Los datos registrados y los campos editables conservan sus valores originales.
    def get_fields(self, request, obj=None):
        fields = super().get_fields(request, obj)
        labels = {'actor': 'responsable', 'submitted_by': 'enviado_por', 'confirmed_by': 'confirmado_por'}
        if issubclass(self.model, ProductBase):
            labels.update(notes='observaciones', characteristics='caracteristicas')
        labels.update({
            Inquiry: {'name': 'nombre', 'email': 'correo', 'reason': 'motivo_consulta', 'service': 'servicio'},
            Inventory: {'name': 'nombre', 'location': 'ubicacion'},
            Quote: {'benefit_snapshot': 'beneficio'},
            QuoteLine: {'product_name': 'producto'},
            PurchaseLine: {'product_name': 'producto'},
            ClientRegistration: {'name': 'nombre'},
            TransferPayment: {'bank_snapshot': 'transferencia'},
            PaymentReview: {'observations': 'revision'},
            ProductVariant: {'sku': 'codigo'},
            StockMovement: {'reason': 'motivo'},
        }.get(self.model, {}))
        return [labels.get(field, field) for field in fields]

    @admin.display(description='Nombre', ordering='name')
    def nombre(self, obj):
        return field_label(obj, 'name', obj.name)

    @admin.display(description='Correo electrónico')
    def correo(self, obj):
        return field_label(obj, 'email', obj.email)

    @admin.display(description='Motivo')
    def motivo_consulta(self, obj):
        return field_label(obj, 'reason', obj.reason)

    @admin.display(description='Servicio')
    def servicio(self, obj):
        return field_label(obj, 'service', obj.service)

    @admin.display(description='Ubicación')
    def ubicacion(self, obj):
        return field_label(obj, 'location', obj.location)

    @admin.display(description='Usuario responsable')
    def responsable(self, obj):
        return account_link(obj.actor)

    @admin.display(description='Enviado por')
    def enviado_por(self, obj):
        return account_link(obj.submitted_by)

    @admin.display(description='Confirmado por')
    def confirmado_por(self, obj):
        return account_link(obj.confirmed_by)

    @admin.display(description='Observaciones')
    def observaciones(self, obj):
        return obj.notes_display

    @admin.display(description='Características')
    def caracteristicas(self, obj):
        return '\n'.join(f'{k} · {v}' for k, v in obj.characteristics_display)

    @admin.display(description='Beneficio aplicado')
    def beneficio(self, obj):
        return display_benefit(obj.benefit_snapshot)

    @admin.display(description='Nombre del producto')
    def producto(self, obj):
        return label('Product', 'name', obj.product_name)

    @admin.display(description='Datos de transferencia registrados')
    def transferencia(self, obj):
        return display_payment_details(obj.bank_snapshot)

    @admin.display(description='Observaciones')
    def revision(self, obj):
        return field_label(obj, 'observations', obj.observations)

    @admin.display(description='SKU')
    def codigo(self, obj):
        return obj.display_sku

    @admin.display(description='Motivo')
    def motivo(self, obj):
        return field_label(obj, 'reason', obj.reason)

    def has_add_permission(self,request):return False
    def has_change_permission(self,request,obj=None):return False
    def has_delete_permission(self,request,obj=None):return False
class PendingAccountFilter(admin.SimpleListFilter):
    title = 'activación de cliente'
    parameter_name = 'activacion'

    def lookups(self, request, model_admin):
        return [('pendiente', 'Pendiente de regularización'), ('activa', 'Activada')]

    def queryset(self, request, queryset):
        if self.value() in ('pendiente', 'activa'):
            return queryset.filter(client_registration__isnull=False,
                                   client_registration__approved_at__isnull=self.value() == 'pendiente')
        return queryset


def permission_label(permission):
    action, _, model = permission.codename.partition('_')
    verbs = {'add': 'Añadir', 'change': 'Modificar', 'delete': 'Eliminar', 'view': 'Ver'}
    if action in verbs and model == permission.content_type.model:
        return f'{verbs[action]} {permission.content_type.name}'
    return permission.name


class LoggedUserAdmin(UserAdmin, LoggedAdmin):
    list_display = ('account', 'contact_email', 'is_staff', 'is_active')

    @admin.display(description='Usuario', ordering='username')
    def account(self, obj):
        return f'{account_label(obj)} · #{obj.pk}'

    @admin.display(description='Correo electrónico', ordering='email')
    def contact_email(self, obj):
        if obj.email in (obj.username+'@demo.example', obj.username+'@example.invalid'):
            return None
        return obj.email

    search_fields = ('username', 'first_name', 'last_name', 'email', 'client__rut', 'client__name')
    list_filter = ('is_active', 'is_staff', 'groups', PendingAccountFilter)

    def get_fieldsets(self, request, obj=None):
        if not request.user.is_superuser:
            return [('Datos de la cuenta', {'fields': ('username', 'first_name', 'last_name', 'email', 'is_active', 'is_staff', 'groups')})]
        return super().get_fieldsets(request, obj)

    def get_readonly_fields(self, request, obj=None):
        if not request.user.is_superuser:
            return ('username', 'email', 'is_active', 'is_staff', 'groups')
        if obj and ClientRegistration.objects.filter(user=obj, approved_at__isnull=True).exists():
            return ('is_active',)
        return ()

    def has_add_permission(self, request):
        return request.user.is_superuser and super().has_add_permission(request)

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser and super().has_delete_permission(request, obj)

    def has_change_permission(self, request, obj=None):
        if obj and (obj.is_staff or obj.is_superuser) and not request.user.is_superuser:
            return False
        return super().has_change_permission(request, obj)

    def user_change_password(self, request, id, form_url=''):
        if not request.user.is_superuser:
            raise PermissionDenied
        return super().user_change_password(request, id, form_url)

    def formfield_for_manytomany(self, db_field, request, **kwargs):
        field = super().formfield_for_manytomany(db_field, request, **kwargs)
        if db_field.name == 'user_permissions' and field:
            field.label_from_instance = permission_label
        return field


class LoggedGroupAdmin(GroupAdmin, LoggedAdmin):
    def has_add_permission(self, request):
        return request.user.is_superuser and super().has_add_permission(request)

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser and super().has_delete_permission(request, obj)

    def formfield_for_manytomany(self, db_field, request, **kwargs):
        field = super().formfield_for_manytomany(db_field, request, **kwargs)
        if db_field.name == 'permissions' and field:
            field.label_from_instance = permission_label
        return field
admin.site.unregister(User);admin.site.register(User,LoggedUserAdmin)
admin.site.unregister(Group);admin.site.register(Group,LoggedGroupAdmin)
admin.site.register(Client,ClientAdmin)
admin.site.register(Inventory,ReadOnlyAdmin)
@admin.register(SiteConfiguration)
class SiteConfigurationAdmin(LoggedAdmin):
    # Los cambios de agenda usan su API para competir de forma segura con las reservas.
    readonly_fields = ('agenda_hours', 'agenda_capacity')
for m in [Brand,ProductModel,StockCategory,Supplier,AgreementBenefit,TransferConfiguration]:
    admin.site.register(m,LoggedAdmin)
for m in [ProductVariant,StockMovement,StockReservation,TransferPayment,PaymentVoucher,PaymentReview]:
    admin.site.register(m,ReadOnlyAdmin)


@admin.register(Agreement)
class AgreementAdmin(LoggedAdmin):
    def has_change_permission(self, request, obj=None):
        return (not obj or not obj.has_managed_union) and super().has_change_permission(request, obj)

for m in [Prescription,Request,Quote,Order,Warranty,Receipt,Consent]:admin.site.register(m,ReadOnlyAdmin)
admin.site.register(Audit,AuditAdmin)
@admin.register(Product)
class ProductAdmin(LoggedAdmin):
    exclude = ('direct_checkout',)

@admin.register(Inquiry)
class InquiryAdmin(ReadOnlyAdmin):
    list_display = ('public_reference', 'nombre', 'kind', 'day', 'slot', 'status')
    list_filter = ('kind', 'status', 'day')
    search_fields = ('name', 'registration_rut', 'client__rut', 'phone')
    list_select_related = ('client',)


for m in [QuoteLine, AppointmentReservation, DeliveryAttempt]:
    admin.site.register(m, ReadOnlyAdmin)


class RepresentativeForm(forms.ModelForm):
    class Meta:
        model = AgreementRepresentative
        fields = '__all__'

    def clean_user(self):
        user = self.cleaned_data['user']
        if user.is_staff or user.is_superuser or user.get_all_permissions():
            raise forms.ValidationError('Usa una cuenta dedicada sin permisos de personal ni administración.')
        return user


class AgreementRepresentativeAdmin(LoggedAdmin):
    form = RepresentativeForm
    list_display = ['representative', 'agreement', 'active']
    list_select_related = ('user', 'agreement')

    @admin.display(description='Representante', ordering='user__username')
    def representative(self, obj):
        return f'{account_label(obj.user)} · #{obj.user_id}'

    autocomplete_fields = ['user']


admin.site.register(AgreementRepresentative, AgreementRepresentativeAdmin)
admin.site.register(PurchaseLine, ReadOnlyAdmin)


@admin.register(Union, UnionDocument, UnionMembership, AccessInvitation, PickupCode)
class UnionEvidenceAdmin(ReadOnlyAdmin):
    def get_readonly_fields(self, request, obj=None):
        fields = [f.name for f in self.model._meta.fields if f.name not in ('file', 'digest', 'nonce', 'token', 'token_hash')]
        labels = {Union: {'identifier': 'identificador', 'institutional_details': 'datos', 'review_note': 'nota_revision'},
                  UnionMembership: {'name': 'nombre'}}.get(self.model, {})
        return [labels.get(key, key) for key in fields]

    @admin.display(description='Identificador')
    def identificador(self, obj):
        return obj.display_identifier

    @admin.display(description='Nota de revisión')
    def nota_revision(self, obj):
        return field_label(obj, 'review_note', obj.review_note)

    @admin.display(description='Datos institucionales')
    def datos(self, obj):
        return field_label(obj, 'institutional_details', obj.institutional_details)

    def get_fields(self, request, obj=None):
        return self.get_readonly_fields(request, obj)



class VerifyClientRegistrationForm(forms.Form):
    email_verified = forms.BooleanField(label='Comprobé que la persona controla el correo registrado')
    identity_verified = forms.BooleanField(label='Verifiqué su identidad y su RUT')
    note = forms.CharField(label='Referencia interna de la verificación', min_length=5, max_length=240)


@admin.register(ClientRegistration)
class ClientRegistrationAdmin(ReadOnlyAdmin):
    list_display = ['id', 'nombre', 'created_at', 'approved_at', 'activation_method', 'review_link']
    list_filter = ['approved_at', 'activation_method']
    search_fields = ['name', 'rut', 'email']
    readonly_fields = [field.name for field in ClientRegistration._meta.fields]

    @admin.display(description='Revisión')
    def review_link(self, obj):
        if obj.approved_at:
            return 'Activada'
        return format_html('<a href="{}">Revisar cuenta anterior</a>',
                           reverse('admin:clientregistration_verify', args=[obj.pk]))

    def get_list_display(self, request):
        from .registration import REVIEW_PERMISSION
        return self.list_display if request.user.has_perm(REVIEW_PERMISSION) else self.list_display[:-1]

    def get_urls(self):
        return [path('<int:pk>/verificar/', self.admin_site.admin_view(self.verify),
                     name='clientregistration_verify')] + super().get_urls()

    def verify(self, request, pk):
        from .registration import REVIEW_PERMISSION, approve_registration

        if not request.user.has_perm(REVIEW_PERMISSION):
            raise PermissionDenied
        registration = get_object_or_404(ClientRegistration, pk=pk)
        if registration.approved_at:
            return redirect('admin:gestion_clientregistration_change', registration.pk)
        form = VerifyClientRegistrationForm(request.POST if request.method == 'POST' else None)
        if request.method == 'POST' and form.is_valid():
            try:
                approve_registration(pk, request.user, **form.cleaned_data)
            except ValidationError as exc:
                form.add_error(None, exc)
            else:
                self.message_user(request, 'Cuenta de cliente activada.', messages.SUCCESS)
                return redirect('admin:gestion_clientregistration_changelist')
        return render(request, 'admin/gestion/clientregistration/verify.html', {
            **self.admin_site.each_context(request), 'title': 'Regularizar cuenta anterior',
            'registration': registration, 'client': Client.objects.filter(rut=registration.rut).first(),
            'form': form,
        })
