import json
from django.conf import settings
from django.db import models


class UserProfile(models.Model):
    ROLE_CHOICES = (
        ("PARENT", "Parent"),
        ("BABYSITTER", "Babysitter"),
    )

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="profile",
    )
    role = models.CharField(max_length=20, choices=ROLE_CHOICES)
    phone_number = models.CharField(max_length=20, blank=True)
    city = models.CharField(max_length=100)
    state = models.CharField(max_length=50)
    postal_code = models.CharField(max_length=15)
    bio = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def get_full_location(self) -> str:
        return f"{self.city}, {self.state} {self.postal_code}".strip()

    def update_contact_info(
        self,
        phone: str,
        city: str,
        state: str,
        postal_code: str,
        bio: str = "",
    ) -> None:
        self.phone_number = phone
        self.city = city
        self.state = state
        self.postal_code = postal_code
        self.bio = bio
        self.save()

    def __str__(self) -> str:
        return f"{self.user.username} ({self.get_role_display()})"


class ParentProfile(models.Model):
    profile = models.OneToOneField(
        UserProfile,
        on_delete=models.CASCADE,
        related_name="parent_profile",
    )
    children_count = models.PositiveIntegerField(default=1)
    care_notes = models.TextField(blank=True)
    preferred_qualifications = models.CharField(
        max_length=255,
        blank=True,
        help_text="Comma-separated skills (e.g., CPR, First Aid, Infant Care)",
    )

    def get_preferred_qualifications_list(self) -> list[str]:
        if not self.preferred_qualifications:
            return []
        return [
            item.strip()
            for item in self.preferred_qualifications.split(",")
            if item.strip()
        ]

    def get_suggested_sitters(self, sitter_queryset=None, max_rate=None, min_experience: int = 0, require_available: bool = True,) -> list[dict]:
        """
        Returns a ranked list of dictionaries matching sitters in the same
        postal code or city who meet rate, experience, and avaiability filters.
        """
        if sitter_queryset is None:
            sitter_queryset = BabysitterProfile.objects.select_related(
                "profile", "profile__user"
            )
            if require_available:
                sitter_queryset = sitter_queryset.filter(is_available=True)

        preferred_set = {q.lower() for q in self.get_preferred_qualifications_list()}
        suggestions: list[dict] = []

        for sitter in sitter_queryset:
            if require_available and not sitter.is_available:
                continue
            if max_rate is not None and float(sitter.hourly_rate) > float(max_rate):
                continue
            if int(sitter.years_experience) < int(min_experience):
                continue
            
            same_zip = (
                sitter.profile.postal_code.strip() == self.profile.postal_code.strip()
            )
            same_city = (
                sitter.profile.city.strip().lower() == self.profile.city.strip().lower()
            )
            if not (same_zip or same_city):
                continue

            sitter_skills = {q.lower() for q in sitter.get_qualifications_list()}
            matched_skills = sorted(preferred_set.intersection(sitter_skills))
            score = (2 if same_zip else 1) + len(matched_skills)

            suggestions.append(
                {
                    "sitter": sitter,
                    "match_score": score,
                    "matched_skills": matched_skills,
                    "location_match": "Postal Code" if same_zip else "City",
                }
            )

        suggestions.sort(key=lambda entry: entry["match_score"], reverse=True)
        return suggestions

    def create_job_listing(
        self,
        title: str,
        description: str,
        care_date,
        start_time,
        end_time,
        required_skills: str = "",
    ) -> "JobListing":
        return JobListing.objects.create(
            parent=self,
            title=title,
            description=description,
            location_zip=self.profile.postal_code,
            care_date=care_date,
            start_time=start_time,
            end_time=end_time,
            required_skills_csv=required_skills,
        )

    def request_babysitter(
        self,
        sitter: "BabysitterProfile",
        care_date,
        start_time,
        end_time,
        notes: str = "",
    ) -> "CareRequest":
        is_ok, reason = sitter.explain_availability(care_date, start_time, end_time)
        if not is_ok:
            raise ValueError(reason)

        return CareRequest.objects.create(
            parent=self,
            sitter=sitter,
            care_date=care_date,
            start_time=start_time,
            end_time=end_time,
            notes=notes,
        )

    def __str__(self) -> str:
        return f"Parent: {self.profile.user.username}"


