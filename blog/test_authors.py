from io import BytesIO
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase
from django.urls import reverse
from PIL import Image

from .models import Author, Book, BookAuthor, BookNote
from .test_helpers import create_book


class AuthorTests(TestCase):
    def setUp(self):
        self.book = create_book(title="Bersama", author="Dewi A")
        self.first = self.book.authors.get()
        self.second = Author.objects.create(name="Dewi B")
        BookAuthor.objects.create(book=self.book, author=self.second, position=2)

    def test_author_photo_in_admin(self):
        self.client.force_login(get_user_model().objects.create_superuser("admin-foto"))
        url = reverse("admin:blog_author_change", args=[self.first.pk])
        listing = reverse("admin:blog_author_changelist")
        self.assertContains(self.client.get(url), "data-profile-image-widget")
        data = {
            "name": self.first.name, "biography": "Biografi Dewi",
            "sources-TOTAL_FORMS": "1", "sources-INITIAL_FORMS": "0",
            "sources-0-label": "Penerbit", "sources-0-url": "https://example.org/dewi",
        }
        image = BytesIO()
        Image.new("RGB", (600, 500)).save(image, "PNG")
        with TemporaryDirectory() as media, self.settings(MEDIA_ROOT=media):
            for content in (b"invalid", image.getvalue() + bytes(3 * 1024 * 1024)):
                response = self.client.post(url, {**data, "photo": SimpleUploadedFile("foto.png", content)})
                self.assertIn("photo", response.context["adminform"].form.errors)
            upload = SimpleUploadedFile("foto.png", image.getvalue(), "image/png")
            self.assertEqual(self.client.post(url, {**data, "photo": upload}).status_code, 302)
            self.first.refresh_from_db()
            source = self.first.sources.get()
            self.assertEqual(source.url, data["sources-0-url"])
            data.update({"sources-INITIAL_FORMS": "1", "sources-0-id": str(source.pk)})
            photo = self.first.photo
            self.assertTrue(photo.name.startswith("authors/"))
            with Image.open(photo.path) as saved:
                self.assertEqual((saved.format, saved.size), ("WEBP", (416, 416)))
            self.assertEqual(self.client.post(url, data).status_code, 302)
            self.assertContains(self.client.get(listing), photo.url, count=1)
            self.assertEqual(self.client.post(url, {**data, "photo-clear": "on"}).status_code, 302)
            self.first.refresh_from_db()
            self.assertFalse(self.first.photo)
            self.assertEqual(self.first.sources.get(), source)
            page = self.client.get(self.first.get_absolute_url())
            self.assertContains(page, "Biografi Dewi")
            self.assertContains(page, '<a href="https://example.org/dewi">Penerbit</a>')
            self.assertNotContains(self.client.get(listing), photo.url)

    def test_public_author_photo_falls_back_to_initial(self):
        url = self.first.get_absolute_url()
        avatar = '<span class="author-photo profile-initial" aria-hidden="true">D</span>'
        self.assertContains(self.client.get(url), avatar, html=True)
        self.first.photo = "authors/dewi.webp"
        self.first.save()
        page = self.client.get(url)
        self.assertContains(page, f'<img class="author-photo" src="{self.first.photo.url}" alt="">', html=True)
        self.assertNotContains(page, avatar, html=True)
        self.first.photo = ""
        self.first.save()
        self.assertContains(self.client.get(url), avatar, html=True)

    def test_library_reading_book_links_each_author_in_order(self):
        self.book.status = Book.Status.READING
        self.book.save()
        page = self.client.get(reverse("blog:library"))
        self.assertContains(
            page,
            f'<p class="book-author"><a href="{self.first.get_absolute_url()}">Dewi A</a>, '
            f'<a href="{self.second.get_absolute_url()}">Dewi B</a></p>',
            html=True,
        )

    def test_public_profile_and_search(self):
        BookNote.objects.create(book=self.book, heading="Rahasia", body="Privat")
        solo = create_book(title="Sendiri", author=self.first.name)
        page = self.client.get(self.book.get_absolute_url())
        for author in [self.first, self.second]:
            self.assertContains(page, f'href="{author.get_absolute_url()}"')
        self.assertContains(page, "Bersama — Dewi A, Dewi B")
        profile = self.client.get(self.first.get_absolute_url())
        self.assertContains(profile, self.book.get_absolute_url(), count=1)
        self.assertContains(profile, solo.get_absolute_url())
        self.assertNotContains(profile, "Privat")
        self.assertNotContains(profile, "author-bio")
        self.assertNotContains(self.client.get(self.second.get_absolute_url()), solo.get_absolute_url())
        self.first.biography = "<script>teks</script>"
        self.first.save()
        self.assertContains(self.client.get(self.first.get_absolute_url()), "&lt;script&gt;teks")
        self.first.biography = ""
        self.first.save()
        self.assertNotContains(self.client.get(self.first.get_absolute_url()), "author-bio")
        result = self.client.get(reverse("blog:search"), {"q": "Dewi"})
        self.assertContains(result, self.book.get_absolute_url(), count=1)
        with self.assertNumQueries(2):
            self.assertEqual(
                [book.author_names for book in Book.objects.with_authors().filter(
                    authors=self.first).order_by("title")], ["Dewi A, Dewi B", "Dewi A"],
            )

    def test_admin_requires_a_credit_on_creation(self):
        self.client.force_login(get_user_model().objects.create_superuser("admin-buku"))
        url = reverse("admin:blog_book_add")
        data = {
            "language": "id", "title": "Baru", "slug": "baru",
            "status": "want", "progress": 0,
            "notes-TOTAL_FORMS": 0, "notes-INITIAL_FORMS": 0,
            "credits-TOTAL_FORMS": 0, "credits-INITIAL_FORMS": 0,
        }
        self.assertEqual(self.client.post(url, data).status_code, 200)
        self.assertFalse(Book.objects.filter(slug="baru").exists())
        data.update({"credits-TOTAL_FORMS": 1, "credits-0-author": self.first.pk, "credits-0-position": 1})
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.assertEqual(Book.objects.get(slug="baru").ordered_authors, [self.first])

    def test_admin_edits_are_ordered_and_validated(self):
        self.client.force_login(get_user_model().objects.create_superuser("pengelola"))
        url = reverse("admin:blog_book_change", args=[self.book.pk])
        a, b = self.book.credits.all()
        other = Author.objects.create(name=self.first.name)
        self.assertNotEqual(self.first.slug, other.slug)
        data = {
            "language": "id", "title": self.book.title, "slug": self.book.slug,
            "status": "want", "progress": 0,
            "notes-TOTAL_FORMS": 0, "notes-INITIAL_FORMS": 0,
            "credits-TOTAL_FORMS": 2, "credits-INITIAL_FORMS": 2,
            "credits-0-id": a.pk, "credits-0-author": a.author_id, "credits-0-position": 2,
            "credits-1-id": b.pk, "credits-1-author": b.author_id, "credits-1-position": 1,
        }
        for invalid in [
            {"credits-0-DELETE": "on", "credits-1-DELETE": "on"},
            {"credits-0-author": b.author_id}, {"credits-0-position": 1},
        ]:
            response = self.client.post(url, data | invalid)
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.context["errors"])
            self.assertEqual(self.book.author_names, "Dewi A, Dewi B")
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.assertEqual(self.book.author_names, "Dewi B, Dewi A")
        data.update({"credits-0-author": other.pk})
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.assertEqual(self.book.ordered_authors, [self.second, other])
        data.update({"credits-TOTAL_FORMS": 3, "credits-2-author": self.first.pk, "credits-2-position": 3})
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.assertEqual(self.book.ordered_authors, [self.second, other, self.first])


