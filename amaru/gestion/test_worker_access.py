"""Pruebas de alta y acceso individual sin tocar datos de la óptica."""
from uuid import uuid4

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import Client as Browser, TestCase

from .models import Agreement, AgreementBenefit, AgreementRepresentative, Client, Inquiry, Inventory, Product, ProductVariant, Quote, TransferPayment, Union, UnionMembership
from .test_organization_qr import worker_payload, url
from .test_api import png
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from tempfile import TemporaryDirectory

PASSWORD = 'Cuenta-Ficticia!528'


@override_settings(ACADEMIC_CHECKOUT_WITHOUT_PRESCRIPTION=True)
class WorkerAccessTests(TestCase):
    def setUp(self):
        cache.clear()
        self.media = TemporaryDirectory()
        self.addCleanup(self.media.cleanup)
        config = override_settings(MEDIA_ROOT=self.media.name)
        config.enable()
        self.addCleanup(config.disable)
        self.admin = User.objects.create_superuser('admin-test')
        self.rep = User.objects.create_user('representante-test')
        self.agreement = Agreement.objects.create(name='Convenio de prueba', code_enabled=True)
        AgreementRepresentative.objects.create(user=self.rep, agreement=self.agreement)
        self.staff = Browser()
        self.staff.force_login(self.admin)
        self.representative = Browser()
        self.representative.force_login(self.rep)
        self.worker = Browser()
        self.data = worker_payload(self.agreement)

    def post(self, browser, route, data, expected=200):
        response = browser.post('/api/'+route, data, content_type='application/json')
        self.assertEqual(response.status_code, expected, response.content)
        return response.json()

    def register(self, method):
        data = self.data.copy()
        if method == 'qr':
            result = self.worker.post(url(self.agreement), data, content_type='application/json')
            self.assertEqual(result.status_code, 201, result.content)
        elif method == 'manual':
            self.post(self.worker, 'membership/register-worker/', dict(data, code=self.agreement.code), 201)
        else:
            browser = self.staff if method == 'staff' else self.representative
            self.post(browser, f'organization-qrs/{self.agreement.pk}/registrations/', data, 201)
        return Inquiry.objects.get(kind='registro')

    def approve(self, row):
        self.post(self.staff, f'agreement-verifications/{row.pk}/',
                  {'approved': True, 'method': 'presencial', 'identity_verified': True, 'note': 'Identidad verificada en prueba'})
        row.refresh_from_db()

    def invite(self, row, browser=None):
        return self.post(browser or self.representative, f'organization-qrs/{self.agreement.pk}/registrations/{row.pk}/invite/',
                         {'identity_verified': True})['invitation']['url'].split('token=')[1]

    def claim(self, token, expected=200):
        return self.post(self.worker, 'invitation/claim/', {'token': token, 'accepted': True, 'password': PASSWORD}, expected)

    def login(self):
        self.post(self.worker, 'login/', {'username': self.data['email'], 'password': PASSWORD})
        self.assertEqual(self.worker.get('/api/my-account/').status_code, 200)

    def purchase(self):
        product = Product.objects.create(sku='ACCESO-P01', name='Armazón de prueba', category='armazon', reference_price=10000)
        variant = ProductVariant.objects.create(product=product, sku='ACCESO-V01')
        Inventory.objects.create(variant=variant, name=product.name, category='armazon', quantity=5)
        AgreementBenefit.objects.create(agreement=self.agreement, name='Beneficio de prueba', kind='percent', value=20, active=True)
        items = [{'product': product.pk, 'variant': '', 'quantity': 1}]
        preview = self.post(self.worker, 'checkout-preview/', {'items': items})
        self.assertEqual((preview['original'], preview['discount'], preview['amount']), ('10000', '2000', '8000'))
        result = self.post(self.worker, 'checkout-payment/', {'items': items, 'mode':'compra', 'reason':'Compra de prueba',
            'contact_authorized':True, 'confirmed':True, 'expected_amount':'8000', 'idempotency_key':str(uuid4())}, 201)
        payment = result['payment']
        self.assertEqual(TransferPayment.objects.get(pk=payment['id']).quote.client.rut, '12345678-5')
        result = self.worker.post(f"/api/payments/{payment['id']}/voucher/", {'declared_amount':'8000',
            'file':SimpleUploadedFile('comprobante.png', png(), content_type='image/png')})
        self.assertEqual(result.status_code, 201, result.content)

    def test_manual_worker_access_purchase(self):
        row = self.register('manual')
        self.post(self.staff, f'organization-qrs/{self.agreement.pk}/registrations/{row.pk}/invite/', {'identity_verified': True}, 400)
        self.approve(row)
        first = self.invite(row)
        second = self.invite(row, self.staff)
        self.claim(first, 400)
        self.assertEqual(self.claim(second)['state'], 'activated')
        self.claim(second, 400)
        self.login()
        self.purchase()

    def test_qr_worker_reuses_verified_historical_ficha(self):
        row = self.register('qr')
        client = Client.objects.create(rut='12345678-5', name='Ficha anterior', email=self.data['email'], phone=self.data['phone'], category='particular')
        quote = Quote.objects.create(client=client, product_type='particular', category='particular', amount=12000)
        self.approve(row)
        self.assertEqual(row.client_id, client.pk)
        self.claim(self.invite(row))
        self.login()
        client.refresh_from_db()
        self.assertEqual(client.name, 'Ficha anterior')
        self.assertEqual(Quote.objects.get(pk=quote.pk).client_id, client.pk)
        self.assertEqual(Client.objects.count(), 1)
        self.purchase()

    def test_representative_register_and_existing_client_keeps_password(self):
        user = User.objects.create_user(self.data['email'], self.data['email'], PASSWORD)
        client = Client.objects.create(rut='12345678-5', name='Cuenta anterior', email=self.data['email'], phone=self.data['phone'], category='particular', user=user)
        row = self.register('admin')
        self.approve(row)
        self.post(self.representative, f'organization-qrs/{self.agreement.pk}/registrations/{row.pk}/invite/', {'identity_verified': True}, 400)
        self.login()
        self.assertEqual(Client.objects.get(pk=client.pk).user_id, user.pk)
        self.purchase()

    def test_other_org_and_mismatched_email_cannot_claim(self):
        row = self.register('manual')
        self.approve(row)
        other = User.objects.create_user('otro-representante')
        another = Agreement.objects.create(name='Otra organización')
        AgreementRepresentative.objects.create(user=other, agreement=another)
        b = Browser()
        b.force_login(other)
        self.post(b, f'organization-qrs/{self.agreement.pk}/registrations/{row.pk}/invite/', {'identity_verified': True}, 403)
        token = self.invite(row)
        row.client.email = 'other@example.invalid'
        row.client.save()
        self.claim(token, 400)
        self.assertIsNone(Client.objects.get(pk=row.client_id).user_id)

    def test_managed_union_qr_invitation_and_purchase(self):
        union = Union.objects.create(agreement=self.agreement, identifier='sindicato-prueba', state='active')
        row = self.register('qr')
        membership = union.memberships.get()
        result = self.post(self.representative, f'union/workers/{membership.pk}/', {'action':'reissue'})
        self.assertEqual(self.claim(result['invitation']['url'].split('token=')[1])['state'], 'review')
        self.login()
        self.post(self.staff, f'union/workers/{membership.pk}/', {'action':'review', 'note':'Identidad verificada'})
        self.purchase()

    def test_managed_legacy_ficha_needs_admin_verified_invitation(self):
        union = Union.objects.create(agreement=self.agreement, identifier='sindicato-prueba', state='active')
        client = Client.objects.create(rut='12345678-5', name='Ficha anterior', email=self.data['email'], phone=self.data['phone'], category='particular')
        payload = {key: self.data[key] for key in ('name','rut','email','phone','role')}
        self.post(self.representative, 'union/workers/', payload, 201)
        membership = union.memberships.get()
        self.post(self.representative, f'union/workers/{membership.pk}/', {'action':'reissue'}, 400)
        result = self.post(self.staff, f'union/workers/{membership.pk}/', {'action':'reissue', 'note':'Identidad y correo verificados'})
        self.claim(result['invitation']['url'].split('token=')[1])
        self.login()
        self.assertEqual(union.memberships.get().client_id, client.pk)
        self.assertEqual(Client.objects.count(), 1)
        self.purchase()

    def test_admin_registers_new_worker_and_roster_shows_access(self):
        row = self.register('staff')
        self.approve(row)
        path = f'/api/organization-qrs/{self.agreement.pk}/registrations/'
        entry = self.staff.get(path).json()['results'][0]
        self.assertEqual((entry['state'], entry['account_state']), ('aprobada', 'Pendiente de activación'))
        self.assertTrue(entry['can_invite'])
        self.claim(self.invite(row, self.staff))
        entry = self.staff.get(path).json()['results'][0]
        self.assertEqual((entry['state'], entry['account_state']), ('aprobada', 'Activa'))
        self.assertFalse(entry['can_invite'])
        self.login()
        self.purchase()

    def test_revoked_affiliation_blocks_unused_invitation(self):
        row = self.register('manual')
        self.approve(row)
        token = self.invite(row)
        self.post(self.staff, f'organization-qrs/{self.agreement.pk}/registrations/{row.pk}/',
                  {'action':'disable', 'note':'Desafiliación en prueba'})
        self.claim(token, 400)
        self.assertIsNone(Client.objects.get(pk=row.client_id).user_id)
