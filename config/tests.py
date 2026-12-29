from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse


PAGES = ["home", "practice", "news", "portfolio", "banking"]


class SiteTests(TestCase):
    def test_pages_need_login(self):
        for name in PAGES:
            self.assertEqual(self.client.get(reverse(name)).status_code, 302)

    def test_signup_and_logout(self):
        password = "Candle-amber-42!"
        data = {"username": "sam", "password1": password, "password2": password}
        self.assertRedirects(self.client.post(reverse("signup"), data), reverse("home"))
        for name in PAGES:
            self.assertEqual(self.client.get(reverse(name)).status_code, 200)
        self.assertRedirects(self.client.post(reverse("logout")), reverse("logged_out"))

    def test_admin_panel_is_staff_only(self):
        self.client.post(reverse("signup"), {
            "username": "member",
            "password1": "Candle-amber-42!",
            "password2": "Candle-amber-42!",
        })
        self.assertEqual(self.client.get(reverse("adminpanel")).status_code, 403)
        self.client.logout()
        staff = User.objects.create_user("staff", password="Candle-amber-42!", is_staff=True)
        self.client.force_login(staff)
        self.assertEqual(self.client.get(reverse("adminpanel")).status_code, 200)
