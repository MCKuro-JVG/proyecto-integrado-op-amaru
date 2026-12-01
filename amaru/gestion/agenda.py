"""Disponibilidad, cupos y cambios de agenda. La API pública nunca lista reservas."""
from collections import Counter
from datetime import datetime, timedelta
import re

from django.core.exceptions import ValidationError as ModelValidationError
from django.db import transaction
from django.utils import timezone
from rest_framework import permissions, serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError
from rest_framework.response import Response

from .models import AgendaBlock, AppointmentReservation, Inquiry, SiteConfiguration, validate_agenda_hours


BOOKING_DAYS = 30
AppointmentStatus = Inquiry.AppointmentStatus
AppointmentMode = Inquiry.AppointmentMode
UPCOMING = (AppointmentStatus.CONFIRMED, AppointmentStatus.RESCHEDULED)
ACTIVE = (*UPCOMING, AppointmentStatus.IN_PROGRESS)
TRANSITIONS = {
    **dict.fromkeys(UPCOMING, (AppointmentStatus.IN_PROGRESS, AppointmentStatus.COMPLETED,
                              AppointmentStatus.CANCELLED, AppointmentStatus.MISSED)),
    AppointmentStatus.IN_PROGRESS: (AppointmentStatus.COMPLETED, AppointmentStatus.CANCELLED),
}


class AgendaConflict(APIException):
    status_code = 409
    default_detail = "El horario ya no está disponible. Selecciona otro."


def lock_agenda():
    # Reservar, reagendar y cambiar la disponibilidad utilizan el mismo bloqueo en MariaDB.
    config, _ = SiteConfiguration.objects.select_for_update().get_or_create(pk=1)
    return config


def is_future_slot(day, slot, now):
    return datetime.combine(day, slot) > now.replace(tzinfo=None)


def next_seat(config, day, slot, rut, phone, *, exclude=None):
    now = timezone.localtime()
    allowed_hours = config.agenda_hours.get(str(day.weekday()), [])
    time_label = slot.strftime("%H:%M")
    if (day >= now.date() + timedelta(days=BOOKING_DAYS) or not is_future_slot(day, slot, now)
            or time_label not in allowed_hours
            or AgendaBlock.objects.filter(day=day, active=True, slot__in=["", time_label]).exists()):
        raise AgendaConflict()

    reservations = AppointmentReservation.objects.select_for_update().select_related("inquiry").filter(day=day, slot=slot)
    if exclude:
        reservations = reservations.exclude(inquiry=exclude)
    occupied = set()
    phone_digits = re.sub(r"\D", "", phone)
    for reservation in reservations:
        row = reservation.inquiry
        if row.status in ACTIVE:
            # Los envíos antiguos sin RUT se comparan por teléfono en el mismo horario.
            duplicate = (row.registration_rut == rut if row.registration_rut and rut
                         else re.sub(r"\D", "", row.phone) == phone_digits)
            if duplicate:
                raise AgendaConflict("Ya tienes una atención registrada para ese horario.")
        occupied.add(reservation.seat)
    if len(occupied) < config.agenda_capacity:
        for seat in range(1, config.agenda_capacity + 1):
            if seat not in occupied:
                return seat
    raise AgendaConflict()


def appointment_confirmation(inquiry):
    return {
        "name": inquiry.name, "service": inquiry.service, "day": inquiry.day.isoformat(),
        "slot": inquiry.slot.strftime("%H:%M"), "code": inquiry.public_reference, "status": inquiry.status,
    }


class AppointmentChange(serializers.Serializer):
    day = serializers.DateField(required=False)
    slot = serializers.TimeField(required=False, input_formats=["%H:%M"])
    status = serializers.CharField(required=False, max_length=20)

    def validate(self, data):
        if set(data) not in ({"day", "slot"}, {"status"}):
            raise ValidationError("Indica la nueva fecha y hora, o selecciona un estado.")
        return data


