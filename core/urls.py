"""
URL configuration for core project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.0/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""

from django.contrib import admin
from django.urls import include, path

from conf import mfa

from .api import api

urlpatterns = [
    # The admin login with the second step (conf/mfa.py), in place of the
    # admin's own, which only asks for the password.
    path("admin/login/", mfa.login_view),
    path("admin/login/code/", mfa.verify_view, name="mfa_verify"),
    path("admin/mfa/", mfa.setup_view, name="mfa_setup"),
    path("admin/", admin.site.urls),
    path("api/", api.urls),
    path("", include("ticker.urls")),
    path("", include("abst.urls")),
]
