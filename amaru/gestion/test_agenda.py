from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from uuid import uuid4

from django.contrib.auth.models import Permission, User
from django.core.cache import cache
from django.db import connections
from django.test import Client, TestCase, TransactionTestCase, skipUnlessDBFeature
from unittest.mock import patch
from django.utils import timezone

from .models import AgendaBlock, Agreement, AppointmentReservation, Audit, Client as Customer, Inquiry, SiteConfiguration


class AgendaTests(TestCase):
    def setUp(self):
        cache.clear()
        self.day = timezone.localdate() + timedelta(days=1)
        self.worker = User.objects.create_user("agenda_worker")
        permissions = ["view_agendablock", "add_agendablock", "change_agendablock", "view_inquiry", "change_inquiry"]
        self.worker.user_permissions.add(*Permission.objects.filter(codename__in=permissions))

    def book(self, **fields):
        data = {
            "kind": "agenda", "day": self.day.isoformat(), "slot": "10:00",
            "name": "Persona ficticia", "phone": "+56900000000", "service": "Orientación",
            "reason": "Solicitud ficticia de agenda", "contact_authorized": True, "idempotency_key": str(uuid4()),
        }
        return self.client.post("/api/public-attention/", {**data, **fields}, content_type="application/json")

    def block(self, slot=None, active=True):
        data = {"day": self.day.isoformat(), "active": active}
        if slot:
            data["slot"] = slot
        return self.client.post("/api/agenda/blocks/", data, content_type="application/json")

    def slots(self):
        response = self.client.get("/api/agenda/")
        self.assertEqual(response.status_code, 200)
        return next((row["slots"] for row in response.json()["days"] if row["day"] == self.day.isoformat()), [])

    def test_block_authorization_and_release(self):
        self.assertEqual(self.block("10:00").status_code, 403)
        self.client.force_login(self.worker)
        self.assertEqual(self.block("10:00").status_code, 200)
        self.assertNotIn("10:00", self.slots())
        self.assertEqual(self.book().status_code, 409)
        self.assertFalse(Inquiry.objects.exists())
        self.assertEqual(self.block("10:00", False).status_code, 200)
        self.assertIn("10:00", self.slots())
        self.assertFalse(AgendaBlock.objects.get().active)

    def test_day_closure_and_weekly_hours(self):
        SiteConfiguration.objects.update_or_create(pk=1, defaults={"agenda_hours": {str(self.day.weekday()): ["10:00"]}})
        self.assertEqual(self.slots(), ["10:00"])
        self.client.force_login(self.worker)
        self.assertEqual(self.block().status_code, 200)
        self.assertEqual(self.slots(), [])
        self.assertEqual(self.book().status_code, 409)

    def test_public_calendar_includes_occupied_and_blocked_hours_without_reservation_details(self):
        SiteConfiguration.objects.update_or_create(
            pk=1, defaults={"agenda_hours": {str(self.day.weekday()): ["10:00", "11:00", "12:00"]}}
        )
        self.assertEqual(self.book().status_code, 201)
        self.client.force_login(self.worker)
        self.assertEqual(self.block("11:00").status_code, 200)
        self.client.logout()

        response = self.client.get("/api/agenda/")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data["calendar"]), 30)
        date = self.day.isoformat()
        self.assertEqual(next(row for row in data["calendar"] if row["day"] == date), {
            "day": date,
            "slots": [
                {"time": "10:00", "status": "occupied"},
                {"time": "11:00", "status": "blocked"},
                {"time": "12:00", "status": "available"},
            ],
        })
        self.assertEqual(next(row["slots"] for row in data["days"] if row["day"] == date), ["12:00"])
        self.assertNotContains(response, "Persona ficticia")

    def test_cancel_preserves_history_and_releases_slot(self):
        self.assertEqual(self.book().status_code, 201)
        self.assertNotIn("10:00", self.slots())
        self.client.force_login(self.worker)
        self.assertEqual(self.block().status_code, 409)
        inquiry = Inquiry.objects.get()
        response = self.client.patch(f"/api/inquiries/{inquiry.pk}/", {"status": "Cancelada"}, content_type="application/json")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(AppointmentReservation.objects.exists())
        inquiry.refresh_from_db()
        self.assertEqual(inquiry.status, "Cancelada")
        self.assertIn("10:00", self.slots())
        self.assertEqual(self.block().status_code, 200)
        response = self.client.patch(f"/api/inquiries/{inquiry.pk}/", {"status": "Nueva"}, content_type="application/json")
        self.assertEqual(response.status_code, 409)

    def test_confirmation_and_retry_are_private_and_immediate(self):
        key = str(uuid4())
        response = self.book(idempotency_key=key, registration_rut="12.345.678-5")
        self.assertEqual(response.status_code, 201, response.content)
        row = Inquiry.objects.get()
        self.assertEqual(response.json()["appointment"], {
            "name": "Persona ficticia", "service": "Orientación", "day": self.day.isoformat(),
            "slot": "10:00", "code": row.public_reference, "status": "Confirmada",
        })
        self.assertEqual(response["Cache-Control"], "no-store")
        self.assertEqual((row.status, row.registration_rut, row.appointment_mode, row.client_id),
                         ("Confirmada", "12345678-5", "particular", None))
        self.assertEqual(self.book(idempotency_key=key, registration_rut=row.registration_rut).status_code, 200)
        self.client.force_login(User.objects.create_user("other_booking_account"))
        self.assertEqual(self.book(idempotency_key=key, registration_rut=row.registration_rut).status_code, 409)
        self.assertEqual(AppointmentReservation.objects.count(), 1)

    def test_capacity_and_duplicate_by_normalized_rut(self):
        self.client.force_login(self.worker)
        hours = self.client.get("/api/agenda/hours/").json()["hours"]
        response = self.client.patch("/api/agenda/hours/", {"hours": hours, "capacity": 2}, content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content)
        self.client.logout()
        self.assertEqual(self.book(registration_rut="12.345.678-5").status_code, 201)
        self.assertIn("10:00", self.slots())
        duplicate = self.book(registration_rut="12345678-5", phone="+56900000001")
        self.assertContains(duplicate, "Ya tienes una atención registrada", status_code=409)
        self.assertEqual(self.book(phone="+56900000002").status_code, 201)
        self.assertNotIn("10:00", self.slots())
        self.assertEqual(self.book(phone="+56900000003").status_code, 409)
        self.assertEqual(set(AppointmentReservation.objects.values_list("seat", flat=True)), {1, 2})

    def test_contact_and_affiliation_are_independent(self):
        user = User.objects.create_user("worker_with_agreement")
        agreement = Agreement.objects.create(name="Convenio agendamiento ficticio")
        person = Customer.objects.create(user=user, name="Colaborador ficticio", rut="12345678-5", agreement=agreement, category="convenio")
        self.client.force_login(user)
        self.assertEqual(self.book(kind="contacto").status_code, 201)
        self.assertFalse(AppointmentReservation.objects.exists())
        contact = Inquiry.objects.get()
        self.assertEqual((contact.kind, contact.status, contact.day, contact.slot), ("contacto", "Nueva", None, None))
        self.assertEqual(self.book(slot="09:00").status_code, 201)
        first = Inquiry.objects.get(slot="09:00")
        self.assertEqual((first.client_id, first.appointment_mode, first.agreement_id), (person.pk, "particular", None))

        Inquiry.objects.create(kind="registro", idempotency_key=uuid4(), client=person, agreement=agreement,
                               registration_rut=person.rut, verification_state="aprobada", agreement_role="titular")
        self.assertEqual(self.book().status_code, 201)
        booking = Inquiry.objects.get(slot="10:00")
        self.assertEqual((booking.client_id, booking.appointment_mode, booking.agreement_id, booking.verification_state),
                         (person.pk, "convenio", agreement.pk, ""))
        self.assertEqual(self.client.get("/api/inquiries/?scope=agenda").status_code, 403)

    def test_past_times_and_outside_booking_window_are_unavailable(self):
        with patch("gestion.agenda.timezone.localtime", return_value=timezone.localtime().replace(hour=12)):
            self.assertEqual(self.book(day=timezone.localdate().isoformat()).status_code, 409)
        self.assertEqual(self.book(day=(self.day + timedelta(days=30)).isoformat()).status_code, 409)
        self.assertFalse(Inquiry.objects.exists())

    def test_staff_reschedule_cancel_and_audit_without_changing_owner(self):
        owner = User.objects.create_user("appointment_owner")
        self.client.force_login(owner)
        self.assertEqual(self.book().status_code, 201)
        inquiry = Inquiry.objects.get()
        self.client.force_login(self.worker)
        route = f"/api/inquiries/{inquiry.pk}/"
        self.assertEqual(self.block("11:00").status_code, 200)
        move = {"day": self.day.isoformat(), "slot": "11:00"}
        self.assertEqual(self.client.patch(route, move, content_type="application/json").status_code, 409)
        self.assertNotIn("10:00", self.slots())
        move["slot"] = "15:00"
        updated = self.client.patch(route, move, content_type="application/json")
        self.assertEqual(updated.status_code, 200, updated.content)
        self.assertEqual(updated.json()["status"], "Reagendada")
        inquiry.refresh_from_db()
        self.assertEqual(inquiry.actor_id, owner.pk)
        self.assertIn("10:00", self.slots())
        self.assertNotIn("15:00", self.slots())
        listing = self.client.get(f"/api/inquiries/?scope=agenda&day={self.day.isoformat()}").json()
        self.assertEqual(listing["count"], 1)
        self.assertEqual(listing["results"][0]["public_reference"], inquiry.public_reference)
        self.assertEqual(self.client.get("/api/inquiries/?scope=requests").json()["count"], 0)
        self.assertEqual(self.client.patch(route, {"status": "Cancelada"}, content_type="application/json").status_code, 200)
        self.assertIn("15:00", self.slots())
        edits = Audit.objects.filter(record_id=inquiry.pk, model="inquiry", actor=self.worker)
        self.assertEqual(edits.count(), 2)
        self.assertTrue(edits.filter(action__contains="10:00 →").exists())


