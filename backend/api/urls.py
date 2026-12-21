from core.auth_views import DocumentedTokenObtainPairView, DocumentedTokenRefreshView
from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularRedocView

urlpatterns = [
    # Admin
    path("admin/", admin.site.urls),
    # Authentication
    path("auth/login/", DocumentedTokenObtainPairView.as_view(), name="auth_login"),
    path("auth/refresh/", DocumentedTokenRefreshView.as_view(), name="auth_refresh"),
    # API Documentation
    path("docs/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("docs/", SpectacularRedocView.as_view(url_name="schema"), name="redoc"),
    # Agent endpoints
    path("agent/", include("agent.urls")),
    # Content endpoints
    path("", include("core.urls")),
]
