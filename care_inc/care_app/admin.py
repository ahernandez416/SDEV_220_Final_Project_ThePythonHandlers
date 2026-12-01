from django.contrib import admin
from .models import (
    BabysitterProfile,
    CareRequest,
    JobApplication,
    JobListing,
    ParentProfile,
    UserProfile,
)

admin.site.register(UserProfile)
admin.site.register(ParentProfile)
admin.site.register(BabysitterProfile)
admin.site.register(JobListing)
admin.site.register(JobApplication)
admin.site.register(CareRequest)