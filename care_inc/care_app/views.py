from django.shortcuts import render


def home_test(request):
    return render(request, "care_app/home.html")