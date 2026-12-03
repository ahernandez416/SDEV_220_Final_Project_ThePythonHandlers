from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView, LogoutView
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from .forms import CareUserRegistrationForm, ProfileUpdateForm
from .models import BabysitterProfile, JobListing, ParentProfile, UserProfile
from decimal import Decimal, InvalidOperation
from django.db.models import Q


class CareLoginView(LoginView):
    template_name = "care_app/login.html"
    redirect_authenticated_user = True

    def form_valid(self, form):
        messages.success(self.request, f"Welcome back, {form.get_user().username}!")
        return super().form_valid(form)


class CareLogoutView(LogoutView):
    next_page = reverse_lazy("login")

    def dispatch(self, request, *args, **kwargs):
        if request.method == "POST":
            messages.info(request, "You have been logged out.")
        return super().dispatch(request, *args, **kwargs)


def register_view(request):
    if request.user.is_authenticated:
        return redirect("profile")

    if request.method == "POST":
        form = CareUserRegistrationForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            role_label = user.profile.get_role_display()
            messages.success(
                request,
                f"Account created for {user.username} ({role_label}).",
            )
            return redirect("profile")
    else:
        form = CareUserRegistrationForm()

    return render(request, "care_app/register.html", {"form": form})

@login_required
def profile_view(request):
    profile = getattr(request.user, "profile", None)
    parent_profile = ParentProfile.objects.filter(profile=profile).first() if profile else None
    sitter_profile = (
        BabysitterProfile.objects.filter(profile=profile).first() if profile else None
    )

    context = {
        "profile": profile,
        "parent_profile": parent_profile,
        "sitter_profile": sitter_profile,
        "suggested_sitters": (
            parent_profile.get_suggested_sitters() if parent_profile else []
        ),
        "open_listings": (
            JobListing.objects.filter(status="OPEN").order_by("care_date")
            if sitter_profile
            else []
        ),
    }
    return render(request, "care_app/profile.html", context)

@login_required
def profile_update_view(request):
    profile = get_object_or_404(UserProfile, user=request.user)
    parent_profile = ParentProfile.objects.filter(profile=profile).first()
    sitter_profile = BabysitterProfile.objects.filter(profile=profile).first()

    if request.method == "POST":
        form = ProfileUpdateForm(request.POST, user=request.user, profile=profile)
        if form.is_valid():
            form.save()
            messages.success(request, "Your profile has been updated.")
            return redirect("profile")
    else:
        form = ProfileUpdateForm(user=request.user, profile=profile)

    return render(
        request,
        "care_app/profile_edit.html",
        {
            "form": form,
            "profile": profile,
            "parent_profile": parent_profile,
            "sitter_profile": sitter_profile,
        },
    )

@login_required
def account_delete_view(request):
    profile = UserProfile.objects.filter(user=request.user).first()
    parent_profile = ParentProfile.objects.filter(profile=profile).first() if profile else None
    sitter_profile = BabysitterProfile.objects.filter(profile=profile).first() if profile else None

    if request.method == "POST":
        confirmed = request.POST.get("confirm_delete") == "on"
        if not confirmed:
            messages.error(
                request,
                "Please check the confirmation box to permanently delete your account.",
            )
            return render(
                request,
                "care_app/account_delete_confirm.html",
                {
                    "profile": profile,
                    "parent_profile": parent_profile,
                    "sitter_profile": sitter_profile,
                },
            )

        user = request.user
        username = user.username
        logout(request)
        user.delete()
        messages.info(request, f"Account '{username}' has been permanently deleted.")
        return redirect("register")

    return render(
        request,
        "care_app/account_delete_confirm.html",
        {
            "profile": profile,
            "parent_profile": parent_profile,
            "sitter_profile": sitter_profile,
        },
    )

@login_required
def directory_search_view(request):
    current_profile = UserProfile.objects.filter(user=request.user).first()
    default_role = ""
    if current_profile:
        default_role = (
            "BABYSITTER" if current_profile.role == "PARENT" else "PARENT"
        )

    query = request.GET.get("q", "").strip()
    role = request.GET.get("role", default_role).strip().upper()
    location = request.GET.get("location", "").strip()
    max_rate_raw = request.GET.get("max_rate", "").strip()
    min_children_raw = request.GET.get("min_children", "").strip()
    available_only = request.GET.get("available_only") == "on"

    profiles = (
        UserProfile.objects.select_related("user")
        .exclude(user=request.user)
        .order_by("user__username")
    )

    if role in {"PARENT", "BABYSITTER"}:
        profiles = profiles.filter(role=role)
    else:
        role = ""

    if query:
        profiles = profiles.filter(
            Q(user__username__icontains=query)
            | Q(user__first_name__icontains=query)
            | Q(user__last_name__icontains=query)
            | Q(bio__icontains=query)
            | Q(babysitter_profile__qualifications_csv__icontains=query)
            | Q(babysitter_profile__availability_json__icontains=query)
            | Q(parent_profile__preferred_qualifications__icontains=query)
            | Q(parent_profile__care_notes__icontains=query)
        )

    if location:
        profiles = profiles.filter(
            Q(city__icontains=location)
            | Q(state__icontains=location)
            | Q(postal_code__icontains=location)
        )

    filter_warning = None
    if max_rate_raw:
        try:
            max_rate = Decimal(max_rate_raw)
            profiles = profiles.filter(
                role="BABYSITTER", babysitter_profile__hourly_rate__lte=max_rate
            )
        except InvalidOperation:
            filter_warning = "Enter a valid number for maximum hourly rate."

    if min_children_raw:
        try:
            min_children = int(min_children_raw)
            profiles = profiles.filter(
                role="PARENT", parent_profile__children_count__gte=min_children
            )
        except ValueError:
            filter_warning = "Enter a whole number for minimum children."

    if available_only:
        profiles = profiles.filter(
            role="BABYSITTER", babysitter_profile__is_available=True
        )

    results = list(profiles.distinct())
    has_active_filters = any(
        [query, role, location, max_rate_raw, min_children_raw, available_only]
    )

    has_active_filters = any(
        [query, location, max_rate_raw, min_children_raw, available_only]
    ) or ("role" in request.GET and request.GET.get("role", "").strip() != "")

    if not has_active_filters:
        results = []

    context = {
        "results": results,
        "query": query,
        "role": role,
        "location": location,
        "max_rate": max_rate_raw,
        "min_children": min_children_raw,
        "available_only": available_only,
        "has_active_filters": has_active_filters,
        "filter_warning": filter_warning,
    }
    return render(request, "care_app/directory_search.html", context)

def home_test(request):
    return render(request, "care_app/home.html")
