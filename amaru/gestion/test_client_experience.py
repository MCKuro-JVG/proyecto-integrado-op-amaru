from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth.models import Group, User
from django.contrib.auth.tokens import default_token_generator
from django.core import mail
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from .models import (AccessThrottle, Agreement, AgreementRepresentative, AppointmentReservation,
                     Client, ClientRegistration, Inquiry, Inventory, Product, ProductVariant)
from .test_api import png


class ClientExperienceTests(TestCase):
    password = 'Pru3ba-óptica-segura-741'

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        call_command('configure_roles', verbosity=0)
        self.owner = User.objects.create_user('persona', 'persona@example.invalid', self.password)
        self.customer = Client.objects.create(user=self.owner, name='Persona de revisión', rut='12345678-5',
                                              email=self.owner.email, phone='+56900000000', category='particular')
        self.staff = User.objects.create_superuser('evaluador', password=self.password)
        self.agreement = Agreement.objects.create(name='Organización de prueba', allow_dependents=True)
        self.representative = User.objects.create_user('delegado', password=self.password)
        AgreementRepresentative.objects.create(user=self.representative, agreement=self.agreement)

    def send(self, route, data, method='post', **headers):
        return getattr(self.client, method)(route, data, content_type='application/json', **headers)

    def test_tres_fallos_por_cuenta_y_origen_con_expiracion_y_reinicio(self):
        path = '/api/login/'
        wrong = {'username': self.owner.username, 'password': 'incorrecta'}
        valid = dict(wrong, password=self.password)
        for expected in (400, 400, 429):
            self.assertEqual(self.send(path, wrong).status_code, expected)
        response = self.send(path, valid)
        self.assertEqual(response.status_code, 429)
        self.assertTrue(1 <= int(response.headers['Retry-After']) <= 900)
        self.assertEqual(self.send(path, valid, REMOTE_ADDR='192.0.2.77').status_code, 200)
        self.client.logout()
        AccessThrottle.objects.update(expires_at=timezone.now()-timedelta(seconds=1))
        self.assertEqual(self.send(path, wrong).status_code, 400)
        self.assertEqual(self.send(path, valid).status_code, 200)
        self.client.logout()
        for expected in (400, 400, 429):
            self.assertEqual(self.send(path, wrong).status_code, expected)

    def test_pagos_elige_navegacion_segun_permisos(self):
        self.client.force_login(self.owner)
        result = self.client.get('/api/session/').json()
        self.assertEqual(result['display_name'], self.customer.name)
        self.assertTrue(result['client_active'])
        self.assertFalse(result['staff'] or result['has_benefits'])
        self.assertContains(self.client.get('/app/pagos.html'), 'data-experience="public"')
        self.assertEqual(self.client.get('/api/payments/').json()['count'], 0)
        self.client.force_login(self.staff)
        self.assertContains(self.client.get('/app/pagos.html'), 'data-experience="staff"')

    def test_atencion_presencial_valida_afiliacion_y_persiste_modalidad(self):
        path = f'/api/clients/{self.customer.pk}/'
        self.client.force_login(self.owner)
        self.assertEqual(self.send(path+'visit/', {}).status_code, 403)
        self.client.force_login(self.staff)
        self.assertFalse(self.client.get(path+'agreement/').json()['verified'])
        self.assertEqual(self.send(path+'agreement/', {}).status_code, 400)
        particular = self.send(path+'visit/', {})
        self.assertEqual(particular.status_code, 201)
        visit = Inquiry.objects.get(kind='presencial')
        self.assertEqual((visit.client, visit.origin, visit.agreement), (self.customer, 'in_person', None))
        self.assertEqual(self.client.get('/api/inquiries/?reference='+particular.json()['public_reference']).json()['count'], 1)
        self.customer.agreement = self.agreement
        self.customer.save()
        Inquiry.objects.create(kind='registro', idempotency_key=uuid4(), client=self.customer, agreement=self.agreement,
                              name=self.customer.name, verification_state='aprobada', agreement_role='titular')
        self.assertEqual(self.send(path+'agreement/', {}).status_code, 201)
        self.assertEqual(Inquiry.objects.filter(kind='presencial', agreement=self.agreement).count(), 1)
        self.agreement.active = False
        self.agreement.save()
        self.assertEqual(self.send(path+'agreement/', {}).status_code, 400)

    def test_codigo_manual_se_valida_y_solo_muestra_estado_privado(self):
        validate = '/api/membership/validate-code/'
        self.assertEqual(self.send(validate, {'code':'inventado'}).status_code, 400)
        self.assertEqual(self.send(validate, {'code':self.agreement.code}).json()['organization'], self.agreement.name)
        self.agreement.ends_on = timezone.localdate()-timedelta(days=1)
        self.agreement.save()
        self.assertEqual(self.send(validate, {'code':self.agreement.code}).status_code, 400)
        self.agreement.ends_on = None
        self.agreement.save()
        worker = {'name':'Nombre Ficticio', 'rut':'11111111-1', 'phone':'+56912345678', 'email':'trabajador@example.invalid',
                   'code':self.agreement.code, 'privacy':True, 'privacy_version':'academica-1', 'role':'titular',
                   'idempotency_key':str(uuid4())}
        result = self.send('/api/membership/register-worker/', worker)
        self.assertEqual(result.status_code, 201, result.content)
        row = Inquiry.objects.get(token=result.json()['reference'])
        self.assertEqual((row.agreement, row.verification_state, row.origin), (self.agreement, 'pendiente', 'manual_code'))
        self.assertIsNotNone(row.privacy_accepted_at)
        status = self.send('/api/membership/status/', {'reference':row.token})
        self.assertEqual(set(status.json()), {'state', 'reviewed'})
        self.assertEqual(self.send('/api/membership/status/', {'reference':uuid4()}).status_code, 404)

    def test_representante_registra_y_desactiva_solo_en_su_organizacion(self):
        other = Agreement.objects.create(name='Otra organización de prueba')
        self.client.force_login(self.representative)
        data = {'name':'Persona registrada', 'rut':'11111111-1', 'phone':'+56900000000', 'email':'prueba@example.invalid',
                'privacy':True, 'privacy_version':'academica-1', 'role':'titular', 'idempotency_key':str(uuid4())}
        base = f'/api/organization-qrs/{self.agreement.pk}/registrations/'
        posted = self.send(base, data)
        self.assertEqual(posted.status_code, 201, posted.content)
        self.assertEqual(self.send(f'/api/organization-qrs/{other.pk}/registrations/', data).status_code, 403)
        row = Inquiry.objects.get(pk=posted.json()['id'])
        row.verification_state = 'aprobada'
        row.save()
        result = self.send(base+f'{row.pk}/', {'action':'disable','note':'La persona ya no pertenece a la institución.'})
        self.assertEqual(result.status_code, 200)
        row.refresh_from_db()
        self.assertEqual(row.verification_state, 'inactiva')

    def test_referencia_de_atencion_y_horario_conservan_reserva(self):
        day = timezone.localdate()+timedelta(days=1)
        data = {'kind':'agenda','name':'Persona de agenda','phone':'+56900000000','reason':'Revisión ficticia',
                'service':'Atención', 'contact_authorized':True, 'day':day,'slot':'10:00','idempotency_key':uuid4()}
        self.assertEqual(self.send('/api/public-attention/', dict(data, kind='registro')).status_code, 400)
        result = self.send('/api/public-attention/', data)
        self.assertEqual(result.status_code, 201, result.content)
        self.assertRegex(result.json()['public_reference'], r'^AT-\d{6,}$')
        self.client.force_login(self.staff)
        hours = {str(index): [] for index in range(7)}
        hours[str(day.weekday())] = ['12:00']
        self.assertEqual(self.send('/api/agenda/hours/', {'hours':hours}, method='patch').status_code, 200)
        self.assertEqual(AppointmentReservation.objects.count(), 1)
        slots = next(d['slots'] for d in self.client.get('/api/agenda/').json()['calendar'] if d['day']==day.isoformat())
        self.assertEqual(slots, [{'time':'10:00','status':'occupied'}, {'time':'12:00','status':'available'}])

    def test_buscar_codigo_y_foto_de_variante(self):
        with TemporaryDirectory() as folder, override_settings(MEDIA_ROOT=Path(folder)):
            product = Product.objects.create(sku='ARM-901', name='Armazón de revisión', category='armazon', material='Acetato', variants=['Perla'])
            variant = ProductVariant.objects.create(product=product, sku='ARM-901-PE', label='Perla', color='Perla', size='52 mm',
                                                    image=SimpleUploadedFile('referencia.png', png(), content_type='image/png'))
            Inventory.objects.create(name=product.name, variant=variant, quantity=3)
            self.assertEqual(self.client.get('/api/products/?q=ARM-901').json()['count'], 1)
            details = self.client.get(f'/api/products/{product.pk}/').json()
            self.assertEqual(details['material'], 'Acetato')
            self.assertEqual(details['variant_options'][0]['color'], 'Perla')
            downloaded = self.client.get(details['variant_options'][0]['image_url'])
            self.assertEqual(downloaded.status_code, 200)
            self.assertTrue(b''.join(downloaded.streaming_content))

    def reset_url(self, token):
        uid = urlsafe_base64_encode(force_bytes(self.owner.pk))
        return reverse('password_reset_confirm', args=[uid, token])

    @override_settings(AMARU_SMTP_ENABLED=True, EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
                       DEFAULT_FROM_EMAIL='optica@example.invalid')
    def test_correo_de_demostracion_y_token_de_un_solo_uso(self):
        ClientRegistration.objects.create(user=self.owner, name=self.customer.name, rut=self.customer.rut,
            email=self.owner.email, phone=self.customer.phone, privacy_version='academica-1', approved_at=timezone.now())
        for email in ('otra@example.invalid', self.owner.email):
            self.assertRedirects(self.client.post('/recuperar/', {'email':email}), '/recuperar/solicitado/')
        self.assertEqual(len(mail.outbox), 1)
        token = default_token_generator.make_token(self.owner)
        confirmed = self.client.get(self.reset_url(token))
        new_password = 'Nuev4-contrasena_Prueba!'
        self.assertRedirects(self.client.post(confirmed.url, {'new_password1':new_password, 'new_password2':new_password}),
                             '/recuperar/completado/')
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.check_password(new_password))
        self.assertContains(self.client.get(self.reset_url(token)), 'venció o ya se utilizó')
        with patch.object(default_token_generator, '_now', return_value=default_token_generator._now()-timedelta(hours=2)):
            expired = default_token_generator.make_token(self.owner)
        self.assertContains(self.client.get(self.reset_url(expired)), 'venció o ya se utilizó')

    def test_recuperacion_manual_requiere_permiso_y_evidencia(self):
        url = reverse('admin:gestion_client_reset', args=[self.customer.pk])
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(self.staff)
        self.assertNotContains(self.client.post(url, {}), 'id="recovery-link"')
        response = self.client.post(url, {'verified':'yes'})
        self.assertContains(response, 'id="recovery-link"')
        self.assertIn('no-store', response['Cache-Control'])
