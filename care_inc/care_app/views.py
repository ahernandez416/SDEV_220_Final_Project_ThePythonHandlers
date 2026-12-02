from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView, LogoutView
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from .forms import CareUserRegistrationForm, ProfileUpdateForm
from .models import BabysitterProfile, JobListing, ParentProfile, UserProfile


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

def home_test(request):
    return render(request, "care_app/home.html")
