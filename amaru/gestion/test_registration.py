from io import StringIO
import time
from uuid import uuid4

from django.contrib.auth.models import Group, Permission, User
from django.core import signing
from django.core.cache import cache
from django.core.management import call_command
from django.test import Client as Browser, TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Agreement, Audit, Client, ClientRegistration, Inquiry, Prescription
from .recovery import CustomerRecoveryForm
from .registration import CHALLENGE_SALT, PRIVACY_VERSION, CONFLICT_MESSAGE, SUCCESS_MESSAGE


class ClientRegistrationTests(TestCase):
    password = 'Bosque-nublado_42!Arco'

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        call_command('configure_roles', verbosity=0)
        self.reviewer = User.objects.create_user('administracion', is_staff=True)
        self.reviewer.groups.add(Group.objects.get(name='Administrador'))
        self.staff = User.objects.create_user('personal', is_staff=True)
        self.staff.groups.add(Group.objects.get(name='Vendedor'))

    def challenge(self, issued=None):
        return signing.dumps({'issued': time.time()-3 if issued is None else issued}, salt=CHALLENGE_SALT)

    def signup(self, browser=None, token=None, **extra):
        data = dict(name='Cliente de Prueba', rut='12.345.678-5', email='CUENTA@example.invalid',
                    phone='+56 9 0000 0000', password=self.password, password_confirmation=self.password,
                    privacy=True, privacy_version=PRIVACY_VERSION, challenge=self.challenge())
        if token is not None:
            extra['challenge'] = token
        return (browser or self.client).post('/api/register/', data | extra, content_type='application/json')

    def sign_in(self, browser=None, **headers):
        return (browser or self.client).post('/api/login/', {
            'username': 'cuenta@example.invalid', 'password': self.password,
        }, content_type='application/json', **headers)

    def review(self, reviewer=None, **overrides):
        admin = Browser()
        admin.force_login(reviewer or self.reviewer)
        return admin.post(reverse('admin:clientregistration_verify', args=[ClientRegistration.objects.get().pk]),
                          dict(email_verified='on', identity_verified='on', note='Verificación ficticia') | overrides)

    def legacy_registration(self, *, link=False, **values):
        email = 'cuenta@example.invalid'
        user = User.objects.create_user(email, email, self.password, is_active=False)
        if link:
            Client.objects.create(rut='12345678-5', user=user, name='Cliente de Prueba', category='particular',
                                  phone='+56900000000', email=email, active=False)
        return ClientRegistration.objects.create(user=user, rut='12345678-5', email=email, name='Cliente de Prueba',
                                                 phone='+56900000000', privacy_version=PRIVACY_VERSION, **values)

    def test_new_account_and_client_are_active_without_staff_access_or_review(self):
        result = self.signup(promotions=True, is_staff=True, is_superuser=True, groups=['Administrador'])
        self.assertEqual(result.status_code, 201, result.content)
        self.assertEqual(result.json()['detail'], SUCCESS_MESSAGE)
        row = ClientRegistration.objects.select_related('user').get()
        self.assertEqual((row.rut, row.email, row.phone), ('12345678-5', 'cuenta@example.invalid', '+56900000000'))
        self.assertEqual(row.privacy_version, PRIVACY_VERSION)
        self.assertNotEqual(row.user.password, self.password)
        self.assertTrue(row.user.check_password(self.password))
        self.assertIsNone(row.approved_by)
        self.assertIsNotNone(row.approved_at)
        self.assertEqual(row.activation_method, ClientRegistration.ActivationMethod.SELF_SERVICE)
        self.assertTrue(row.user.is_active)
        self.assertFalse(row.user.is_staff or row.user.is_superuser)
        self.assertFalse(row.user.get_all_permissions())
        client = Client.objects.get(user=row.user)
        self.assertTrue(client.active)
        self.assertEqual(client.category, 'particular')
        self.assertIsNone(client.agreement_id)
        self.assertTrue(row.promotions)
        self.assertFalse(client.consents.get().authorized)
        self.assertTrue(Audit.objects.filter(record_id=row.pk, model='clientregistration', actor=row.user).exists())
        new_browser = Browser()
        self.assertEqual(self.sign_in(new_browser).status_code, 200)
        self.assertEqual(new_browser.get('/api/session/').json()['client_id'], client.pk)
        self.assertFalse(new_browser.get('/api/session/').json()['has_benefits'])
        self.assertEqual(new_browser.get('/api/payments/').status_code, 200)
        self.assertEqual(new_browser.get('/api/orders/').json()['count'], 0)
        self.assertEqual(new_browser.get('/api/clients/').status_code, 403)
        self.assertEqual(new_browser.get('/admin/').status_code, 302)
        self.assertEqual(new_browser.post('/api/logout/').status_code, 200)
        self.assertFalse(new_browser.get('/api/session/').json()['authenticated'])

    def test_modified_customer_group_cannot_grant_permissions_at_signup(self):
        group = Group.objects.get(name='Cliente')
        group.permissions.add(Permission.objects.get(content_type__app_label='gestion', codename='view_client'))
        self.assertEqual(self.signup().status_code, 201)
        self.assertFalse(ClientRegistration.objects.get().user.get_all_permissions())

    def test_invalid_data_and_weak_passwords_are_rejected_without_writes(self):
        for key, invalid, field in [
            ('rut', '12.345.678-0', 'rut'), ('email', 'correo-invalido', 'email'),
            ('phone', '+57 987654321', 'phone'), ('password_confirmation', 'distinta', 'password_confirmation'),
            ('privacy', False, 'privacy'), ('privacy_version', 'anterior', 'privacy'),
            ('name', 'Solo', 'name'),
        ]:
            with self.subTest(key=key):
                result = self.signup(**{key: invalid})
                self.assertEqual(result.status_code, 400)
                self.assertIn(field, result.json())
        result = self.signup(password='12345678', password_confirmation='12345678')
        self.assertEqual(result.status_code, 400)
        self.assertIn('password', result.json())
        self.assertFalse(ClientRegistration.objects.exists())
        self.assertEqual(User.objects.count(), 2)

    def test_field_corrections_do_not_consume_signup_quota(self):
        for _ in range(12):
            invalid = self.signup(rut='12.345.678-0')
            self.assertEqual(invalid.status_code, 400)
            self.assertEqual(invalid.json()['rut'], ['Ingresa un RUT válido.'])
        self.assertEqual(self.signup(rut='123456785').status_code, 201)
        self.assertTrue(Client.objects.get(rut='12345678-5').active)

    def test_duplicate_email_rut_and_existing_identifier_return_same_generic_message(self):
        self.assertEqual(self.signup().status_code, 201)
        User.objects.create_user('legado', email='LEGADO@example.invalid')
        User.objects.create_user('identificador@example.invalid')
        Client.objects.create(rut='11111111-1', email='ficha@example.invalid', name='Ficha previa', category='particular')
        for data in [
            {'email': 'cuenta@example.invalid', 'rut': '9.000.000-4'},
            {'email': 'otra@example.invalid', 'rut': '12345678-5'},
            {'email': 'legado@example.invalid', 'rut': '9.000.000-4'},
            {'email': 'IDENTIFICADOR@example.invalid', 'rut': '9.000.000-4'},
            {'email': 'FICHA@example.invalid', 'rut': '9.000.000-4'},
        ]:
            result = self.signup(**data)
            self.assertEqual((result.status_code, result.json()), (409, {'detail': CONFLICT_MESSAGE}))
        self.assertEqual(ClientRegistration.objects.count(), 1)
        self.assertEqual(User.objects.count(), 5)

    def test_existing_unlinked_client_is_unchanged_until_authorized_identity_check(self):
        existing = Client.objects.create(rut='12345678-5', name='Ficha histórica', phone='222222222',
                                         email='original@example.invalid', consent=False, category='particular')
        self.assertEqual(self.signup(promotions=True).status_code, 409)
        self.assertFalse(ClientRegistration.objects.exists())
        legacy = self.legacy_registration(promotions=True)
        existing.refresh_from_db()
        self.assertIsNone(existing.user_id)
        self.assertEqual(self.review(self.staff).status_code, 403)
        self.assertEqual(self.review(identity_verified='').status_code, 200)
        existing.refresh_from_db()
        self.assertIsNone(existing.user_id)
        self.assertEqual(self.review().status_code, 302)
        existing.refresh_from_db()
        self.assertEqual(existing.user, ClientRegistration.objects.get().user)
        self.assertEqual((existing.name, existing.email, existing.phone, existing.consent),
                         ('Ficha histórica', 'original@example.invalid', '222222222', False))
        legacy.refresh_from_db()
        self.assertEqual(legacy.activation_method, ClientRegistration.ActivationMethod.LEGACY_VERIFIED)
        self.assertEqual(Client.objects.count(), 1)

    def test_existing_link_cannot_be_taken_over(self):
        owner = User.objects.create_user('titular-original')
        existing = Client.objects.create(rut='12345678-5', user=owner, name='Titular ficticio',
                                         phone='222222222', category='particular')
        self.assertEqual(self.signup().status_code, 409)
        self.assertFalse(ClientRegistration.objects.exists())
        self.legacy_registration()
        response = self.review()
        self.assertContains(response, 'vínculo previo')
        existing.refresh_from_db()
        self.assertEqual(existing.user, owner)
        self.assertFalse(ClientRegistration.objects.get().user.is_active)

    def test_challenge_csrf_honeypot_and_throttle(self):
        browser = Browser(enforce_csrf_checks=True)
        setup = browser.get('/api/register/')
        self.assertEqual(setup.status_code, 200)
        self.assertEqual(setup['Cache-Control'], 'no-store')
        csrf = browser.get('/api/session/').json()['csrf']
        self.assertEqual(self.signup(browser).status_code, 403)
        payload = dict(name='Cuenta ficticia', rut='12345678-5', email='cuenta@example.invalid',
                       phone='900000000', password=self.password, password_confirmation=self.password,
                       privacy=True, privacy_version=PRIVACY_VERSION)
        for invalid in [dict(challenge='alterado'), dict(challenge=self.challenge(issued=time.time()+30)),
                        dict(challenge=self.challenge(), website='bot.invalid'), dict(challenge=['inválido'])]:
            result = browser.post('/api/register/', payload | invalid, content_type='application/json', HTTP_X_CSRFTOKEN=csrf)
            self.assertEqual(result.status_code, 400)
        for _ in range(6):
            self.assertEqual(self.signup(token='alterado').status_code, 400)
        self.assertEqual(self.signup().status_code, 429)
        self.assertFalse(ClientRegistration.objects.exists())

    def test_staff_toggle_does_not_bypass_pending_registration(self):
        self.legacy_registration(link=True)
        User.objects.filter(client_registration__isnull=False).update(is_active=True)
        self.assertEqual(self.sign_in().status_code, 400)

    def test_activated_client_account_does_not_expose_other_records(self):
        self.assertEqual(self.signup().status_code, 201)
        self.assertEqual(self.sign_in().status_code, 200)
        mine = Client.objects.get(rut='12345678-5')
        self.assertFalse(mine.consents.get().authorized)
        other = Client.objects.create(rut='11111111-1', name='Otra persona ficticia', phone='222222222', category='particular')
        recipe = Prescription.objects.create(client=other, issued_on=timezone.localdate(), file='recetas/ficticia.pdf')
        self.assertEqual(self.client.get('/api/my-prescriptions/').json(), [])
        self.assertEqual(self.client.get(f'/api/prescriptions/{recipe.pk}/file/').status_code, 403)
        agreement = Agreement.objects.create(name='Convenio ficticio')
        mine.agreement = agreement
        mine.save()
        base = dict(kind='contacto', name='Ficticio', phone='222222222')
        foreign = Inquiry.objects.create(client=other, idempotency_key=uuid4(), **base)
        anonymous = Inquiry.objects.create(client=mine, idempotency_key=uuid4(), **base)
        own = Inquiry.objects.create(client=mine, actor=mine.user, idempotency_key=uuid4(), **base)
        response = self.client.get('/api/my-account/')
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json()['agreement'])
        self.assertEqual([row['reference'] for row in response.json()['inquiries']], [str(own.token)])
        self.assertNotContains(response, str(foreign.token))
        self.assertNotContains(response, str(anonymous.token))
        Inquiry.objects.create(client=mine, agreement=agreement, agreement_role='titular',
                               verification_state='aprobada', idempotency_key=uuid4(), **base)
        self.assertEqual(self.client.get('/api/my-account/').json()['agreement'], str(agreement))

    def test_report_and_regularization_hold_an_account_edited_by_staff(self):
        legacy = self.legacy_registration(link=True)
        Audit.objects.create(actor=self.reviewer, model='user', record_id=legacy.user_id,
                             action='Actualización administrativa')
        output = StringIO()
        call_command('audit_legacy_registrations', stdout=output)
        self.assertIn('Pendientes anteriores: 1', output.getvalue())
        self.assertIn('revisión de seguridad: 1', output.getvalue())
        self.assertNotIn(legacy.email, output.getvalue())
        self.assertContains(self.review(), 'revisión de seguridad')
        legacy.refresh_from_db()
        self.assertIsNone(legacy.approved_at)
        self.assertFalse(legacy.user.is_active)

    def test_historical_account_is_reported_without_updating_it(self):
        legacy = self.legacy_registration(link=True)
        output = StringIO()
        call_command('audit_legacy_registrations', stdout=output)
        self.assertIn('Ficha particular vinculada, pendiente de verificar: 1', output.getvalue())
        legacy.refresh_from_db()
        self.assertFalse(legacy.user.is_active)
        self.assertIsNone(legacy.approved_at)
        self.assertEqual(self.review().status_code, 302)

    def test_self_service_does_not_enable_email_recovery_before_verification(self):
        self.assertEqual(self.signup().status_code, 201)
        self.assertEqual(list(CustomerRecoveryForm().get_users('cuenta@example.invalid')), [])
        admin = Browser()
        admin.force_login(self.reviewer)
        client = Client.objects.get(rut='12345678-5')
        response = admin.post(reverse('admin:gestion_client_reset', args=[client.pk]), {'verified': 'yes'})
        self.assertContains(response, 'recovery-link')

    def test_public_shells_include_official_eye_and_registration_link(self):
        for url in ('/app/registro.html', '/app/privacidad.html', '/app/'):
            self.assertContains(self.client.get(url), 'ojo-amaru-oficial.png')
        self.assertContains(self.client.get('/app/'), 'data-signup-nav')
        self.assertContains(self.client.get('/login/'), 'Regístrate aquí')
