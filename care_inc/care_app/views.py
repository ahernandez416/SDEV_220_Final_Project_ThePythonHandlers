from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView, LogoutView
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from .forms import CareUserRegistrationForm, ProfileUpdateForm, JobApplicationForm, JobListingForm, CareRequestForm
from .models import BabysitterProfile, JobListing, ParentProfile, UserProfile, JobApplication, CareRequest
from decimal import Decimal, InvalidOperation
from django.db.models import Q
from django.db import IntegrityError
from django.views.decorators.http import require_POST
from django.contrib.auth.models import User
import calendar
from datetime import date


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
    parent_profile = (
        ParentProfile.objects.filter(profile=profile).first() if profile else None
    )
    sitter_profile = (
        BabysitterProfile.objects.filter(profile=profile).first() if profile else None
    )

    year, month = _parse_year_month(request)
    sitter_calendar = (
        _build_sitter_calendar_context(sitter_profile, year, month)
        if sitter_profile
        else None
    )

    context = {
        "profile": profile,
        "parent_profile": parent_profile,
        "sitter_profile": sitter_profile,
        "sitter_calendar": sitter_calendar,
        "qualifications": (
            sitter_profile.get_qualifications_list() if sitter_profile else []
        ),
        "preferred_qualifications": (
            parent_profile.get_preferred_qualifications_list()
            if parent_profile
            else []
        ),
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

def _get_user_role_profiles(user):
    profile = UserProfile.objects.filter(user=user).first()
    parent_profile = (
        ParentProfile.objects.filter(profile=profile).first() if profile else None
    )
    sitter_profile = (
        BabysitterProfile.objects.filter(profile=profile).first() if profile else None
    )
    return profile, parent_profile, sitter_profile

def _parse_year_month(request):
    try:
        year = int(request.GET.get("year")) if request.GET.get("year") else None
        month = int(request.GET.get("month")) if request.GET.get("month") else None
    except ValueError:
        year, month = None, None
    return year, month

@login_required
def job_list_view(request):
    profile, parent_profile, sitter_profile = _get_user_role_profiles(request.user)
    status_filter = request.GET.get("status", "OPEN").strip().upper()
    mine_only = request.GET.get("mine") == "1"

    listings = JobListing.objects.select_related(
        "parent", "parent__profile", "parent__profile__user"
    ).order_by("-created_at")

    if status_filter in {"OPEN", "FILLED", "CLOSED"}:
        listings = listings.filter(status=status_filter)
    else:
        status_filter = ""

    if mine_only and parent_profile:
        listings = listings.filter(parent=parent_profile)

    return render(
        request,
        "care_app/job_list.html",
        {
            "listings": listings,
            "profile": profile,
            "parent_profile": parent_profile,
            "sitter_profile": sitter_profile,
            "status_filter": status_filter,
            "mine_only": mine_only,
        },
    )

@login_required
def job_create_view(request):
    profile, parent_profile, _ = _get_user_role_profiles(request.user)
    if not parent_profile:
        messages.error(request, "Only parent accounts can post job listings.")
        return redirect("job_list")

    if request.method == "POST":
        form = JobListingForm(request.POST)
        if form.is_valid():
            parent_profile.create_job_listing(
                title=form.cleaned_data["title"].strip(),
                description=form.cleaned_data["description"].strip(),
                care_date=form.cleaned_data["care_date"],
                start_time=form.cleaned_data["start_time"],
                end_time=form.cleaned_data["end_time"],
                required_skills=form.cleaned_data["required_skills_csv"].strip(),
            )
            messages.success(request, "Job listing published.")
            return redirect("job_list")
    else:
        form = JobListingForm()

    return render(
        request,
        "care_app/job_form.html",
        {"form": form, "profile": profile, "parent_profile": parent_profile},
    )

@login_required
def job_detail_view(request, job_id):
    profile, parent_profile, sitter_profile = _get_user_role_profiles(request.user)
    listing = get_object_or_404(
        JobListing.objects.select_related(
            "parent", "parent__profile", "parent__profile__user"
        ),
        pk=job_id,
    )

    is_owner = bool(parent_profile and listing.parent_id == parent_profile.id)
    existing_application = None
    if sitter_profile:
        existing_application = JobApplication.objects.filter(
            listing=listing, sitter=sitter_profile
        ).first()

    if request.method == "POST":
        if not sitter_profile:
            messages.error(request, "Only babysitter accounts can apply to listings.")
            return redirect("job_detail", job_id=listing.pk)

        form = JobApplicationForm(request.POST)
        if form.is_valid():
            try:
                sitter_profile.apply_to_listing(
                    listing=listing,
                    cover_note=form.cleaned_data["cover_note"].strip(),
                )
            except IntegrityError:
                messages.error(
                    request, "You have already submitted an application for this job."
                )
            except ValueError as exc:
                messages.error(request, str(exc))
            else:
                messages.success(request, "Your application has been submitted.")
            return redirect("job_detail", job_id=listing.pk)
    else:
        form = JobApplicationForm()

    applications = (
        listing.applications.select_related(
            "sitter", "sitter__profile", "sitter__profile__user"
        ).order_by("-submitted_at")
        if is_owner
        else None
    )

    return render(
        request,
        "care_app/job_detail.html",
        {
            "listing": listing,
            "profile": profile,
            "parent_profile": parent_profile,
            "sitter_profile": sitter_profile,
            "is_owner": is_owner,
            "existing_application": existing_application,
            "form": form,
            "applications": applications,
            "required_skills": listing.get_required_skills_list(),
        },
    )

@login_required
@require_POST
def job_close_view(request, job_id):
    _, parent_profile, _ = _get_user_role_profiles(request.user)
    listing = get_object_or_404(JobListing, pk=job_id)
    if not parent_profile or listing.parent_id != parent_profile.id:
        messages.error(request, "You can only close your own job listings.")
        return redirect("job_detail", job_id=listing.pk)

    listing.close_listing()
    messages.info(request, f"Listing '{listing.title}' is now closed.")
    return redirect("job_detail", job_id=listing.pk)

@login_required
@require_POST
def application_decision_view(request, application_id, decision):
    _, parent_profile, _ = _get_user_role_profiles(request.user)
    application = get_object_or_404(
        JobApplication.objects.select_related("listing", "listing__parent"),
        pk=application_id,
    )
    if not parent_profile or application.listing.parent_id != parent_profile.id:
        messages.error(request, "You are not authorized to update this application.")
        return redirect("job_list")

    action = decision.lower()
    if action == "accept":
        application.accept()
        messages.success(
            request,
            f"Accepted {application.sitter.profile.user.username} and marked the job as filled.",
        )
    elif action == "decline":
        application.decline()
        messages.info(
            request,
            f"Declined {application.sitter.profile.user.username}'s application.",
        )
    else:
        messages.error(request, "Invalid application action.")

    return redirect("job_detail", job_id=application.listing.pk)

@login_required
def sitter_list_view(request):
    profile, parent_profile, sitter_profile = _get_user_role_profiles(request.user)
    available_only = request.GET.get("available_only") == "on"

    sitters = (
        BabysitterProfile.objects.select_related("profile", "profile__user")
        .exclude(profile__user=request.user)
        .order_by("-is_available", "hourly_rate", "profile__user__username")
    )

    if available_only:
        sitters = sitters.filter(is_available=True)

    return render(
        request,
        "care_app/sitter_list.html",
        {
            "sitters": sitters,
            "profile": profile,
            "parent_profile": parent_profile,
            "sitter_profile": sitter_profile,
            "available_only": available_only,
        },
    )

@login_required
def sitter_detail_view(request, sitter_id):
    profile, parent_profile, sitter_profile = _get_user_role_profiles(request.user)
    sitter = get_object_or_404(
        BabysitterProfile.objects.select_related("profile", "profile__user"),
        pk=sitter_id,
    )

    return render(
        request,
        "care_app/sitter_detail.html",
        {
            "sitter": sitter,
            "profile": profile,
            "parent_profile": parent_profile,
            "sitter_profile": sitter_profile,
            "qualifications": sitter.get_qualifications_list(),
            "availability_map": sitter.get_availability_map(),
        },
    )

@login_required
def care_request_list_view(request):
    profile, parent_profile, sitter_profile = _get_user_role_profiles(request.user)

    sent_requests = (
        CareRequest.objects.select_related(
            "sitter", "sitter__profile", "sitter__profile__user"
        )
        .filter(parent=parent_profile)
        .order_by("-created_at")
        if parent_profile
        else CareRequest.objects.none()
    )

    received_requests = (
        CareRequest.objects.select_related(
            "parent", "parent__profile", "parent__profile__user"
        )
        .filter(sitter=sitter_profile)
        .order_by("-created_at")
        if sitter_profile
        else CareRequest.objects.none()
    )

    available_sitters = (
        BabysitterProfile.objects.select_related("profile", "profile__user")
        .filter(is_available=True)
        .exclude(profile__user=request.user)
        .order_by("profile__user__username")
        if parent_profile
        else BabysitterProfile.objects.none()
    )

    year, month = _parse_year_month(request)
    selected_sitter = None
    sitter_calendar = None
    if parent_profile and available_sitters.exists():
        selected_id = request.GET.get("sitter")
        if selected_id and selected_id.isdigit():
            selected_sitter = available_sitters.filter(pk=int(selected_id)).first()
        if not selected_sitter:
            selected_sitter = available_sitters.first()
        if selected_sitter:
            sitter_calendar = _build_sitter_calendar_context(
                selected_sitter, year, month
            )

    return render(
        request,
        "care_app/care_request_list.html",
        {
            "profile": profile,
            "parent_profile": parent_profile,
            "sitter_profile": sitter_profile,
            "sent_requests": sent_requests,
            "received_requests": received_requests,
            "available_sitters": available_sitters,
            "selected_sitter": selected_sitter,
            "sitter_calendar": sitter_calendar,
        },
    )

@login_required
def care_request_create_view(request, sitter_id):
    profile, parent_profile, _ = _get_user_role_profiles(request.user)
    if not parent_profile:
        messages.error(request, "Only parent accounts can send care requests.")
        return redirect("care_request_list")

    sitter = get_object_or_404(
        BabysitterProfile.objects.select_related("profile", "profile__user"),
        pk=sitter_id,
    )
    approved_bookings = CareRequest.objects.filter(
        sitter=sitter, status="APPROVED"
    ).order_by("care_date", "start_time")

    availability_check = None

    if request.method == "POST":
        form = CareRequestForm(request.POST)
        if form.is_valid():
            care_date = form.cleaned_data["care_date"]
            start_time = form.cleaned_data["start_time"]
            end_time = form.cleaned_data["end_time"]
            is_ok, reason = sitter.explain_availability(care_date, start_time, end_time)
            availability_check = {"is_ok": is_ok, "reason": reason}

            if request.POST.get("check_only") == "1":
                if is_ok:
                    messages.success(request, f"Availability Check Passed: {reason}")
                else:
                    messages.error(request, f"Availability Conflict: {reason}")
            else:
                try:
                    parent_profile.request_babysitter(
                        sitter=sitter,
                        care_date=care_date,
                        start_time=start_time,
                        end_time=end_time,
                        notes=form.cleaned_data["notes"].strip(),
                    )
                except ValueError as exc:
                    messages.error(request, f"Cannot send request: {exc}")
                else:
                    messages.success(
                        request,
                        f"Care request sent to {sitter.profile.user.username}. ({reason})",
                    )
                    return redirect("care_request_list")
    else:
        form = CareRequestForm()

    year, month = _parse_year_month(request)
    sitter_calendar = _build_sitter_calendar_context(sitter, year, month)

    return render(
        request,
        "care_app/care_request_form.html",
        {
            "form": form,
            "sitter": sitter,
            "profile": profile,
            "parent_profile": parent_profile,
            "availability_map": sitter.get_availability_map(),
            "approved_bookings": approved_bookings,
            "availability_check": availability_check,
            "sitter_calendar": sitter_calendar,
        },
    )

@login_required
@require_POST
def care_request_update_view(request, request_id, action):
    _, _, sitter_profile = _get_user_role_profiles(request.user)
    care_req = get_object_or_404(
        CareRequest.objects.select_related("sitter", "parent", "parent__profile__user"),
        pk=request_id,
    )

    if not sitter_profile or care_req.sitter_id != sitter_profile.id:
        messages.error(request, "Only the assigned babysitter can respond to this request.")
        return redirect("care_request_list")

    normalized = action.lower()
    if normalized == "approve":
        try:
            care_req.approve()
        except ValueError as exc:
            messages.error(request, str(exc))
        else:
            messages.success(
                request,
                f"Approved care request from {care_req.parent.profile.user.username} on {care_req.care_date}.",
            )
    elif normalized == "decline":
        care_req.decline()
        messages.info(
            request,
            f"Declined care request from {care_req.parent.profile.user.username}.",
        )
    else:
        messages.error(request, "Invalid care request action.")

    return redirect("care_request_list")

@login_required
def member_detail_view(request, user_id):
    profile, parent_profile, sitter_profile = _get_user_role_profiles(request.user)
    target_user = get_object_or_404(User, pk=user_id)
    target_profile = get_object_or_404(
        UserProfile.objects.select_related("user"), user=target_user
    )
    target_parent = (
        ParentProfile.objects.filter(profile=target_profile).first()
        if target_profile.role == "PARENT"
        else None
    )
    target_sitter = (
        BabysitterProfile.objects.filter(profile=target_profile).first()
        if target_profile.role == "BABYSITTER"
        else None
    )
    year, month = _parse_year_month(request)
    sitter_calendar = (
        _build_sitter_calendar_context(target_sitter, year, month)
        if target_sitter
        else None
    )
    qualifications = (
        target_sitter.get_qualifications_list() if target_sitter else []
    )
    preferred_qualifications = (
        target_parent.get_preferred_qualifications_list() if target_parent else []
    )
    availability_map = (
        target_sitter.get_availability_map() if target_sitter else {}
    )

    return render(
        request,
        "care_app/member_detail.html",
        {
            "profile": profile,
            "parent_profile": parent_profile,
            "sitter_profile": sitter_profile,
            "target_user": target_user,
            "target_profile": target_profile,
            "target_parent": target_parent,
            "target_sitter": target_sitter,
            "sitter_calendar": sitter_calendar,
            "qualifications": qualifications,
            "preferred_qualifications": preferred_qualifications,
            "availability_map": availability_map,
        },
    )

@login_required
@require_POST
def job_delete_view(request, job_id):
    _, parent_profile, _ = _get_user_role_profiles(request.user)
    listing = get_object_or_404(JobListing, pk=job_id)

    if not parent_profile or listing.parent_id != parent_profile.id:
        messages.error(request, "You can only delete your own job listings.")
        return redirect("job_detail", job_id=listing.pk)

    title = listing.title
    listing.delete()
    messages.info(request, f"Listing '{title}' has been deleted.")
    return redirect("job_list")

WEEKDAYS_ORDER = [
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
]

def _build_sitter_calendar_context(sitter: BabysitterProfile, year: int | None = None, month: int | None = None) -> dict:
    today = date.today()
    target_year = year or today.year
    target_month = month or today.month
    if target_month < 1 or target_month > 12:
        target_year, target_month = today.year, today.month

    availability_map = sitter.get_availability_map()
    has_custom_hours = bool(availability_map)

    # Weekly time-of-day rows (Monday -> Sunday)
    weekly_rows = []
    for day_name in WEEKDAYS_ORDER:
        window = availability_map.get(day_name)
        if not sitter.is_available:
            status_label = "Unavailable"
            hours_label = "Off"
        elif not has_custom_hours:
            status_label = "Available"
            hours_label = "Flexible / Open Hours"
        elif window and len(window) == 2:
            status_label = "Available"
            hours_label = f"{window[0]} – {window[1]}"
        else:
            status_label = "Off"
            hours_label = "Not Scheduled"

        weekly_rows.append(
            {
                "day": day_name,
                "status": status_label,
                "hours": hours_label,
            }
        )

    # Approved bookings for this month so booked days show clearly
    approved_dates = set(
        CareRequest.objects.filter(
            sitter=sitter,
            status="APPROVED",
            care_date__year=target_year,
            care_date__month=target_month,
        ).values_list("care_date", flat=True)
    )

    # Monthly calendar grid (Sunday-first weeks)
    cal = calendar.Calendar(firstweekday=6)
    month_weeks = []
    for week in cal.monthdatescalendar(target_year, target_month):
        week_cells = []
        for cell_date in week:
            in_month = cell_date.month == target_month
            weekday_name = cell_date.strftime("%A")
            window = availability_map.get(weekday_name)

            if not in_month:
                state = "outside"
                note = ""
            elif not sitter.is_available:
                state = "unavailable"
                note = "Unavailable"
            elif cell_date in approved_dates:
                state = "booked"
                note = "Booked"
            elif not has_custom_hours:
                state = "available"
                note = "Open"
            elif window and len(window) == 2:
                state = "available"
                note = f"{window[0]}–{window[1]}"
            else:
                state = "off"
                note = "Off"

            week_cells.append(
                {
                    "date": cell_date,
                    "day_num": cell_date.day,
                    "in_month": in_month,
                    "is_today": cell_date == today,
                    "state": state,
                    "note": note,
                }
            )
        month_weeks.append(week_cells)

    # Previous / Next month navigation values
    prev_month = 12 if target_month == 1 else target_month - 1
    prev_year = target_year - 1 if target_month == 1 else target_year
    next_month = 1 if target_month == 12 else target_month + 1
    next_year = target_year + 1 if target_month == 12 else target_year

    return {
        "calendar_sitter": sitter,
        "month_name": f"{calendar.month_name[target_month]} {target_year}",
        "target_year": target_year,
        "target_month": target_month,
        "prev_year": prev_year,
        "prev_month": prev_month,
        "next_year": next_year,
        "next_month": next_month,
        "weekly_rows": weekly_rows,
        "month_weeks": month_weeks,
    }

def home_test(request):
    return render(request, "care_app/home.html")