class AuthorIntegrityTests(TransactionTestCase):
    def test_transaction_must_leave_at_least_one_author(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Book.objects.create(title="Kosong")
        book = create_book(title="Utuh", author="Budi")
        with self.assertRaises(IntegrityError), transaction.atomic():
            book.credits.all().delete()
        self.assertEqual(book.author_names, "Budi")
        book.delete()

    def test_migration_preserves_order_notes_and_identity(self):
        executor = MigrationExecutor(connection)
        latest = executor.loader.graph.leaf_nodes()
        old = [("blog", "0014_vocabularynote")]
        try:
            executor.migrate(old)
            apps = executor.loader.project_state(old).apps
            books = apps.get_model("blog", "Book").objects
            one = books.create(title="A", slug="lama", author=" Rina  W & Budi, RINA W, Éka, Eka", progress=63)
            two = books.create(title="B", slug="lain", author="BUDI, Rina W")
            note = apps.get_model("blog", "BookNote").objects.create(book=one, heading="Bab", body="Isi")
            with self.assertWarnsRegex(UserWarning, "berulang"):
                MigrationExecutor(connection).migrate(latest)
            first = Book.objects.get(pk=one.pk)
            second = Book.objects.get(pk=two.pk)
            self.assertEqual((first.slug, first.progress, first.notes.get(pk=note.pk).body), ("lama", 63, "Isi"))
            self.assertEqual(first.author_names, "Rina W, Budi, Éka, Eka")
            self.assertEqual(second.ordered_authors, first.ordered_authors[:2][::-1])
            self.assertEqual(len({a.slug for a in first.ordered_authors}), 4)
            writer = first.ordered_authors[0]
            writer.biography = "Biografi"
            writer.save()
            MigrationExecutor(connection).migrate([("blog", "0015_authors")])
            MigrationExecutor(connection).migrate(latest)
            self.assertEqual(Book.objects.get(pk=one.pk).ordered_authors[0].biography, "Biografi")
        finally:
            MigrationExecutor(connection).migrate(latest)
