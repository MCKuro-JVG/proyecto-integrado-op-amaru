"""Disponibilidad pública y bloqueos administrados, sin exponer reservas."""
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from rest_framework import permissions, serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError
from rest_framework.response import Response

from .models import AgendaBlock, AppointmentReservation, SiteConfiguration, default_agenda_hours, validate_agenda_hours


class AgendaConflict(APIException):
    status_code = 409
    default_detail = "El horario ya no está disponible. Selecciona otro."


def lock_agenda():
    config, _ = SiteConfiguration.objects.select_for_update().get_or_create(pk=1)
    return config


def is_open(config, day, slot):
    if day < timezone.localdate() or slot.strftime("%H:%M") not in config.agenda_hours.get(str(day.weekday()), []):
        return False
    return not AgendaBlock.objects.filter(day=day, active=True, slot__in=["", slot.strftime("%H:%M")]).exists()


@api_view(["GET"])
@permission_classes([permissions.AllowAny])
def availability(request):
    today = timezone.localdate()
    end = today + timedelta(days=29)
    hours = SiteConfiguration.objects.filter(pk=1).values_list("agenda_hours", flat=True).first()
    if hours is None:
        hours = default_agenda_hours()
    blocked = set(AgendaBlock.objects.filter(day__range=(today, end), active=True).values_list("day", "slot"))
    occupied = {
        (day, slot.strftime("%H:%M"))
        for day, slot in AppointmentReservation.objects.filter(day__range=(today, end)).values_list("day", "slot")
    }
    days = []
    calendar = []
    for offset in range(30):
        day = today + timedelta(days=offset)
        date = day.isoformat()
        all_day_blocked = (day, "") in blocked
        slots = []
        # Las reservas existentes siguen visibles aunque cambie el horario semanal.
        day_slots = set(hours.get(str(day.weekday()), [])) | {slot for reserved_day, slot in occupied if reserved_day == day}
        for slot in sorted(day_slots):
            if (day, slot) in occupied:
                status = "occupied"
            elif all_day_blocked or (day, slot) in blocked:
                status = "blocked"
            else:
                status = "available"
            slots.append({"time": slot, "status": status})
        available = [slot["time"] for slot in slots if slot["status"] == "available"]
        if available:
            days.append({"day": date, "slots": available})
        calendar.append({"day": date, "slots": slots})
    response = Response({"days": days, "calendar": calendar, "timezone": "America/Santiago"})
    response["Cache-Control"] = "no-store"
    return response


@api_view(['GET', 'PATCH'])
def weekly_hours(request):
    if not request.user.has_perm('gestion.view_agendablock'):
        raise PermissionDenied()
    if request.method == 'GET':
        hours = SiteConfiguration.objects.filter(pk=1).values_list('agenda_hours', flat=True).first()
        return Response({'hours': default_agenda_hours() if hours is None else hours})
    if not request.user.has_perm('gestion.change_agendablock'):
        raise PermissionDenied()
    hours = request.data.get('hours')
    if not isinstance(hours, dict) or set(hours) != set(map(str, range(7))):
        raise ValidationError('Indica los horarios de los siete días de la semana.')
    validate_agenda_hours(hours)
    from .services import audit
    with transaction.atomic():
        configuration = lock_agenda()
        configuration.agenda_hours = {day: sorted(slots) for day, slots in hours.items()}
        configuration.save(update_fields=['agenda_hours'])
        audit(request.user, 'Horario semanal de atención actualizado', configuration)
    return Response({'hours': configuration.agenda_hours})


class BlockInput(serializers.Serializer):
    day = serializers.DateField()
    slot = serializers.TimeField(required=False, input_formats=["%H:%M"])
    active = serializers.BooleanField(default=True)


@api_view(["GET", "POST"])
def blocks(request):
    if request.method == "GET":
        if not request.user.has_perm("gestion.view_agendablock"):
            raise PermissionDenied()
        rows = AgendaBlock.objects.order_by("-day", "slot").values("day", "slot", "active")[:100]
        return Response(list(rows))
    if not request.user.has_perms(["gestion.add_agendablock", "gestion.change_agendablock"]):
        raise PermissionDenied()
    data = BlockInput(data=request.data)
    data.is_valid(raise_exception=True)
    values = data.validated_data
    day, active = values["day"], values["active"]
    slot = values["slot"].strftime("%H:%M") if "slot" in values else ""
    if day < timezone.localdate():
        raise ValidationError("Solo puedes modificar bloqueos desde hoy.")
    from .services import audit

    with transaction.atomic():
        lock_agenda()
        if active:
            reserved = AppointmentReservation.objects.filter(day=day)
            if slot:
                reserved = reserved.filter(slot=slot)
            if reserved.exists():
                raise AgendaConflict("Cancela primero las solicitudes activas que ocupan ese horario.")
        block, _ = AgendaBlock.objects.update_or_create(day=day, slot=slot, defaults={"active": active})
        audit(request.user, "Bloqueo de agenda" if active else "Liberación de bloqueo de agenda", block)
    return Response({"day": day, "slot": slot, "active": active})
