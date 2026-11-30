from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
from django.test import Client, TestCase
from django.utils import timezone

from .models import SiteConfiguration


class SessionContextTests(TestCase):
    browser = {'HTTP_SEC_FETCH_SITE': 'same-origin', 'HTTP_SEC_FETCH_MODE': 'cors'}
    header = 'HTTP_X_AMARU_SESSION'

    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.first = users.create_superuser('administrador-prueba')
        cls.second = users.create_superuser('segundo-administrador')
        cls.customer = users.create_user('cliente-prueba')

    def setUp(self):
        self.browser_client = Client(enforce_csrf_checks=True, **self.browser)

    def identity(self, user):
        self.browser_client.force_login(user)
        return self.browser_client.get('/api/session/').json()

    def test_previous_tab_cannot_read_or_write_under_another_privileged_user(self):
        original = self.identity(self.first)
        current = self.identity(self.second)
        request = {self.header: original['context'], 'HTTP_X_CSRFTOKEN': current['csrf']}
        reads = self.browser_client.get('/api/staff-summary/', **request)
        self.assertEqual(reads.status_code, 409)
        self.assertEqual(reads.json()['code'], 'session_changed')
        self.assertEqual(self.browser_client.get('/admin/autocomplete/', **request).status_code, 409)
        terms = list(SiteConfiguration.objects.values_list('warranty_terms', flat=True))
        patch = self.browser_client.patch('/api/configuration/', {'warranty_terms': 'Edición académica'},
                                          content_type='application/json', **request)
        self.assertEqual(patch.status_code, 409)
        self.assertEqual(list(SiteConfiguration.objects.values_list('warranty_terms', flat=True)), terms)
        self.assertNotIn(settings.SESSION_COOKIE_NAME, patch.cookies)
        self.assertEqual(self.browser_client.get('/api/session/').json()['username'], self.second.username)
        request[self.header] = current['context']
        self.assertEqual(self.browser_client.patch('/api/configuration/', {'warranty_terms': 'Edición académica'},
                                                  content_type='application/json', **request).status_code, 200)

    def test_browser_requires_context_and_keeps_csrf_and_permissions(self):
        current = self.identity(self.customer)
        self.assertEqual(self.browser_client.get('/api/staff-summary/').status_code, 409)
        self.assertEqual(self.browser_client.get('/api/clients/', **{self.header: current['context']}).status_code, 403)
        self.assertEqual(self.browser_client.post('/api/logout/', **{self.header: current['context']}).status_code, 403)
        self.assertEqual(self.browser_client.get('/archivos/receta/1/', {'amaru_context': 'public'}).status_code, 409)
        self.assertEqual(self.browser_client.get('/api/organization-qrs/1/worker/image/',
                                                {'amaru_context': 'public'}).status_code, 409)

    def test_logout_from_stale_admin_form_cannot_sign_out_the_current_account(self):
        original = self.identity(self.first)
        current = self.identity(self.second)
        response = self.browser_client.post('/admin/logout/', {'amaru_context': original['context'],
                                                               'csrfmiddlewaretoken': current['csrf']})
        self.assertContains(response, 'La sesión cambió', status_code=409)
        self.assertTrue(self.browser_client.get('/api/session/').json()['authenticated'])
        response = self.browser_client.post('/admin/logout/', {'amaru_context': current['context'],
                                                               'csrfmiddlewaretoken': current['csrf']})
        self.assertEqual(response.status_code, 302)
        self.assertFalse(self.browser_client.get('/api/session/').json()['authenticated'])
        self.assertEqual(self.browser_client.get('/api/session-context/', **{self.header: current['context']}).status_code, 409)

    def test_probe_does_not_renew_and_expired_session_blocks_old_tab(self):
        current = self.identity(self.first)
        session = Session.objects.get(session_key=self.browser_client.session.session_key)
        session.expire_date = timezone.now() + timedelta(seconds=35)
        session.save(update_fields=['expire_date'])
        request = {self.header: current['context']}
        response = self.browser_client.get('/api/session-context/', **request)
        self.assertEqual(response.status_code, 204)
        self.assertNotIn(settings.SESSION_COOKIE_NAME, response.cookies)
        self.assertEqual(Session.objects.get(pk=session.pk).expire_date, session.expire_date)
        session.expire_date = timezone.now() - timedelta(seconds=1)
        session.save(update_fields=['expire_date'])
        self.assertEqual(self.browser_client.get('/api/session-context/', **request).status_code, 409)
        self.assertEqual(self.browser_client.post('/api/logout/', **request).status_code, 409)

    def test_page_and_identity_bind_to_the_same_session(self):
        current = self.identity(self.first)
        response = self.browser_client.get('/app/pagos.html')
        self.assertContains(response, f'<meta name="amaru-session-context" content="{current["context"]}">')
        self.assertIn('no-store', response.headers['Cache-Control'])
        self.assertEqual(current['role_label'], 'Administrador')
        cookie = self.browser_client.cookies[settings.SESSION_COOKIE_NAME].value
        self.assertNotIn(cookie, response.content.decode())
        self.assertNotEqual(cookie, current['context'])
