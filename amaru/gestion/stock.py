"""Existencias físicas y reservas, serializadas mediante el bloqueo de Inventory."""
from collections import Counter
from datetime import timedelta
import uuid

from django.db import transaction
from django.db.models import F, IntegerField, OuterRef, Q, Subquery, Sum, Value
from django.db.models.functions import Cast, Coalesce, Greatest
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from .models import Inventory, Product, ProductVariant, StockMovement, StockReservation, TransferConfiguration
from .services import audit
from .initial_rules import label as display_label


def active_reservations(rows=None):
    if rows is None:
        rows = StockReservation.objects.all()
    return rows.filter(state='active', expires_at__gt=timezone.now())


def reserved(item):
    return active_reservations(item.reservations).aggregate(n=Sum('quantity'))['n'] or 0


def with_availability(rows):
    held = active_reservations().filter(inventory_id=OuterRef('pk')).values('inventory').annotate(n=Sum('quantity')).values('n')
    # El físico es UNSIGNED en MariaDB. El saldo de diagnóstico admite un déficit.
    return rows.annotate(reserved_units=Coalesce(Subquery(held, output_field=IntegerField()), Value(0)),
        balance_units=Cast(F('quantity'), IntegerField()) - F('reserved_units'),
        available_units=Greatest(F('balance_units'), Value(0)))


def catalog_variants():
    return ProductVariant.objects.select_related('stock').annotate(
        held=Sum('stock__reservations__quantity', filter=Q(
            stock__reservations__state='active', stock__reservations__expires_at__gt=timezone.now(),
        ), default=0),
    )


def catalog_availability(product):
    # El catálogo permite consultar las variantes sin existencias. Un déficit bloquea el producto.
    variants = {variant.label: variant for variant in product.catalog_variants}
    deficit = any(hasattr(variant, 'stock') and variant.stock.quantity < variant.held for variant in variants.values())
    options = {}
    for label in product.variants or ['']:
        variant = variants.get(label)
        available = variant and variant.active and hasattr(variant, 'stock') and not deficit
        options[label] = (variant, variant.stock.quantity - variant.held if available else 0)
    return options


def shortage(label, available):
    if available < 1:
        return f'{label}: no hay unidades disponibles. Actualiza tu carrito.'
    return f'{label}: stock insuficiente. Solo hay {available} unidades disponibles.'


@transaction.atomic
def move(item_id, user, *, kind, quantity, reason, operation, reference='', supplier=None, unit_cost=None):
    if (kind not in ('entry', 'exit', 'adjustment') or not isinstance(quantity, int)
            or quantity < (0 if kind == 'adjustment' else 1)):
        raise ValidationError('Indica un tipo y una cantidad de movimiento válidos.')
    item = Inventory.objects.select_for_update().get(pk=item_id)
    previous = StockMovement.objects.filter(operation=operation).first()
    if previous:
        if (previous.inventory_id != item.pk or previous.kind != kind or previous.reason != reason
                or (previous.after if kind == 'adjustment' else abs(previous.delta)) != quantity):
            raise ValidationError('La referencia de movimiento ya fue utilizada con otros datos.')
        return previous
    delta = quantity - item.quantity if kind == 'adjustment' else quantity * (-1 if kind == 'exit' else 1)
    after = item.quantity + delta
    if after < reserved(item) or after < 0:
        raise ValidationError('Stock insuficiente. Hay unidades reservadas que deben conservarse.')
    row = StockMovement.objects.create(inventory=item, kind=kind, delta=delta, before=item.quantity,
        after=after, reason=reason, operation=operation, reference=reference, supplier=supplier,
        unit_cost=unit_cost, actor=user)
    item.quantity = after
    if unit_cost is not None and kind == 'entry':
        item.unit_cost = unit_cost
    item.save(update_fields=['quantity', 'unit_cost'])
    audit(user, f'Inventario {kind} · {delta:+d} unidades · {reason}', item)
    return row


