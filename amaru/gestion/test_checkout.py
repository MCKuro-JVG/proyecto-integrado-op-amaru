"""Checkout desde el carrito: importes del servidor, privacidad e idempotencia."""
from uuid import uuid4
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client as HttpClient, TestCase, override_settings
from django.utils import timezone
from .models import (Agreement, Inquiry, Inventory, Order, PaymentVoucher, Prescription, Product,
                     ProductVariant, Quote, StockReservation, TransferPayment, Union, UnionMembership)
from . import test_commercial
from .test_api import png


@override_settings(ACADEMIC_CHECKOUT_WITHOUT_PRESCRIPTION=False)
class CartCheckoutTests(TestCase):
    setUp = test_commercial.CommercialTests.setUp
    post = test_commercial.CommercialTests.post
    upload = test_commercial.CommercialTests.upload
    review = test_commercial.CommercialTests.review
    approve_benefits = test_commercial.CommercialTests.approve_benefits

    def payload(self, **changes):
        return {'items': [{'product': self.product.pk, 'variant': '', 'quantity': 2}],
            'mode': 'compra', 'reason': 'Compra ficticia desde carrito', 'contact_authorized': True,
            'confirmed': True, 'expected_amount': '20000', 'idempotency_key': str(uuid4()), **changes}

    def checkout(self, data=None, user=None):
        return self.post('checkout-payment/', data or self.payload(), user or self.owner)

    def test_priced_cart_creates_one_payment_quote_and_reservation_on_retry(self):
        self.assertFalse(self.product.direct_checkout)
        data = self.payload()
        first = self.checkout(data)
        self.assertEqual(first.status_code, 201, first.content)
        payment = first.json()['payment']
        second = self.checkout(data)
        self.assertEqual(second.status_code, 200, second.content)
        self.assertEqual(second.json()['payment']['id'], payment['id'])
        self.assertEqual(TransferPayment.objects.count(), 1)
        self.assertEqual(Inquiry.objects.filter(kind='compra').count(), 1)
        self.assertEqual(Quote.objects.count(), 2)  # Incluye la cotización previa conservada.
        self.assertEqual(StockReservation.objects.get().quantity, 2)
        self.assertFalse(Order.objects.exists())
        self.item.refresh_from_db()
        self.assertEqual(self.item.quantity, 5)
        self.assertEqual(payment['state'], 'pending')
        self.assertEqual(payment['bank']['account_number'], 'DEMO-NO-OPERATIVA')
        self.assertEqual(payment['method'], 'transferencia')

    def test_products_without_price_or_inventory_cannot_start_transfer(self):
        self.product.reference_price = None
        self.product.save(update_fields=['reference_price'])
        response = self.checkout()
        self.assertContains(response, 'sin precio registrado', status_code=409)
        self.product.reference_price = 10000
        self.product.save(update_fields=['reference_price'])
        self.item.delete()
        self.assertEqual(self.checkout().status_code, 409)
        self.assertFalse(Inquiry.objects.filter(kind='compra').exists())
        self.assertFalse(TransferPayment.objects.exists())

    @override_settings(ACADEMIC_CHECKOUT_WITHOUT_PRESCRIPTION=True)
    def test_academic_optical_cart_and_voucher_need_no_recipe_or_price_approval(self):
        self.product.requires_prescription = True
        self.product.save(update_fields=['requires_prescription'])
        data = self.payload()
        preview = self.post('checkout-preview/', {'items': data['items']}, self.owner)
        self.assertEqual(preview.status_code, 200, preview.content)
        summary = preview.json()
        self.assertTrue(summary['can_pay'])
        self.assertFalse(summary['recipe_review'])
        self.assertEqual(summary['review'], [])
        self.assertEqual((summary['original'], summary['discount'], summary['amount']), ('20000', '0', '20000'))
        response = self.checkout(data)
        self.assertEqual(response.status_code, 201, response.content)
        payment = TransferPayment.objects.get()
        self.assertEqual(payment.amount, 20000)
        self.assertFalse(Prescription.objects.exists())
        self.assertIsNone(payment.quote.prescription_id)
        self.assertEqual(self.upload(response.json()['payment']).status_code, 201)
        payment.refresh_from_db()
        self.assertEqual(payment.state, 'submitted')
        self.assertFalse(Order.objects.exists())
        with self.settings(ACADEMIC_CHECKOUT_WITHOUT_PRESCRIPTION=False):
            self.assertEqual(self.review(response.json()['payment']).status_code, 400)
        reviewed = self.review(response.json()['payment'])
        self.assertEqual(reviewed.status_code, 200, reviewed.content)
        self.assertIsNone(Order.objects.get().prescription_id)

    @override_settings(ACADEMIC_CHECKOUT_WITHOUT_PRESCRIPTION=True)
    def test_multiple_products_use_registered_prices_and_valid_benefits(self):
        from .models import AgreementBenefit
        self.product.requires_prescription = True
        self.product.save(update_fields=['requires_prescription'])
        goggles = Product.objects.create(sku='DEMO-SEG-QA', name='Lentes ficticios de seguridad',
                                         category='seguridad', reference_price=12500)
        variant = ProductVariant.objects.create(product=goggles, sku='DEMO-SEG-QA-01')
        Inventory.objects.create(variant=variant, name=goggles.name, category='seguridad', quantity=5)
        buyer_agreement = self.approve_benefits()
        benefit = AgreementBenefit.objects.create(agreement=buyer_agreement, name='Solo armazones',
                                                   kind='percent', value=20, active=True)
        benefit.products.add(self.product)
        items = [self.payload()['items'][0], {'product': goggles.pk, 'quantity': 1}]
        preview = self.post('checkout-preview/', {'items': items}, self.owner).json()
        self.assertEqual((preview['original'], preview['discount'], preview['amount']), ('32500', '4000', '28500'))
        self.assertTrue(preview['can_pay'])
        result = self.checkout(self.payload(items=items, expected_amount=preview['amount']))
        self.assertEqual(result.status_code, 201, result.content)
        payment = TransferPayment.objects.get()
        self.assertEqual((payment.quote.original_amount, payment.amount), (32500, 28500))
        self.assertEqual(payment.quote.benefit_snapshot['discount'], '4000')
        self.assertEqual(set(payment.quote.lines.values_list('unit_price', 'quantity')), {(10000, 2), (12500, 1)})
        self.assertEqual(payment.quote.stock_reservations.count(), 2)

    @override_settings(ACADEMIC_CHECKOUT_WITHOUT_PRESCRIPTION=True)
    def test_restricted_safety_product_still_requires_validated_union_membership(self):
        self.product.category = 'seguridad'
        self.product.mining_only = True
        self.product.requires_prescription = True
        self.product.save(update_fields=['category', 'mining_only', 'requires_prescription'])
        data = self.payload()
        self.assertEqual(self.post('checkout-preview/', {'items': data['items']}, self.owner).status_code, 403)
        self.assertEqual(self.checkout(data).status_code, 403)
        agreement = Agreement.objects.create(name='Sindicato de prueba de compra')
        union = Union.objects.create(agreement=agreement, identifier='checkout-seguridad-qa', state='active')
        membership = UnionMembership.objects.create(union=union, client=self.person, rut=self.person.rut,
            name=self.person.name, email=self.person.email, phone=self.person.phone, role='titular',
            state='pending', accepted_at=timezone.now())
        self.assertEqual(self.checkout(data).status_code, 403)
        membership.state = 'active'
        membership.save(update_fields=['state'])
        result = self.checkout(data)
        self.assertEqual(result.status_code, 201, result.content)
        self.assertEqual(TransferPayment.objects.get().quote.agreement, agreement)

    def test_client_cannot_enable_checkout_or_choose_amount(self):
        self.client.force_login(self.owner)
        response = self.client.patch(f'/api/catalog-management/{self.product.pk}/',
            {'direct_checkout': True}, content_type='application/json')
        self.assertEqual(response.status_code, 403)
        response = self.checkout(self.payload(expected_amount='1', amount='1', approved=True))
        self.assertEqual(response.status_code, 409, response.content)
        self.assertFalse(TransferPayment.objects.exists())
        self.assertFalse(StockReservation.objects.exists())

    def test_recipe_requires_review_even_with_valid_private_upload(self):
        self.product.requires_prescription = True
        self.product.save()
        self.assertEqual(self.checkout().status_code, 400)
        prescription = Prescription.objects.create(client=self.person, issued_on=timezone.localdate(),
            file=SimpleUploadedFile('demo.png', png(), content_type='image/png'))
        self.assertEqual(self.checkout(self.payload(prescription=prescription.pk)).status_code, 409)
        self.assertFalse(TransferPayment.objects.exists())

    def test_current_benefit_is_calculated_and_frozen_in_checkout(self):
        from .models import AgreementBenefit
        agreement = self.approve_benefits()
        benefit = AgreementBenefit.objects.create(agreement=agreement, name='Beneficio ficticio', kind='percent', value=10, active=True)
        self.client.force_login(self.owner)
        product = self.client.get(f'/api/products/{self.product.pk}/').json()
        self.assertEqual((product['catalog_price'], product['catalog_benefit'], product['availability']),
                         ('9000', benefit.name, 'available'))
        result = self.checkout(self.payload(expected_amount='18000'))
        self.assertEqual(result.status_code, 201, result.content)
        self.assertEqual(result.json()['payment']['amount'], '18000')
        benefit.value = 90
        benefit.save()
        self.assertEqual(TransferPayment.objects.get().amount, 18000)

    def test_identical_new_purchase_and_voucher_replay_are_independent(self):
        first_data = self.payload()
        first = self.checkout(first_data).json()['payment']
        self.assertEqual(self.upload(first).status_code, 201)
        self.assertEqual(self.upload(first).status_code, 200)
        changed_amount = {**first_data, 'expected_amount': '1'}
        self.assertEqual(self.checkout(changed_amount).status_code, 409)
        second = self.checkout(self.payload()).json()['payment']
        self.assertNotEqual(first['id'], second['id'])
        self.assertNotEqual(first['folio'], second['folio'])
        self.assertEqual(second['state'], 'pending')
        self.assertEqual(self.upload(second).status_code, 201)
        self.assertEqual(PaymentVoucher.objects.values('payment_id').distinct().count(), 2)
        self.assertEqual(StockReservation.objects.count(), 2)

    def test_unavailable_stock_rolls_back_whole_checkout(self):
        self.item.quantity = 1
        self.item.save()
        self.assertEqual(self.checkout().status_code, 409)
        self.assertFalse(TransferPayment.objects.exists())
        self.assertFalse(Inquiry.objects.filter(kind='compra').exists())

    def test_preview_explains_price_and_recipe_and_checks_unreserved_units(self):
        self.product.requires_prescription = True
        self.product.reference_price = None
        self.product.save()
        preview = self.post('checkout-preview/', self.payload(), self.owner)
        self.assertEqual(preview.status_code, 200, preview.content)
        self.assertTrue(preview.json()['pending'])
        self.assertEqual(len(preview.json()['review']), 2)
        self.product.requires_prescription = False
        self.product.reference_price = 10000
        self.product.save(update_fields=['reference_price', 'requires_prescription'])
        self.assertEqual(self.checkout().status_code, 201)
        remaining = self.post('checkout-preview/', self.payload(items=[{
            'product': self.product.pk, 'variant': '', 'quantity': 4,
        }]), self.owner)
        self.assertIn('stock insuficiente', remaining.json()['blockers'][0])

    def test_particular_purchase_with_recipe_reopens_for_payment_after_review(self):
        self.product.requires_prescription = True
        self.product.save()
        prescription = Prescription.objects.create(client=self.person, issued_on=timezone.localdate(),
            file=SimpleUploadedFile('receta-ficticia.png', png(), content_type='image/png'))
        result = self.post('checkout/', self.payload(mode='cotizacion', prescription=prescription.pk), self.owner)
        self.assertEqual(result.status_code, 201, result.content)
        purchase_id = result.json()['id']
        quoted = self.post(f'purchases/{purchase_id}/quote/', {}, self.seller)
        self.assertEqual(quoted.status_code, 201, quoted.content)
        quote = Quote.objects.get(pk=quoted.json()['id'])
        self.client.force_login(self.seller)
        approval = self.client.patch(f'/api/quotes/{quote.pk}/', {
            'approved': True, 'characteristics': {'frame': self.product.name, 'crystal': 'Cristal ficticio', 'focus': 'monofocal'},
        }, content_type='application/json')
        self.assertEqual(approval.status_code, 200, approval.content)
        path = f'quotes/{quote.pk}/confirm-payment/'
        self.assertEqual(self.post(path, {'confirmed': True}, self.seller).status_code, 400)
        paid = self.post(path, {'confirmed': True, 'prescription_reviewed': True}, self.seller)
        self.assertEqual(paid.status_code, 201, paid.content)
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(f'/api/purchases/{purchase_id}/').json()['payment'], paid.json()['id'])
        self.assertEqual(self.upload(paid.json()).status_code, 201)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(f'/api/purchases/{purchase_id}/').status_code, 404)

    def test_retry_reference_cannot_be_reassigned_or_change_selection(self):
        data = self.payload()
        self.assertEqual(self.checkout(data).status_code, 201)
        changed = {**data, 'items': [{'product': self.product.pk, 'variant': '', 'quantity': 1}]}
        self.assertEqual(self.checkout(changed).status_code, 409)
        self.assertEqual(self.checkout(data, self.other).status_code, 409)
        self.assertEqual(TransferPayment.objects.count(), 1)

    def test_voucher_rejection_reupload_approval_and_private_persistence(self):
        result = self.checkout()
        payment = result.json()['payment']
        invalid = self.upload(payment, SimpleUploadedFile('fake.pdf', b'not a PDF'))
        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(self.upload(payment).status_code, 201)
        self.assertEqual(self.review(payment, 'rejected').status_code, 200)
        retry = SimpleUploadedFile('corregido.png', png() + b'ficticio-corregido', content_type='image/png')
        self.assertEqual(self.upload(payment, retry).status_code, 201)
        self.assertEqual(self.review(payment).status_code, 200)
        self.assertEqual(self.review(payment).status_code, 400)
        self.assertEqual(Order.objects.count(), 1)
        self.assertEqual(PaymentVoucher.objects.count(), 2)
        self.client.logout()
        self.client.force_login(self.owner)
        response = self.client.get(f'/api/payments/{payment["id"]}/')
        self.assertEqual(response.json()['state'], 'approved')
        url = response.json()['vouchers'][-1]['url']
        download = self.client.get(url)
        self.assertEqual(download.status_code, 200)
        # El iterador del cliente Django cierra la respuesta y el archivo al agotarse.
        self.assertTrue(b''.join(download.streaming_content))
        preview = self.client.get(url+'?vista=1')
        self.assertIn('inline', preview['Content-Disposition'])
        self.assertIn('no-store', preview['Cache-Control'])
        self.assertTrue(b''.join(preview.streaming_content))
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.get(url+'?vista=1').status_code, 404)
        self.assertEqual(self.client.get(f'/api/payments/{payment["id"]}/').status_code, 404)

    def test_reviewed_purchase_can_resume_checkout_without_second_quote(self):
        values = self.payload(mode='cotizacion')
        result = self.post('checkout/', values, self.owner)
        self.assertEqual(result.status_code, 201, result.content)
        pk = result.json()['id']
        quoted = self.post(f'purchases/{pk}/quote/', {}, self.seller)
        quote = Quote.objects.get(pk=quoted.json()['id'])
        quote.approved = True
        quote.save()
        confirmed = self.post(f'quotes/{quote.pk}/confirm-payment/', {'confirmed': True}, self.seller)
        self.assertEqual(confirmed.status_code, 201, confirmed.content)
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(f'/api/purchases/{pk}/').json()['payment'], confirmed.json()['id'])

    def test_checkout_requires_session_csrf_and_explicit_consent(self):
        for changes in ({'confirmed': False}, {'contact_authorized': False}, {'mode': 'cotizacion'}):
            self.assertEqual(self.checkout(self.payload(**changes)).status_code, 400)
        browser = HttpClient(enforce_csrf_checks=True)
        browser.force_login(self.owner)
        self.assertEqual(browser.post('/api/checkout-payment/', self.payload(), content_type='application/json').status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.post('/api/checkout-payment/', self.payload(), content_type='application/json').status_code, 403)

    def test_staff_summary_uses_real_counts_and_staff_permissions(self):
        payment = self.checkout().json()['payment']
        self.assertEqual(self.upload(payment).status_code, 201)
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get('/api/staff-summary/').json(), {})
        self.client.force_login(self.seller)
        summary = self.client.get('/api/staff-summary/').json()
        self.assertEqual(summary['payments'], 1)
        self.assertNotIn('workers', summary)
        self.assertEqual(self.client.get('/api/payments/?state=for_review').json()['count'], summary['payments'])
        self.assertEqual(self.client.get('/admin/').status_code, 302)
        self.client.force_login(self.admin)
        self.assertContains(self.client.get('/admin/'), 'Administración de Ópticas Amaru')
        self.assertContains(self.client.get('/admin/'), 'Regularización de cuentas anteriores')

    def test_throttle_prevents_unlimited_checkout_attempts(self):
        statuses = [self.checkout(self.payload(confirmed=False)).status_code for _ in range(13)]
        self.assertEqual(statuses[-1], 429)
        cache.clear()
