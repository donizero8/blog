from django.test import TestCase

from .models import SiteProfile


class HomeIntroTests(TestCase):
    def test_banner_uses_site_profile_and_precedes_feed(self):
        profile = SiteProfile.load()
        profile.hero_title = "Buku & kode"
        profile.hero_description = "Catatan belajar."
        profile.save()
        response = self.client.get("/")
        self.assertContains(response, "<h1>Buku &amp; kode</h1>", count=1)
        self.assertContains(response, "<p>Catatan belajar.</p>")
        self.assertContains(response, "blog/notebook.svg", count=1)
        html = response.content.decode()
        self.assertLess(html.index("Tentang blog"), html.index("Tulisan terbaru"))
        self.assertLess(html.index("Tulisan terbaru"), html.index('id="post-list"'))

    def test_loading_more_posts_does_not_repeat_intro(self):
        response = self.client.get("/?page=2", HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertNotContains(response, "notebook.svg")
        self.assertNotContains(response, "Tulisan terbaru")