def change_appointment(config, inquiry, data, actor):
    from .services import audit

    form = AppointmentChange(data=data)
    form.is_valid(raise_exception=True)
    values = form.validated_data
    previous_status = inquiry.status
    if "day" in values:
        if previous_status not in UPCOMING:
            raise AgendaConflict("Esta atención ya no se puede reagendar.")
        day, slot = values["day"], values["slot"]
        if (day, slot) == (inquiry.day, inquiry.slot):
            raise ValidationError("Selecciona una fecha u hora distinta.")
        seat = next_seat(config, day, slot, inquiry.registration_rut or (inquiry.client.rut if inquiry.client else ""),
                         inquiry.phone, exclude=inquiry)
        previous_slot = f"{inquiry.day} {inquiry.slot:%H:%M}"
        AppointmentReservation.objects.update_or_create(
            inquiry=inquiry, defaults={"day": day, "slot": slot, "seat": seat})
        inquiry.day, inquiry.slot = day, slot
        inquiry.status = AppointmentStatus.RESCHEDULED
        action = f"Atención reagendada: {previous_slot} → {day} {slot:%H:%M}"
    else:
        new_status = values["status"]
        if new_status == previous_status:
            return
        if new_status not in TRANSITIONS.get(previous_status, ()):
            raise AgendaConflict("Ese cambio de estado no está disponible para esta atención.")
        if new_status == AppointmentStatus.CANCELLED:
            AppointmentReservation.objects.filter(inquiry=inquiry).delete()
        inquiry.status = new_status
        action = f"Atención: {previous_status} → {new_status}"
    inquiry.save(update_fields=["day", "slot", "status", "updated_at"])
    audit(actor, action, inquiry)


@api_view(["GET"])
@permission_classes([permissions.AllowAny])
def availability(request):
    now = timezone.localtime()
    today = now.date()
    end = today + timedelta(days=BOOKING_DAYS - 1)
    config = SiteConfiguration.objects.filter(pk=1).first() or SiteConfiguration()
    blocked = set(AgendaBlock.objects.filter(day__range=(today, end), active=True).values_list("day", "slot"))
    occupied = Counter(AppointmentReservation.objects.filter(day__range=(today, end)).values_list("day", "slot"))
    by_day = {}
    for (day, slot), count in occupied.items():
        by_day.setdefault(day, {})[slot.strftime("%H:%M")] = count
    days = []
    calendar = []
    for offset in range(BOOKING_DAYS):
        day = today + timedelta(days=offset)
        date = day.isoformat()
        scheduled = set(config.agenda_hours.get(str(day.weekday()), []))
        reserved = by_day.get(day, {})
        slots = []
        # Las horas con reservas siguen visibles si luego cambia el horario semanal.
        for slot in sorted(scheduled | reserved.keys()):
            if reserved.get(slot, 0) >= config.agenda_capacity or (slot in reserved and slot not in scheduled):
                status = "occupied"
            elif (day, "") in blocked or (day, slot) in blocked or (day == today and slot <= now.strftime("%H:%M")):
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


class AgendaSettings(serializers.Serializer):
    hours = serializers.DictField()
    capacity = serializers.IntegerField(min_value=1, max_value=20, required=False)

    def validate_hours(self, hours):
        if set(hours) != set(map(str, range(7))):
            raise ValidationError("Indica los horarios de los siete días de la semana.")
        try:
            validate_agenda_hours(hours)
        except ModelValidationError as exc:
            raise ValidationError(exc.messages) from exc
        return {day: sorted(slots) for day, slots in hours.items()}


@api_view(["GET", "PATCH"])
def weekly_hours(request):
    if not request.user.has_perm("gestion.view_agendablock"):
        raise PermissionDenied()
    if request.method == "GET":
        config = SiteConfiguration.objects.filter(pk=1).first() or SiteConfiguration()
        return Response({"hours": config.agenda_hours, "capacity": config.agenda_capacity})
    if not request.user.has_perm("gestion.change_agendablock"):
        raise PermissionDenied()
    form = AgendaSettings(data=request.data)
    form.is_valid(raise_exception=True)
    from .services import audit
    with transaction.atomic():
        config = lock_agenda()
        config.agenda_hours = form.validated_data["hours"]
        config.agenda_capacity = form.validated_data.get("capacity", config.agenda_capacity)
        config.save(update_fields=["agenda_hours", "agenda_capacity"])
        audit(request.user, "Horario semanal y cupos de atención actualizados", config)
    return Response({"hours": config.agenda_hours, "capacity": config.agenda_capacity})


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
            reserved = AppointmentReservation.objects.filter(day=day, inquiry__status__in=ACTIVE)
            if slot:
                reserved = reserved.filter(slot=slot)
            if reserved.exists():
                raise AgendaConflict("Reagenda o cancela primero las atenciones confirmadas de ese horario.")
        block, _ = AgendaBlock.objects.update_or_create(day=day, slot=slot, defaults={"active": active})
        audit(request.user, "Bloqueo de agenda" if active else "Liberación de bloqueo de agenda", block)
    return Response({"day": day, "slot": slot, "active": active})
