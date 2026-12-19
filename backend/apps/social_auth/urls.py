from django.urls import path

from .views import CallbackView, ProvidersView, StartView

urlpatterns = [
    path("providers/", ProvidersView.as_view()),
    path("<str:provider>/start/", StartView.as_view()),
    path("<str:provider>/callback/", CallbackView.as_view()),
]
