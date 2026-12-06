from datetime import date, time
from django.contrib.auth.models import User
from django.test import Client, TestCase
from django.urls import reverse

from .models import (
    BabysitterProfile,
    CareRequest,
    JobApplication,
    JobListing,
    ParentProfile,
    UserProfile,
)


def _first_matching_field(model_cls, candidates):
    field_names = {f.name for f in model_cls._meta.fields}
    for name in candidates:
        if name in field_names:
            return name
    return None


class CareIncWorkflowTests(TestCase):
    def setUp(self):
        self.parent_user = User.objects.create_user(
            username="parent_demo", password="Password123!"
        )
        self.parent_profile = UserProfile.objects.create(
            user=self.parent_user,
            role="PARENT",
            city="Longview",
            state="TX",
            postal_code="75601",
        )
        parent_kwargs = {"profile": self.parent_profile, "children_count": 2}
        pref_field = _first_matching_field(
            ParentProfile,
            ["preferred_qualifications", "preferred_qualifications_csv"],
        )
        if pref_field:
            parent_kwargs[pref_field] = "CPR, First Aid"
        self.parent = ParentProfile.objects.create(**parent_kwargs)

        self.sitter_user = User.objects.create_user(
            username="sitter_demo", password="Password123!"
        )
        self.sitter_profile = UserProfile.objects.create(
            user=self.sitter_user,
            role="BABYSITTER",
            city="Longview",
            state="TX",
            postal_code="75601",
        )
        sitter_kwargs = {
            "profile": self.sitter_profile,
            "hourly_rate": 18.00,
            "years_experience": 4,
            "is_available": True,
        }
        qual_field = _first_matching_field(
            BabysitterProfile,
            ["qualifications", "qualifications_csv", "certifications", "skills"],
        )
        if qual_field:
            sitter_kwargs[qual_field] = "CPR, First Aid"

        avail_field = _first_matching_field(
            BabysitterProfile,
            ["availability_json", "availability", "weekly_availability"],
        )
        if avail_field:
            sitter_kwargs[avail_field] = '{"Monday": ["09:00", "17:00"]}'

        self.sitter = BabysitterProfile.objects.create(**sitter_kwargs)

    def test_profile_and_request_pages_load_when_logged_in(self):
        client = Client()
        self.assertTrue(client.login(username="parent_demo", password="Password123!"))

        profile_resp = client.get(reverse("profile"))
        self.assertEqual(profile_resp.status_code, 200)

        requests_resp = client.get(reverse("care_request_list"))
        self.assertEqual(requests_resp.status_code, 200)

    def test_job_listing_application_and_acceptance_flow(self):
        listing = self.parent.create_job_listing(
            title="Evening Babysitting",
            care_date=date(2026, 12, 14),
            start_time=time(10, 0),
            end_time=time(14, 0),
            description="Need help on Monday morning.",
            required_skills="CPR",
        )
        application = self.sitter.apply_to_listing(
            listing=listing, cover_note="Available and CPR certified."
        )
        self.assertEqual(application.status, "PENDING")

        application.accept()
        listing.refresh_from_db()
        application.refresh_from_db()
        self.assertEqual(application.status, "ACCEPTED")
        self.assertEqual(listing.status, "FILLED")

    def test_direct_care_request_blocks_conflict_and_allows_valid_slot(self):
        req = self.parent.request_babysitter(
            sitter=self.sitter,
            care_date=date(2026, 12, 14),
            start_time=time(10, 0),
            end_time=time(12, 0),
            notes="Morning care",
        )
        req.status = "APPROVED"
        req.save()

        is_ok, _ = self.sitter.explain_availability(
            date(2026, 12, 14), time(11, 0), time(13, 0)
        )
        self.assertFalse(is_ok)

        is_ok_open, _ = self.sitter.explain_availability(
            date(2026, 12, 14), time(13, 0), time(16, 0)
        )
        self.assertTrue(is_ok_open)