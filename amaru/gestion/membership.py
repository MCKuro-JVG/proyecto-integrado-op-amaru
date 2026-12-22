"""Consulta con referencia privada y bandeja de representantes por organización."""
from django.db import transaction
from django.views.decorators.csrf import csrf_protect
from rest_framework import permissions, serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from .api import VerificationInput, review_membership
from .initial_rules import field_label
from .models import AgreementRepresentative, Inquiry


def verified_agreement(client, *, lock=False):
    if not client.active:
        return None
    from .unions import membership_for
    membership = membership_for(client, lock=lock)
    if membership:
        return membership.union.agreement
    agreement = client.agreement
    if agreement is None or not agreement.available or hasattr(agreement, 'union'):
        return None
    approval = client.inquiries.filter(agreement=agreement).exclude(verification_state='').order_by('-created_at', '-pk').first()
    if approval and approval.verification_state == 'aprobada' and (approval.agreement_role != 'carga' or agreement.allow_dependents):
        return agreement
    return None


def representative_for(user):
    return AgreementRepresentative.objects.select_related('agreement').filter(user=user, active=True).first()


class StatusInput(serializers.Serializer):
    reference = serializers.UUIDField(error_messages={'invalid': 'Ingresa la referencia privada completa.'})


@api_view(['POST'])
@permission_classes([permissions.AllowAny])
@csrf_protect
def status(request):
    from .attention import check_submission_rate
    check_submission_rate(request)
    form = StatusInput(data=request.data)
    form.is_valid(raise_exception=True)
    row = Inquiry.objects.exclude(verification_state='').filter(token=form.validated_data['reference']).first()
    if not row:
        return Response({'detail': 'No se encontró ninguna solicitud asociada a esta referencia.'}, status=404)
    response = Response({'state': row.verification_state, 'reviewed': row.verified_at.date() if row.verified_at else None})
    response['Cache-Control'] = 'no-store'
    return response


@api_view(['POST'])
@permission_classes([permissions.AllowAny])
@csrf_protect
def validate_code(request):
    from .attention import check_submission_rate

    check_submission_rate(request)
    row = valid_manual_agreement(request.data.get('code') if isinstance(request.data, dict) else None)
    if not row:
        return Response({'detail': 'Ingresa un código de convenio válido.'}, status=400)
    return Response({'organization': row.display_name, 'allow_dependents': row.allow_dependents}, headers={'Cache-Control': 'no-store'})


def valid_manual_agreement(code):
    from .models import Agreement
    if not isinstance(code, str) or not 1 <= len(code.strip()) <= 24:
        return None
    row = Agreement.objects.filter(code=code.strip().lower()).first()
    return row if row and row.code_available else None


@api_view(['GET'])
def queue(request):
    representative = representative_for(request.user)
    if representative is None or not representative.agreement.available or hasattr(representative.agreement, 'union'):
        raise PermissionDenied()
    rows = Inquiry.objects.filter(agreement=representative.agreement).exclude(verification_state='').order_by('-created_at', '-pk')[:100]
    return Response({'organization': representative.agreement.display_name, 'organization_id': representative.agreement_id, 'requests': [summary(row) for row in rows]})


def summary(row):
    from .unions import account_state
    return {'id': row.pk, 'name': field_label(row, 'name', row.name), 'rut': row.registration_rut, 'role': row.agreement_role,
            'state': row.verification_state, 'received': row.created_at.date(),
            'account_state': account_state(row.client),
            'can_invite': row.verification_state == 'aprobada' and bool(row.client_id) and not row.client.user_id and row.agreement.available,
            'agreement_id': row.agreement_id}


@api_view(['POST'])
def decide(request, pk):
    payload = VerificationInput(data={**request.data, 'method': 'responsable'})
    payload.is_valid(raise_exception=True)
    with transaction.atomic():
        representative = AgreementRepresentative.objects.select_for_update().filter(user=request.user, active=True).first()
        if representative is None:
            raise PermissionDenied()
        row = review_membership(request.user, pk, payload.validated_data, representative.agreement_id)
    return Response(summary(row))
