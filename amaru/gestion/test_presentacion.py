"""Regresión de los textos visibles y la actualización de configuraciones locales."""
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.conf import settings
from django.contrib.auth.models import User
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from .management.commands.actualizar_textos import rules
from .models import Agreement, Audit, Order, Product, SiteConfiguration, TransferConfiguration
from .presentation import display_sku


class PresentationTests(TestCase):
    def test_public_and_staff_pages_do_not_restore_the_banner(self):
        admin = User.objects.create_superuser('admin_demo', last_name='Administración')
        pages = sorted((settings.BASE_DIR.parent / 'frontend_amaru').glob('*.html'))
        self.assertTrue(pages)
        for role in ('visitante', 'administrador'):
            if role == 'administrador':
                self.client.force_login(admin)
            for page in pages:
                with self.subTest(role=role, page=page.name):
                    html = self.client.get('/app/'+page.name)
                    self.assertEqual(html.status_code, 200)
                    self.assertNotRegex(html.content.decode(), r'(?i)\bdemo|acad[eé]mi|prototipo|datos ficticios')
        self.assertNotContains(self.client.get('/admin/'), 'admin_demo')
        self.assertContains(self.client.get('/admin/'), 'Administración')

    def test_display_codes_never_modify_skus_or_custom_text(self):
        self.assertEqual(display_sku('DEMO-PART-PAGO-01'), 'PART-PAGO-01')
        self.assertEqual(display_sku('DEMO-CLIENTE-01'), 'DEMO-CLIENTE-01')
        order = Order(characteristics={'security_model': 'DEMO Seguridad'}, notes='Prueba de lentes')
        self.assertEqual(order.characteristics_display, [('Modelo de seguridad', 'Seguridad')])
        self.assertEqual(order.characteristics['security_model'], 'DEMO Seguridad')
        self.assertEqual(order.notes_display, order.notes)
        event = Audit(action='Receta DEMO cargada')
        self.assertEqual(event.action_display, 'Referencia de receta cargada')
        self.assertEqual(event.action, 'Receta DEMO cargada')

    def run_update(self, *args):
        output = StringIO()
        call_command('actualizar_textos', *args, stdout=output)
        return output.getvalue()

    def test_warranty_migration_preserves_custom_terms(self):
        from importlib import import_module
        from django.apps import apps
        from django.db import connection

        migration = import_module('gestion.migrations.0023_textos_presentacion')
        config, _ = SiteConfiguration.objects.update_or_create(
            pk=1, defaults={'warranty_terms': migration.PREVIOUS_TERMS})
        editor = connection.schema_editor(atomic=False)
        migration.forward(apps, editor)
        config.refresh_from_db()
        self.assertEqual(config.warranty_terms, SiteConfiguration().warranty_terms)
        migration.backward(apps, editor)
        config.refresh_from_db()
        self.assertEqual(config.warranty_terms, migration.PREVIOUS_TERMS)
        custom = 'Condiciones particulares de la óptica'
        SiteConfiguration.objects.filter(pk=1).update(warranty_terms=custom)
        migration.forward(apps, editor)
        migration.backward(apps, editor)
        config.refresh_from_db()
        self.assertEqual(config.warranty_terms, custom)

    def test_update_is_scoped_reversible_and_repeatable(self):
        old = next(fields['warranty_terms'][0] for model, _, fields in rules() if model == SiteConfiguration)
        config = SiteConfiguration.objects.create(warranty_terms=old)
        bank = TransferConfiguration.objects.create(pk=1, bank='Banco autorizado', account_type='Cuenta de demostración')
        original = 'DEMO · Lentes particulares'
        item = Product.objects.create(sku='DEMO-PARTICULAR', name=original, category='armazon', description='Prueba de lentes')
        other = Product.objects.create(sku='PART-001', name=original, category='armazon')
        agreement = Agreement.objects.create(name='DEMO · Convenio de prueba')
        tokens = (agreement.code, agreement.worker_qr_token, agreement.inquiry_qr_token)
        with TemporaryDirectory() as directory:
            backup = str(Path(directory)/'textos.bak')
            self.run_update()
            item.refresh_from_db()
            self.assertEqual(item.name, original)
            self.run_update('--aplicar', backup)
            self.assertIn('detectados: 0', self.run_update('--aplicar', backup))
            for row in (bank, config, item, other, agreement):
                row.refresh_from_db()
            self.assertNotIn('DEMO', config.warranty_terms)
            self.assertEqual(bank.bank, 'Banco autorizado')
            self.assertEqual(bank.account_type, 'Cuenta no operativa')
            self.assertEqual((item.sku, item.name, item.description), ('DEMO-PARTICULAR', 'Lentes particulares', 'Prueba de lentes'))
            self.assertEqual(other.name, original)
            self.assertEqual(tokens, (agreement.code, agreement.worker_qr_token, agreement.inquiry_qr_token))
            self.run_update('--restaurar', backup)
            for row in (bank, config, item, agreement):
                row.refresh_from_db()
            self.assertEqual(config.warranty_terms, old)
            self.assertEqual(bank.account_type, 'Cuenta de demostración')
            self.assertEqual(item.name, original)
            self.assertEqual(agreement.name, 'DEMO · Convenio de prueba')

    def test_rollback_respects_subsequent_edits(self):
        agreement = Agreement.objects.create(name='DEMO · Convenio de prueba')
        with TemporaryDirectory() as directory:
            backup = str(Path(directory)/'textos.bak')
            self.run_update('--aplicar', backup)
            Agreement.objects.filter(pk=agreement.pk).update(name='Nombre corregido en la óptica')
            with self.assertRaises(CommandError):
                self.run_update('--restaurar', backup)
            agreement.refresh_from_db()
            self.assertEqual(agreement.name, 'Nombre corregido en la óptica')

    def test_reference_copy_depends_on_owner_and_unchanged_original(self):
        from hashlib import sha256
        from io import BytesIO
        from unittest.mock import Mock, patch
        from django.test import RequestFactory
        from .initial_documents import reference_response, reference_png

        original = b'archivo original de la carga inicial'
        recipe = Mock()
        recipe.file.name = 'recetas/1/archivo.png'
        recipe.file.storage.open.side_effect = lambda *args: BytesIO(original)
        recipe.client.user.username = 'cliente_demo'
        request = RequestFactory().get('/', {'presentacion': '1'})
        with patch('gestion.initial_documents.RECIPE', sha256(original).hexdigest()):
            self.assertIsNone(reference_response(RequestFactory().get('/'), recipe, 'receta'))
            copy = reference_response(request, recipe, 'receta')
            self.assertEqual(b''.join(copy.streaming_content), reference_png('receta'))
            self.assertIn('no-store', copy['Cache-Control'])
            recipe.client.user.username = 'otra_persona'
            self.assertIsNone(reference_response(request, recipe, 'receta'))
            recipe.client.user.username = 'cliente_demo'
            recipe.file.storage.open.side_effect = lambda *args: BytesIO(b'archivo distinto')
            self.assertIsNone(reference_response(request, recipe, 'receta'))

    def test_admin_displays_the_record_without_rewriting_the_audit_log(self):
        admin = User.objects.create_superuser('admin_demo', first_name='Administrador')
        event = Audit.objects.create(actor=admin, model='Prescription', record_id=7, action='Receta DEMO cargada')
        self.client.force_login(admin)
        page = self.client.get(f'/admin/gestion/audit/{event.pk}/change/')
        self.assertContains(page, 'Referencia de receta cargada')
        self.assertNotContains(page, 'Receta DEMO cargada')
        event.refresh_from_db()
        self.assertEqual(event.action, 'Receta DEMO cargada')

    def test_legacy_staff_and_representative_headers_without_data_update(self):
        from .models import AgreementRepresentative

        admin = User.objects.create_superuser('admin_demo', first_name='DEMO', last_name='Administrador')
        self.client.force_login(admin)
        self.assertEqual(self.client.get('/api/session/').json()['display_name'], 'Administrador')
        for url in ('/admin/', '/admin/auth/user/'):
            page = self.client.get(url)
            self.assertContains(page, 'Administrador')
            self.assertNotContains(page, 'DEMO Administrador')

        user = User.objects.create_user('representante_demo')
        agreement = Agreement.objects.create(name='DEMO · Convenio de prueba')
        AgreementRepresentative.objects.create(agreement=agreement, user=user)
        self.client.force_login(user)
        payload = self.client.get('/api/session/').json()
        expected = 'Convenio de atención óptica'
        self.assertEqual(payload['username'], 'representante_demo')
        self.assertEqual(payload['display_name'], 'Representante')
        self.assertEqual(payload['organization_name'], expected)
        self.assertEqual(self.client.get('/api/membership/queue/').json()['organization'], expected)
        result = self.client.post('/api/membership/validate-code/', {'code': agreement.code})
        self.assertEqual(result.json()['organization'], expected)
        qr = self.client.get(f'/api/organization-qrs/{agreement.pk}/').json()
        self.assertEqual(qr['name'], expected)
        self.assertIn(str(agreement.worker_qr_token), qr['codes'][0]['image_url'])
        self.assertIn(str(agreement.inquiry_qr_token), qr['codes'][1]['image_url'])
        agreement.refresh_from_db()
        self.assertEqual(agreement.name, 'DEMO · Convenio de prueba')

    def test_catalog_preserves_old_values_on_unrelated_changes(self):
        from .serializers import ProductSerializer

        old = 'DEMO · Lentes particulares Niebla'
        description = 'Producto ficticio para demostración académica. Sin venta comercial.'
        product = Product.objects.create(sku='DEMO-PART-PAGO', name=old, category='armazon', description=description)
        row = ProductSerializer(product).data
        self.assertEqual(row['name'], 'Lentes particulares Niebla')
        self.assertNotIn('académica', row['description'])
        self.assertEqual(row['display_sku'], 'PART-PAGO')
        patch = ProductSerializer(product, data={'name': row['name'], 'description': row['description'],
                                                  'material': 'Acetato'}, partial=True)
        patch.is_valid(raise_exception=True)
        patch.save()
        product.refresh_from_db()
        self.assertEqual((product.name, product.description, product.material), (old, description, 'Acetato'))

    def test_custom_names_and_terms_stay_visible(self):
        from .presentation import account_label
        user = User(username='representante_demo', first_name='Ana', last_name='Demóstenes')
        self.assertEqual(account_label(user), 'Ana Demóstenes')
        self.assertEqual(Agreement(name='Instituto INACAP').display_name, 'Instituto INACAP')
        self.assertEqual(Agreement(name='Demo SpA').display_name, 'Demo SpA')
        text = 'Prueba de lentes en la óptica.'
        self.assertEqual(SiteConfiguration(warranty_terms=text).display_terms, text)

    def test_admin_form_preserves_initial_bank_fields_when_editing_reservation(self):
        from django.forms import modelform_factory
        from .forms import DisplayForm

        bank = TransferConfiguration.objects.create(pk=1, bank='Banco ficticio · SIN OPERACIÓN')
        form = modelform_factory(TransferConfiguration, form=DisplayForm, fields=('bank', 'reserve_hours'))
        self.assertEqual(form(instance=bank).initial['bank'], 'Banco no habilitado')
        bound = form({'bank': 'Banco no habilitado', 'reserve_hours': 12}, instance=bank)
        self.assertTrue(bound.is_valid(), bound.errors)
        bound.save()
        bank.refresh_from_db()
        self.assertEqual((bank.bank, bank.reserve_hours), ('Banco ficticio · SIN OPERACIÓN', 12))

    def test_old_organization_labels_do_not_change_identifiers_or_signatures(self):
        from .models import Union, UnionMembership
        from .unions import summary, worker_summary
        from .presentation import account_label

        agreement = Agreement.objects.create(name='DEMO - Sindicato prueba Norte', contact_name='Representante Ficticio QR')
        union = Union.objects.create(agreement=agreement, identifier='demo-norte')
        data = summary(union)
        self.assertEqual(data['display_identifier'], f'Sindicato N.º {union.pk}')
        self.assertEqual(data['name'], 'Sindicato Norte')
        self.assertEqual(data['contact_name'], 'Representante QR')
        self.assertEqual(data['identifier'], 'demo-norte')
        record = worker_summary(UnionMembership(union=union, name='Trabajador Ficticio'))
        self.assertEqual(record['name'], 'Trabajador Ficticio')
        self.assertEqual(record['display_name'], 'Trabajador')
        self.assertEqual(agreement.name, 'DEMO - Sindicato prueba Norte')
        self.assertEqual(Agreement(name='DEMO · Sindicato Sierra Alta').display_name, 'Sindicato Sierra Alta')
        self.assertEqual(Agreement(name='Convenio ficticio de Calama').display_name, 'Convenio de Calama')
        self.assertEqual(Agreement(name='Centro convenio ficticio Norte').display_name, 'Centro convenio Norte')
        self.assertEqual(Agreement(name='Sindicato Ficticio Sierra Alta').display_name, 'Sindicato Sierra Alta')
        self.assertEqual(Union(identifier='mineros-sur').display_identifier, 'mineros-sur')
        staff = User(username='auxiliar_demo', first_name='DEMO Personal de atención')
        self.assertEqual(account_label(staff), 'Personal')
        self.assertEqual(staff.get_username(), 'auxiliar_demo')

    def test_imported_names_in_forms_and_history_preserve_originals(self):
        from .initial_rules import label
        from .models import Client, Inventory
        from .serializers import InventorySerializer

        client = Client(name='Trabajador ficticio Norte')
        self.assertEqual(client.display_name, 'Trabajador Norte')
        self.assertEqual(label('UnionMembership', 'name', 'DEMO · Trabajador QR'), 'Trabajador QR')
        for model in ('Inventory', 'Product'):
            self.assertEqual(label(model, 'name', 'Lentes ficticios de seguridad'), 'Lentes de seguridad')
        item = Inventory.objects.create(name='Armazón ficticio Azul', category='armazon')
        change = InventorySerializer(item, data={'name': 'Armazón Azul', 'notes': 'Stock inicial'}, partial=True)
        change.is_valid(raise_exception=True)
        change.save()
        item.refresh_from_db()
        self.assertEqual((item.display_name, item.name, item.notes),
                         ('Armazón Azul', 'Armazón ficticio Azul', 'Stock inicial'))
        self.assertEqual(label('Inquiry', 'reason', 'Prueba de lentes'), 'Prueba de lentes')
        self.assertEqual(label('Inquiry', 'service', 'Prueba académica'), 'Consulta de atención')
        self.assertEqual(label('PaymentReview', 'observations', 'Revisión ficticia preparada para demostración académica.'),
                         'Revisión registrada sin movimiento de fondos.')
        self.assertEqual(label('StockMovement', 'reason', 'Ingreso ficticio de prueba'), 'Ingreso de referencia')
        notes = 'Solicitud de catálogo #8. Pago por carrito académico aprobado por el propio cliente.'
        self.assertEqual(label('Quote', 'notes', notes), notes.replace(' académico', ''))

    def test_history_keeps_the_saved_action_and_distinguishes_reference_entries(self):
        from .serializers import AuditSerializer
        from .initial_rules import label

        prefix = 'Sindicato activado tras revisión · '
        for action in (prefix + 'Prueba ficticia local de registro en línea',
                       prefix + 'Revision ficticia de registro',
                       'Carga de imagen ficticia de prueba de catálogo'):
            event = Audit.objects.create(model='union', record_id=1, action=action)
            data = AuditSerializer(event).data
            self.assertIn('referencia', data['action_display'])
            self.assertNotRegex(data['action_display'], r'(?i)ficticia|de prueba')
            self.assertEqual(data['action'], action)
            event.refresh_from_db()
            self.assertEqual(event.action, action)
        self.assertEqual(label('Union', 'review_note', 'Revision ficticia de registro'),
                         'Revisión de referencia de registro')
        custom = prefix + 'Prueba de lentes de seguridad'
        self.assertEqual(Audit(action=custom).action_display, custom)
