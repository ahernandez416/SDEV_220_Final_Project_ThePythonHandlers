import json
from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User
from .models import (
    BabysitterProfile,
    CareRequest,
    JobApplication,
    JobListing,
    ParentProfile,
    UserProfile,
)

DAYS_OF_WEEK = [
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
]


def _add_weekday_time_fields(form_obj):
    for day in DAYS_OF_WEEK:
        key = day.lower()
        form_obj.fields[f"{key}_start"] = forms.TimeField(
            required=False,
            widget=forms.TimeInput(attrs={"type": "time"}),
            label=f"{day} Start",
        )
        form_obj.fields[f"{key}_end"] = forms.TimeField(
            required=False,
            widget=forms.TimeInput(attrs={"type": "time"}),
            label=f"{day} End",
        )


def _populate_weekday_initials(initial_dict, raw_json_str):
    if not raw_json_str:
        return
    try:
        parsed = json.loads(raw_json_str)
    except (ValueError, TypeError):
        return
    if not isinstance(parsed, dict):
        return

    for day in DAYS_OF_WEEK:
        window = parsed.get(day)
        if isinstance(window, (list, tuple)) and len(window) == 2:
            key = day.lower()
            initial_dict[f"{key}_start"] = window[0]
            initial_dict[f"{key}_end"] = window[1]


def _build_availability_json_from_cleaned(form_obj, cleaned_data) -> str:
    schedule = {}
    for day in DAYS_OF_WEEK:
        key = day.lower()
        start_val = cleaned_data.get(f"{key}_start")
        end_val = cleaned_data.get(f"{key}_end")

        if bool(start_val) != bool(end_val):
            form_obj.add_error(
                f"{key}_end" if start_val else f"{key}_start",
                f"Provide both a start and end time for {day}, or leave both blank.",
            )
        elif start_val and end_val:
            if start_val >= end_val:
                form_obj.add_error(
                    f"{key}_end",
                    f"{day} end time must be after start time.",
                )
            else:
                schedule[day] = [
                    start_val.strftime("%H:%M"),
                    end_val.strftime("%H:%M"),
                ]
    return json.dumps(schedule)


