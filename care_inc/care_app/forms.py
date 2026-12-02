from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User
from .models import BabysitterProfile, ParentProfile, UserProfile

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
    availability_json = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 2}),
        initial="{}",
        required=False,
    )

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
                    availability_json=(
                        self.cleaned_data.get("availability_json") or "{}"
                    ).strip(),
                    is_available=True,
                )
        return user