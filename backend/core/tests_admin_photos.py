from django.contrib import admin
from django.test import SimpleTestCase
from django.urls import reverse

from core.models import Photo, PhotoCollection


class PhotoAdminTests(SimpleTestCase):
    def test_photo_models_are_registered(self):
        self.assertIn(Photo, admin.site._registry)
        self.assertIn(PhotoCollection, admin.site._registry)

    def test_photo_admin_routes_are_available(self):
        self.assertEqual(reverse("admin:core_photo_changelist"), "/admin/core/photo/")
        self.assertEqual(
            reverse("admin:core_photocollection_changelist"),
            "/admin/core/photocollection/",
        )
