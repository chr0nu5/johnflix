from django.test import SimpleTestCase, override_settings


@override_settings(CORS_ALLOW_ALL_ORIGINS=False, CORS_ALLOWED_ORIGINS=["https://web.example.org"])
class PackagedViewerTests(SimpleTestCase):
    def preflight(self, path, method="GET", headers="x-johnflix-tv,authorization", origin="null"):
        return self.client.options(
            path,
            HTTP_ORIGIN=origin,
            HTTP_ACCESS_CONTROL_REQUEST_METHOD=method,
            HTTP_ACCESS_CONTROL_REQUEST_HEADERS=headers,
        )

    def test_packaged_preflight(self):
        for path in ("/home/feed/", "/movies/progress/", "/media/t/seasons/2/episodes/", "/cinema/room/"):
            response = self.preflight(path)
            self.assertEqual(response["Access-Control-Allow-Origin"], "null")
            self.assertNotIn("Access-Control-Allow-Credentials", response)
        response = self.preflight("/auth/login/", "POST", "content-type,x-johnflix-tv", "file://")
        self.assertEqual(response["Access-Control-Allow-Origin"], "file://")

    def test_no_cookie_or_admin_or_web_bypass(self):
        for response in (
            self.preflight("/admin/"),
            self.preflight("/studio/movies/abc/"),
            self.preflight("/home/feed/", "DELETE"),
            self.preflight("/home/feed/", headers="x-johnflix-tv"),
            self.preflight("/home/feed/", origin="https://elsewhere.example.org"),
            self.preflight("/home/feed/", headers="x-johnflix-tv,authorization,x-hidden"),
        ):
            self.assertNotIn("Access-Control-Allow-Origin", response)
        self.client.cookies["sessionid"] = "ignored"
        self.assertNotIn("Access-Control-Allow-Origin", self.preflight("/home/feed/"))

    def test_authentication_still_required(self):
        response = self.client.get("/home/feed/", HTTP_ORIGIN="null", HTTP_X_JOHNFLIX_TV="1",
                                   HTTP_AUTHORIZATION="Bearer invalid")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response["Access-Control-Allow-Origin"], "null")
        self.assertNotIn("Access-Control-Allow-Credentials", response)