class AgendaConcurrencyTests(TransactionTestCase):
    @skipUnlessDBFeature("has_select_for_update")
    def test_booking_and_block_cannot_both_win(self):
        cache.clear()
        SiteConfiguration.objects.get_or_create(pk=1)
        worker = User.objects.create_user("agenda_race_worker")
        worker.user_permissions.add(*Permission.objects.filter(codename__in=["add_agendablock", "change_agendablock"]))
        day = (timezone.localdate() + timedelta(days=1)).isoformat()
        barrier = Barrier(2, timeout=10)

        def submit(block):
            try:
                client = Client()
                if block:
                    client.force_login(worker)
                barrier.wait()
                if block:
                    return client.post("/api/agenda/blocks/", {"day": day, "slot": "10:00"}, content_type="application/json").status_code
                data = {"kind": "agenda", "day": day, "slot": "10:00", "name": "Carrera ficticia",
                        "phone": "+56900000000", "service": "Orientación", "reason": "Prueba concurrente",
                        "contact_authorized": True, "idempotency_key": str(uuid4())}
                return client.post("/api/inquiries/", data, content_type="application/json").status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as workers:
            statuses = set(workers.map(submit, [True, False]))
        self.assertIn(statuses, [{200, 409}, {201, 409}])
        self.assertEqual(AgendaBlock.objects.filter(active=True).count() + AppointmentReservation.objects.count(), 1)

    @skipUnlessDBFeature("has_select_for_update")
    def test_two_customers_compete_for_the_last_seat(self):
        cache.clear()
        SiteConfiguration.objects.get_or_create(pk=1)
        day = (timezone.localdate() + timedelta(days=1)).isoformat()
        barrier = Barrier(2, timeout=10)

        def reserve(index):
            try:
                client = Client()
                data = {"kind": "agenda", "day": day, "slot": "10:00", "name": f"Cliente ficticio {index}",
                        "phone": f"+5690000000{index}", "service": "Orientación",
                        "reason": "Prueba simultánea", "contact_authorized": True, "idempotency_key": str(uuid4())}
                barrier.wait()
                return client.post("/api/public-attention/", data, content_type="application/json").status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as workers:
            self.assertEqual(sorted(workers.map(reserve, (1, 2))), [201, 409])
        self.assertEqual(Inquiry.objects.get().status, "Confirmada")
        self.assertEqual(AppointmentReservation.objects.count(), 1)
