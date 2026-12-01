"""Inventario de catálogo, reservas de pagos y controles del personal."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import connections
from django.test import Client as HttpClient, TestCase, TransactionTestCase, override_settings, skipUnlessDBFeature
from django.utils import timezone

from . import test_commercial
from .models import (
    Client, Inquiry, Inventory, PaymentVoucher, Product, ProductVariant, Quote, StockMovement, StockReservation,
    TransferPayment,
)


def checkout_data(product, *, variant='', quantity=1):
    return {'items': [{'product': product.pk, 'variant': variant, 'quantity': quantity}],
            'mode': 'compra', 'reason': 'Compra de inventario ficticio', 'contact_authorized': True,
            'confirmed': True, 'expected_amount': quantity * product.reference_price, 'idempotency_key': str(uuid4())}


@override_settings(ACADEMIC_CHECKOUT_WITHOUT_PRESCRIPTION=True)
class StockIntegrityTests(TestCase):
    setUp = test_commercial.CommercialTests.setUp
    post = test_commercial.CommercialTests.post
    review = test_commercial.CommercialTests.review
    upload = test_commercial.CommercialTests.upload

    def item_quantity(self, quantity):
        self.item.quantity = quantity
        self.item.save(update_fields=['quantity'])

    def cart(self, payload, *, owner=False):
        client = self.client if owner else HttpClient()
        if owner:
            client.force_login(self.owner)
        return client.post('/api/cart-stock/', {'items': payload['items']}, content_type='application/json')

    def check_payment(self, payload):
        return self.post('checkout-payment/', payload, self.owner)

    def add_variant(self, label, quantity):
        variant = ProductVariant.objects.create(product=self.product, label=label, color=label, sku='SKU-' + label)
        return Inventory.objects.create(variant=variant, name=label, category='armazon', quantity=quantity)

    def held_stock(self, quantity, *, hours=1):
        return StockReservation.objects.create(quote=self.quote, inventory=self.item, quantity=quantity,
                                               expires_at=timezone.now() + timedelta(hours=hours))

    def test_ten_and_one_units_are_limited_and_cart_does_not_reserve(self):
        self.item_quantity(10)
        self.assertEqual(self.cart(checkout_data(self.product, quantity=10)).status_code, 200)
        excess = self.cart(checkout_data(self.product, quantity=11))
        self.assertContains(excess, 'Solo hay 10 unidades disponibles', status_code=409)
        self.assertFalse(StockReservation.objects.exists())
        self.assertFalse(StockMovement.objects.exists())
        self.assertEqual(self.check_payment(checkout_data(self.product, quantity=11)).status_code, 409)
        self.assertFalse(TransferPayment.objects.exists())
        self.item_quantity(1)
        self.assertEqual(self.check_payment(checkout_data(self.product)).status_code, 201)
        self.assertEqual(self.cart(checkout_data(self.product)).status_code, 409)
        self.assertEqual(StockReservation.objects.get().quantity, 1)

    def test_zero_untracked_and_all_reserved_are_not_sellable(self):
        payload = checkout_data(self.product)
        for identifier in ('zero', 'reserved', 'missing'):
            with self.subTest(identifier=identifier):
                if identifier == 'zero':
                    self.item_quantity(0)
                elif identifier == 'reserved':
                    self.item_quantity(5)
                    self.held_stock(5)
                else:
                    StockReservation.objects.all().delete()
                    self.item.delete()
                product = HttpClient().get(f'/api/products/{self.product.pk}/').json()
                self.assertEqual(product['availability'], 'out')
                self.assertEqual(product['variant_options'][0]['available_quantity'], 0)
                self.assertEqual(self.cart(payload).status_code, 409)
                self.assertEqual(self.check_payment(payload).status_code, 409)
        self.assertFalse(Inquiry.objects.filter(kind='compra').exists())

    def test_catalog_uses_each_variant_and_reports_untracked_sizes(self):
        self.product.variants = ['Negro', 'Azul', 'Transparente', 'Gris']
        self.product.save(update_fields=['variants'])
        for label, quantity in [('Negro', 5), ('Azul', 0), ('Transparente', 3)]:
            self.add_variant(label, quantity)
        product = HttpClient().get(f'/api/products/{self.product.pk}/').json()
        self.assertEqual(product['available_variants'], ['Negro', 'Transparente'])
        self.assertEqual({option['label']: option['available_quantity'] for option in product['variant_options']},
                         {'Negro': 5, 'Azul': 0, 'Transparente': 3, 'Gris': 0})
        for label in ('Azul', 'Gris'):
            data = checkout_data(self.product, variant=label)
            self.assertEqual(self.cart(data).status_code, 409)
            self.assertEqual(self.check_payment(data).status_code, 409)
        self.assertEqual(self.check_payment(checkout_data(self.product, variant='Transparente', quantity=4)).status_code, 409)
        self.assertEqual(self.check_payment(checkout_data(self.product, variant='Negro', quantity=3)).status_code, 201)

    def test_preexisting_negative_balance_is_reported_and_quarantines_product(self):
        self.product.variants = ['', 'Azul']
        self.product.save(update_fields=['variants'])
        self.add_variant('Azul', 5)
        self.item_quantity(1)
        reservation = self.held_stock(2)
        self.client.force_login(self.seller)
        row = self.client.get('/api/stock/?stock=inconsistent').json()['results'][0]
        self.assertEqual((row['id'], row['quantity'], row['reserved'], row['available'], row['deficit']),
                         (self.item.pk, 1, 2, 0, 1))
        summary = self.client.get('/api/stock/summary/').json()
        self.assertEqual(summary['inconsistent'], 1)
        product = HttpClient().get(f'/api/products/{self.product.pk}/').json()
        self.assertEqual(product['availability'], 'out')
        self.assertEqual(self.cart(checkout_data(self.product, variant='Azul')).status_code, 409)
        self.assertEqual(self.check_payment(checkout_data(self.product, variant='Azul')).status_code, 409)
        reservation.refresh_from_db()
        self.assertEqual((reservation.quantity, reservation.state), (2, 'active'))
        path = f'stock/{self.item.pk}/movement/'
        self.assertEqual(self.post(path, {'kind': 'adjustment', 'quantity': 0, 'reason': 'Conteo ficticio',
                                         'operation': str(uuid4())}, self.seller).status_code, 400)
        self.assertEqual(self.post(path, {'kind': 'adjustment', 'quantity': 2, 'reason': 'Conteo ficticio conciliado',
                                         'operation': str(uuid4())}, self.seller).status_code, 200)
        self.assertEqual(StockMovement.objects.get().after, 2)
        self.assertEqual(self.cart(checkout_data(self.product, variant='Azul')).status_code, 200)

    def test_voucher_respects_valid_hold_and_expired_hold_cannot_displace_another_buyer(self):
        self.item_quantity(1)
        response = self.check_payment(checkout_data(self.product))
        self.assertEqual(response.status_code, 201, response.content)
        payment = response.json()['payment']
        self.assertEqual(self.cart(checkout_data(self.product)).status_code, 409)
        # Retirar una publicación no elimina las unidades comprometidas a un pago existente.
        self.variant.active = False
        self.variant.save(update_fields=['active'])
        self.assertEqual(self.upload(payment).status_code, 201)
        self.assertEqual(self.review(payment).status_code, 200)
        self.assertEqual(PaymentVoucher.objects.count(), 1)
        self.assertEqual(StockMovement.objects.count(), 0)

        self.variant.active = True
        self.variant.save(update_fields=['active'])
        StockReservation.objects.all().update(expires_at=timezone.now() - timedelta(seconds=1))
        second = self.check_payment(checkout_data(self.product)).json()['payment']
        StockReservation.objects.filter(quote__transfer_payment__pk=second['id']).update(expires_at=timezone.now() - timedelta(seconds=1))
        third = self.check_payment(checkout_data(self.product)).json()['payment']
        self.assertEqual(self.upload(second).status_code, 400)
        self.assertEqual(self.post(f'payments/{third["id"]}/review/', {
            'state': 'cancelled', 'expected_state': 'pending', 'observations': 'Cancelación ficticia.',
            'bank_checked': False}, self.seller).status_code, 200)
        self.assertEqual(self.cart(checkout_data(self.product)).status_code, 200)

    def test_catalog_management_uses_existing_staff_shell_only_with_permission(self):
        path = '/app/catalogo.html?gestion=1'
        self.assertContains(self.client.get(path), 'data-experience="public"')
        self.client.force_login(self.owner)
        self.assertContains(self.client.get(path), 'data-experience="public"')
        self.assertEqual(self.client.get('/api/catalog-management/').status_code, 403)
        self.client.force_login(self.admin)
        response = self.client.get(path)
        self.assertContains(response, 'data-experience="staff"')
        self.assertContains(response, 'data-page="catalogo"')
        self.assertContains(response, 'Administración de catálogo')
        self.assertContains(self.client.get('/app/catalogo.html'), 'data-experience="public"')


class LastUnitTests(TransactionTestCase):
    @skipUnlessDBFeature('has_select_for_update')
    def test_only_one_customer_reserves_the_last_unit(self):
        cache.clear()
        product = Product.objects.create(sku='DEMO-CONCURRENCIA', name='Última unidad ficticia',
                                         category='armazon', reference_price=10000)
        variant = ProductVariant.objects.create(product=product, sku='DEMO-CONCURRENCIA-UNICA')
        item = Inventory.objects.create(variant=variant, name=product.name, category=product.category, quantity=1)
        buyers = []
        for index, rut in enumerate(('12345678-5', '11111111-1')):
            user = get_user_model().objects.create_user(f'inventory_race_{index}')
            Client.objects.create(user=user, rut=rut, name='Cliente ficticio', category='particular')
            buyers.append(user)
        gate = Barrier(2, timeout=15)

        def request(user):
            try:
                client = HttpClient()
                client.force_login(user)
                gate.wait()
                response = client.post('/api/checkout-payment/', checkout_data(product), content_type='application/json')
                return response.status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as workers:
            self.assertEqual(sorted(workers.map(request, buyers)), [201, 409])
        self.assertEqual(TransferPayment.objects.count(), 1)
        self.assertEqual(StockReservation.objects.get().quantity, 1)
        item.refresh_from_db()
        self.assertEqual(item.quantity, 1)
        self.assertFalse(StockMovement.objects.exists())