class BabysitterProfile(models.Model):
    profile = models.OneToOneField(
        UserProfile,
        on_delete=models.CASCADE,
        related_name="babysitter_profile",
    )
    years_experience = models.PositiveIntegerField(default=0)
    hourly_rate = models.DecimalField(max_digits=6, decimal_places=2, default=15.00)
    qualifications_csv = models.CharField(
        max_length=255,
        blank=True,
        help_text="Comma-separated certifications/skills (e.g., CPR, First Aid, Tutoring)",
    )
    availability_json = models.TextField(
        default="{}",
        blank=True,
        help_text='JSON dictionary mapping weekday names to time windows, e.g. {"Monday": ["09:00", "17:00"]}',
    )
    is_available = models.BooleanField(default=True)

    def get_qualifications_list(self) -> list[str]:
        if not self.qualifications_csv:
            return []
        return [
            q.strip() for q in self.qualifications_csv.split(",") if q.strip()
        ]

    def get_availability_map(self) -> dict:
        if not self.availability_json:
            return {}
        try:
            data = json.loads(self.availability_json)
            return data if isinstance(data, dict) else {}
        except json.JSONDecodeError:
            return {}

    def is_available_for_slot(self, care_date, start_time, end_time) -> bool:
        if not self.is_available:
            return False

        availability = self.get_availability_map()
        if not availability:
            return True

        weekday = care_date.strftime("%A")
        window = availability.get(weekday)
        if not window or len(window) != 2:
            return False

        avail_start, avail_end = tuple(window)
        req_start = start_time.strftime("%H:%M")
        req_end = end_time.strftime("%H:%M")
        return avail_start <= req_start and req_end <= avail_end

    def apply_to_listing(
        self, listing: "JobListing", cover_note: str = ""
    ) -> "JobApplication":
        if listing.status != "OPEN":
            raise ValueError("Cannot apply to a closed job listing.")
        return JobApplication.objects.create(
            listing=listing,
            sitter=self,
            cover_note=cover_note,
        )

    def explain_availability(self, care_date, start_time, end_time) -> tuple[bool, str]:
        """
        Returns (is_available, human_readable_reason) so the UI and demo can
        show the exact step that passed or failed.
        """
        if not self.is_available:
            return False, f"{self.profile.user.username} is currently marked as Unavailable."

        availability = self.get_availability_map()
        weekday = care_date.strftime("%A")

        if availability:
            window = availability.get(weekday)
            if not window or len(window) != 2:
                return False, f"{self.profile.user.username} does not have hours listed for {weekday}."
            avail_start, avail_end = tuple(window)
            req_start = start_time.strftime("%H:%M")
            req_end = end_time.strftime("%H:%M")
            if not (avail_start <= req_start and req_end <= avail_end):
                return (
                    False,
                    f"Requested time ({req_start}–{req_end}) is outside {weekday} hours ({avail_start}–{avail_end}).",
                )

        overlapping = CareRequest.objects.filter(
            sitter=self,
            care_date=care_date,
            status="APPROVED",
            start_time__lt=end_time,
            end_time__gt=start_time,
        ).first()
        if overlapping:
            return (
                False,
                f"Conflicts with an already approved booking on {care_date} "
                f"({overlapping.start_time.strftime('%H:%M')}–{overlapping.end_time.strftime('%H:%M')}).",
            )

        schedule_note = (
            f"{weekday} window {availability[weekday][0]}–{availability[weekday][1]}"
            if availability and weekday in availability
            else "open/flexible schedule"
        )
        return True, f"Available on {care_date} ({schedule_note}, no conflicting bookings)."

    def __str__(self) -> str:
        return f"Babysitter: {self.profile.user.username}"


