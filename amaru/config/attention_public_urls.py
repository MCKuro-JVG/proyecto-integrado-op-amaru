from django.urls import path
from gestion.frontend import interface,favicon
from gestion.health import health
from gestion import agenda, api, membership, session_context
from gestion.attention_public import demo_static
urlpatterns=[path('api/membership/status/',membership.status),path('api/products/<int:pk>/image/',api.Products.as_view({'get':'image'})),path('api/products/<int:pk>/',api.Products.as_view({'get':'retrieve'})),path('api/agenda/',agenda.availability),path('healthz/',health),path('',interface),path('app/',interface),path('app/<str:page>',interface),path('api/session/',api.session),path('api/inquiries/',api.Inquiries.as_view({'post':'create'})),path('api/products/',api.Products.as_view({'get':'list'})),path('favicon.ico',favicon),path('static/<path:path>',demo_static)]
urlpatterns += [path('api/public-attention/', api.public_attention), path('api/session-context/', session_context.probe)]