class CareUserRegistrationForm(UserCreationForm):
    email = forms.EmailField(required=True)
    first_name = forms.CharField(max_length=150, required=False)
    last_name = forms.CharField(max_length=150, required=False)
    role = forms.ChoiceField(
        choices=UserProfile.ROLE_CHOICES,
        widget=forms.RadioSelect,
        label="Account Type",
    )
    phone_number = forms.CharField(max_length=20, required=False)
    city = forms.CharField(max_length=100, required=True)
    state = forms.CharField(max_length=50, required=True)
    postal_code = forms.CharField(max_length=15, required=True)
    bio = forms.CharField(widget=forms.Textarea(attrs={"rows": 3}), required=False)

    # Parent-specific fields
    children_count = forms.IntegerField(min_value=1, initial=1, required=False)
    care_notes = forms.CharField(widget=forms.Textarea(attrs={"rows": 2}), required=False)
    preferred_qualifications = forms.CharField(max_length=255, required=False)

    # Babysitter-specific fields
    years_experience = forms.IntegerField(min_value=0, initial=0, required=False)
    hourly_rate = forms.DecimalField(
        max_digits=6, decimal_places=2, min_value=0, initial=15.00, required=False
    )
    qualifications_csv = forms.CharField(max_length=255, required=False)

    class Meta:
        model = User
        fields = [
            "username",
            "email",
            "first_name",
            "last_name",
            "role",
            "phone_number",
            "city",
            "state",
            "postal_code",
            "bio",
            "password1",
            "password2",
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _add_weekday_time_fields(self)

    def clean_postal_code(self) -> str:
        postal = self.cleaned_data.get("postal_code", "").strip()
        if len(postal) < 3:
            raise forms.ValidationError("Enter a valid postal or ZIP code.")
        return postal

    def clean(self):
        cleaned_data = super().clean()
        role = cleaned_data.get("role")

        if role == "PARENT":
            count = cleaned_data.get("children_count")
            if count is None or count < 1:
                self.add_error(
                    "children_count", "Parents must specify at least 1 child."
                )
        elif role == "BABYSITTER":
            rate = cleaned_data.get("hourly_rate")
            if rate is not None and rate <= 0:
                self.add_error(
                    "hourly_rate", "Hourly rate must be greater than $0.00."
                )

        cleaned_data["availability_json"] = _build_availability_json_from_cleaned(
            self, cleaned_data
        )
        return cleaned_data

    def save(self, commit: bool = True) -> User:
        user = super().save(commit=False)
        user.email = self.cleaned_data["email"].strip()
        user.first_name = self.cleaned_data.get("first_name", "").strip()
        user.last_name = self.cleaned_data.get("last_name", "").strip()

        if commit:
            user.save()
            role = self.cleaned_data["role"]
            profile = UserProfile.objects.create(
                user=user,
                role=role,
                phone_number=self.cleaned_data.get("phone_number", "").strip(),
                city=self.cleaned_data["city"].strip(),
                state=self.cleaned_data["state"].strip(),
                postal_code=self.cleaned_data["postal_code"].strip(),
                bio=self.cleaned_data.get("bio", "").strip(),
            )
            if role == "PARENT":
                ParentProfile.objects.create(
                    profile=profile,
                    children_count=self.cleaned_data.get("children_count") or 1,
                    care_notes=self.cleaned_data.get("care_notes", "").strip(),
                    preferred_qualifications=self.cleaned_data.get(
                        "preferred_qualifications", ""
                    ).strip(),
                )
            elif role == "BABYSITTER":
                BabysitterProfile.objects.create(
                    profile=profile,
                    years_experience=self.cleaned_data.get("years_experience") or 0,
                    hourly_rate=(
                        self.cleaned_data.get("hourly_rate")
                        if self.cleaned_data.get("hourly_rate") is not None
                        else 15.00
                    ),
                    qualifications_csv=self.cleaned_data.get(
                        "qualifications_csv", ""
                    ).strip(),
                    availability_json=self.cleaned_data.get(
                        "availability_json", "{}"
                    ),
                    is_available=True,
                )
        return user


class ProfileUpdateForm(forms.Form):
    first_name = forms.CharField(max_length=150, required=False)
    last_name = forms.CharField(max_length=150, required=False)
    email = forms.EmailField(required=True)

    phone_number = forms.CharField(max_length=20, required=False)
    city = forms.CharField(max_length=100, required=True)
    state = forms.CharField(max_length=50, required=True)
    postal_code = forms.CharField(max_length=15, required=True)
    bio = forms.CharField(widget=forms.Textarea(attrs={"rows": 3}), required=False)

    # Parent fields
    children_count = forms.IntegerField(min_value=1, required=False)
    care_notes = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 2}), required=False
    )
    preferred_qualifications = forms.CharField(max_length=255, required=False)

    # Babysitter fields
    years_experience = forms.IntegerField(min_value=0, required=False)
    hourly_rate = forms.DecimalField(
        max_digits=6, decimal_places=2, min_value=0, required=False
    )
    qualifications_csv = forms.CharField(max_length=255, required=False)
    is_available = forms.BooleanField(required=False)

    def __init__(self, *args, user: User, profile: UserProfile, **kwargs):
        self.user = user
        self.profile = profile
        self.parent_profile = ParentProfile.objects.filter(profile=profile).first()
        self.sitter_profile = BabysitterProfile.objects.filter(profile=profile).first()

        if "initial" not in kwargs:
            initial = {
                "first_name": user.first_name,
                "last_name": user.last_name,
                "email": user.email,
                "phone_number": profile.phone_number,
                "city": profile.city,
                "state": profile.state,
                "postal_code": profile.postal_code,
                "bio": profile.bio,
            }
            if self.parent_profile:
                initial.update(
                    {
                        "children_count": self.parent_profile.children_count,
                        "care_notes": self.parent_profile.care_notes,
                        "preferred_qualifications": (
                            self.parent_profile.preferred_qualifications
                        ),
                    }
                )
            if self.sitter_profile:
                initial.update(
                    {
                        "years_experience": self.sitter_profile.years_experience,
                        "hourly_rate": self.sitter_profile.hourly_rate,
                        "qualifications_csv": self.sitter_profile.qualifications_csv,
                        "is_available": self.sitter_profile.is_available,
                    }
                )
                _populate_weekday_initials(
                    initial, self.sitter_profile.availability_json
                )
            kwargs["initial"] = initial

        super().__init__(*args, **kwargs)
        _add_weekday_time_fields(self)

    def clean_postal_code(self) -> str:
        postal = self.cleaned_data.get("postal_code", "").strip()
        if len(postal) < 3:
            raise forms.ValidationError("Enter a valid postal or ZIP code.")
        return postal

    def clean(self):
        cleaned_data = super().clean()
        if self.parent_profile:
            count = cleaned_data.get("children_count")
            if count is None or count < 1:
                self.add_error(
                    "children_count", "Parents must have at least 1 child."
                )
        if self.sitter_profile:
            rate = cleaned_data.get("hourly_rate")
            if rate is None or rate <= 0:
                self.add_error(
                    "hourly_rate", "Hourly rate must be greater than $0.00."
                )

        cleaned_data["availability_json"] = _build_availability_json_from_cleaned(
            self, cleaned_data
        )
        return cleaned_data

    def save(self) -> User:
        self.user.first_name = self.cleaned_data.get("first_name", "").strip()
        self.user.last_name = self.cleaned_data.get("last_name", "").strip()
        self.user.email = self.cleaned_data["email"].strip()
        self.user.save()

        self.profile.phone_number = self.cleaned_data.get("phone_number", "").strip()
        self.profile.city = self.cleaned_data["city"].strip()
        self.profile.state = self.cleaned_data["state"].strip()
        self.profile.postal_code = self.cleaned_data["postal_code"].strip()
        self.profile.bio = self.cleaned_data.get("bio", "").strip()
        self.profile.save()

        if self.parent_profile:
            self.parent_profile.children_count = self.cleaned_data["children_count"]
            self.parent_profile.care_notes = self.cleaned_data.get(
                "care_notes", ""
            ).strip()
            self.parent_profile.preferred_qualifications = self.cleaned_data.get(
                "preferred_qualifications", ""
            ).strip()
            self.parent_profile.save()

        if self.sitter_profile:
            self.sitter_profile.years_experience = self.cleaned_data["years_experience"]
            self.sitter_profile.hourly_rate = self.cleaned_data["hourly_rate"]
            self.sitter_profile.qualifications_csv = self.cleaned_data.get(
                "qualifications_csv", ""
            ).strip()
            if self.cleaned_data.get("availability_json") != "{}":
                self.sitter_profile.availability_json = self.cleaned_data[
                    "availability_json"
                ]
            self.sitter_profile.is_available = bool(
                self.cleaned_data.get("is_available")
            )
            self.sitter_profile.save()

        return self.user