def quote_requirements(quote, *, for_payment=False):
    requirements = Counter()
    disabled = set()
    for line in quote.lines.select_related('product'):
        variant = line.product.stock_variants.filter(label=line.variant).first()
        if variant and hasattr(variant, 'stock'):
            requirements[variant.stock.pk] += line.quantity
            if not (line.product.active and variant.active):
                disabled.add(variant.stock.pk)
        elif for_payment or line.product.stock_variants.exists():
            name = display_label('Product', 'name', line.product_name or line.product.name)
            raise ValidationError(f'{name}: la variante no tiene existencias registradas.')
    return requirements, disabled


def reserve_quote(quote, user, *, paid=False, for_payment=False):
    """Mantiene los compromisos ya reservados y revalida los vencidos bajo bloqueo."""
    if for_payment:
        # Conserva el orden de bloqueo del checkout: productos, luego existencias.
        list(Product.objects.select_for_update().filter(
            pk__in=quote.lines.values('product_id')).order_by('pk').values_list('pk', flat=True))
    requirements, disabled = quote_requirements(quote, for_payment=for_payment)
    if for_payment and not requirements:
        raise ValidationError('El pago requiere productos con inventario asociado.')
    if not requirements:
        return
    items = Inventory.objects.filter(pk__in=requirements)
    if for_payment:
        items = Inventory.objects.filter(variant__product_id__in=quote.lines.values('product_id'))
    balances = {item.pk: (item, reserved(item)) for item in items.select_for_update().order_by('pk')}
    bad_products = {item.variant.product_id for item, held in balances.values() if for_payment and held > item.quantity}
    config = TransferConfiguration.objects.first()
    now = timezone.now()
    expiry = now + (timedelta(days=36500) if paid else timedelta(hours=config.reserve_hours if config else 48))
    for pk, quantity in sorted(requirements.items()):
        item, held = balances[pk]
        current = StockReservation.objects.filter(quote=quote, inventory=item).first()
        if current and current.state == 'consumed':
            continue
        valid = current and current.state == 'active' and current.expires_at > now
        own_quantity = current.quantity if valid else 0
        blocked = pk in disabled or (for_payment and item.variant.product_id in bad_products)
        if held > item.quantity or (blocked and quantity > own_quantity):
            raise ValidationError(shortage(item.display_name, 0))
        available = item.quantity - held + own_quantity
        if quantity > available:
            raise ValidationError(shortage(item.display_name, max(0, available)))
        StockReservation.objects.update_or_create(quote=quote, inventory=item,
            defaults={'quantity': quantity, 'state': 'active', 'expires_at': expiry})
        audit(user, 'Reserva de existencias confirmada', item)


def release_quote(quote, user):
    for row in quote.stock_reservations.order_by('inventory_id'):
        Inventory.objects.select_for_update().get(pk=row.inventory_id)
        if row.state == 'active':
            row.state = 'released'
            row.save(update_fields=['state', 'updated_at'])
            audit(user, 'Reserva liberada por cancelación', row)


def dispatch_quote(quote, user):
    requirements, _ = quote_requirements(quote, for_payment=hasattr(quote, 'transfer_payment'))
    rows = list(quote.stock_reservations.order_by('inventory_id'))
    if dict(requirements) != {row.inventory_id: row.quantity for row in rows}:
        raise ValidationError('La orden necesita reservas que cubran todas sus unidades antes de la entrega.')
    for row in rows:
        item = Inventory.objects.select_for_update().get(pk=row.inventory_id)
        if row.state == 'consumed':
            continue
        if row.state != 'active' or row.expires_at <= timezone.now():
            raise ValidationError('La reserva expiró o fue cancelada. Solicita revisión del vendedor.')
        if item.quantity < row.quantity:
            raise ValidationError('Existencias inconsistentes. Revisa el inventario.')
        row.state = 'consumed'
        row.save(update_fields=['state', 'updated_at'])
        # El identificador determinista garantiza una sola salida de Kardex por reserva.
        move(item.pk, user, kind='exit', quantity=row.quantity, reason='Entrega de lentes',
             operation=uuid.uuid5(uuid.NAMESPACE_URL, f'amaru-reserva-{row.pk}'), reference=quote.folio)
