from django.urls import path
from . import views

urlpatterns = [
    path("", views.home_test, name="home_test"),

    path("accounts/register/", views.register_view, name="register"),
    path("accounts/login/", views.CareLoginView.as_view(), name="login"),
    path("accounts/logout/", views.CareLogoutView.as_view(), name="logout"),
    path("account/delete/", views.account_delete_view, name="account_delete"),

    path("profile/", views.profile_view, name="profile"),
    path("profile/edit/", views.profile_update_view, name="profile_edit"),

    path("directory/", views.directory_search_view, name="directory_search"),

    path("members/<int:user_id>/", views.member_detail_view, name="member_detail"),

    path("jobs/", views.job_list_view, name="job_list"),
    path("jobs/new/", views.job_create_view, name="job_create"),
    path("jobs/<int:job_id>/", views.job_detail_view, name="job_detail"),
    path("jobs/<int:job_id>/delete/", views.job_delete_view, name="job_delete"),
    path("jobs/<int:job_id>/close/", views.job_close_view, name="job_close"),

    path("applications/<int:application_id>/<str:decision>/", views.application_decision_view, name="application_decision"),

    path("sitters/", views.sitter_list_view, name="sitter_list"),
    path("sitters/<int:sitter_id>/", views.sitter_detail_view, name="sitter_detail"),

    path("requests/", views.care_request_list_view, name="care_request_list"),
    path("requests/new/<int:sitter_id>/", views.care_request_create_view, name="care_request_create"),
    path("requests/<int:request_id>/<str:action>/", views.care_request_update_view, name="care_request_update"),
]