class JobListingForm(forms.ModelForm):
    class Meta:
        model = JobListing
        fields = [
            "title",
            "care_date",
            "start_time",
            "end_time",
            "required_skills_csv",
            "description",
        ]
        widgets = {
            "care_date": forms.DateInput(attrs={"type": "date"}),
            "start_time": forms.TimeInput(attrs={"type": "time"}),
            "end_time": forms.TimeInput(attrs={"type": "time"}),
            "description": forms.Textarea(attrs={"rows": 4}),
        }

    def clean(self):
        cleaned_data = super().clean()
        start_time = cleaned_data.get("start_time")
        end_time = cleaned_data.get("end_time")
        if start_time and end_time and start_time >= end_time:
            self.add_error("end_time", "End time must be after start time.")
        return cleaned_data


class JobApplicationForm(forms.ModelForm):
    class Meta:
        model = JobApplication
        fields = ["cover_note"]
        widgets = {
            "cover_note": forms.Textarea(
                attrs={
                    "rows": 3,
                    "placeholder": "Share your experience, availability, or relevant certifications.",
                }
            ),
        }


class CareRequestForm(forms.ModelForm):
    class Meta:
        model = CareRequest
        fields = ["care_date", "start_time", "end_time", "notes"]
        widgets = {
            "care_date": forms.DateInput(attrs={"type": "date"}),
            "start_time": forms.TimeInput(attrs={"type": "time"}),
            "end_time": forms.TimeInput(attrs={"type": "time"}),
            "notes": forms.Textarea(
                attrs={
                    "rows": 3,
                    "placeholder": "Add care instructions, routine notes, or special requests.",
                }
            ),
        }

    def clean(self):
        cleaned_data = super().clean()
        start_time = cleaned_data.get("start_time")
        end_time = cleaned_data.get("end_time")
        if start_time and end_time and start_time >= end_time:
            self.add_error("end_time", "End time must be after start time.")
        return cleaned_data