class JobListing(models.Model):
    STATUS_CHOICES = (
        ("OPEN", "Open"),
        ("FILLED", "Filled"),
        ("CLOSED", "Closed"),
    )

    parent = models.ForeignKey(
        ParentProfile,
        on_delete=models.CASCADE,
        related_name="job_listings",
    )
    title = models.CharField(max_length=150)
    description = models.TextField()
    location_zip = models.CharField(max_length=15)
    care_date = models.DateField()
    start_time = models.TimeField()
    end_time = models.TimeField()
    required_skills_csv = models.CharField(max_length=255, blank=True)
    status = models.CharField(max_length=15, choices=STATUS_CHOICES, default="OPEN")
    created_at = models.DateTimeField(auto_now_add=True)

    def get_required_skills_list(self) -> list[str]:
        if not self.required_skills_csv:
            return []
        return [
            s.strip() for s in self.required_skills_csv.split(",") if s.strip()
        ]

    def matches_sitter_location(self, sitter: BabysitterProfile) -> bool:
        return (
            self.location_zip.strip() == sitter.profile.postal_code.strip()
            or self.parent.profile.city.strip().lower()
            == sitter.profile.city.strip().lower()
        )

    def close_listing(self) -> None:
        self.status = "CLOSED"
        self.save()

    def __str__(self) -> str:
        return f"{self.title} ({self.care_date})"


class JobApplication(models.Model):
    STATUS_CHOICES = (
        ("PENDING", "Pending"),
        ("ACCEPTED", "Accepted"),
        ("DECLINED", "Declined"),
    )

    listing = models.ForeignKey(
        JobListing,
        on_delete=models.CASCADE,
        related_name="applications",
    )
    sitter = models.ForeignKey(
        BabysitterProfile,
        on_delete=models.CASCADE,
        related_name="applications",
    )
    cover_note = models.TextField(blank=True)
    status = models.CharField(max_length=15, choices=STATUS_CHOICES, default="PENDING")
    submitted_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("listing", "sitter")

    def accept(self) -> None:
        self.status = "ACCEPTED"
        self.save()
        self.listing.status = "FILLED"
        self.listing.save()

    def decline(self) -> None:
        self.status = "DECLINED"
        self.save()

    def __str__(self) -> str:
        return f"{self.sitter.profile.user.username} -> {self.listing.title}"


class CareRequest(models.Model):
    STATUS_CHOICES = (
        ("PENDING", "Pending"),
        ("APPROVED", "Approved"),
        ("DECLINED", "Declined"),
    )

    parent = models.ForeignKey(
        ParentProfile,
        on_delete=models.CASCADE,
        related_name="sent_requests",
    )
    sitter = models.ForeignKey(
        BabysitterProfile,
        on_delete=models.CASCADE,
        related_name="received_requests",
    )
    care_date = models.DateField()
    start_time = models.TimeField()
    end_time = models.TimeField()
    notes = models.TextField(blank=True)
    status = models.CharField(max_length=15, choices=STATUS_CHOICES, default="PENDING")
    created_at = models.DateTimeField(auto_now_add=True)

    def has_availability_conflict(self) -> bool:
        if not self.sitter.is_available_for_slot(
            self.care_date, self.start_time, self.end_time
        ):
            return True

        existing = CareRequest.objects.filter(
            sitter=self.sitter,
            care_date=self.care_date,
            status="APPROVED",
        ).exclude(pk=self.pk)

        for req in existing:
            if self.start_time < req.end_time and self.end_time > req.start_time:
                return True
        return False

    def approve(self) -> None:
        if self.has_availability_conflict():
            raise ValueError("Cannot approve request due to an availability conflict.")
        self.status = "APPROVED"
        self.save()

    def decline(self) -> None:
        self.status = "DECLINED"
        self.save()

    def __str__(self) -> str:
        return (
            f"Request: {self.parent.profile.user.username} -> "
            f"{self.sitter.profile.user.username} on {self.care_date}"
        )

