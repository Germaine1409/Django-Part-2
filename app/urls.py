from django.contrib import admin
from django.contrib.auth import views as auth
from django.contrib.auth.decorators import login_required
from django.urls import path
from django.views.generic import TemplateView

from config import views


def page(route, name):
    view = TemplateView.as_view(template_name=f"{name}.html")
    return path(route, login_required(view), name=name)


urlpatterns = [
    path("admin/", admin.site.urls),
    path("login/", auth.LoginView.as_view(template_name="login.html"), name="login"),
    path("logout/", auth.LogoutView.as_view(), name="logout"),
    path("logged-out/", TemplateView.as_view(template_name="logged_out.html"), name="logged_out"),
    path("signup/", views.signup, name="signup"),
    path("practice/", login_required(views.practice), name="practice"),
    path("admin-panel/", views.adminpanel, name="adminpanel"),
    page("", "home"),
    page("news/", "news"),
    page("portfolio/", "portfolio"),
    page("banking/", "banking"),
]
