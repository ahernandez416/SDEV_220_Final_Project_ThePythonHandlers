from django.urls import path
from . import views

urlpatterns = [
    path("", views.home_test, name="home_test"),
    path("accounts/register/", views.register_view, name="register"),
    path("accounts/login/", views.CareLoginView.as_view(), name="login"),
    path("accounts/logout/", views.CareLogoutView.as_view(), name="logout"),
    path("profile/", views.profile_view, name="profile"),
]