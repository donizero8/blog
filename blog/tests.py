import datetime
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from PIL import Image

from .forms import (
    BookAdminForm,
    BookNoteAdminForm,
    PostAdminForm,
    SiteProfileAdminForm,
    optimize_uploaded_image,
    sanitize_editor_html,
)
from .admin import clean_google_maps_url
from .cover_url import download_cover_url, validate_cover_url
from .models import Book, BookNote, Comment, Post, SiteProfile, Tag
from .widgets import MediumEditorWidget, ProfileImageWidget


class HomepageCopyTests(TestCase):
    def test_homepage_uses_copy_from_site_profile(self):
        profile = SiteProfile.load()
        profile.hero_title = "Judul beranda pilihan saya"
        profile.hero_description = "Deskripsi yang dapat diedit melalui CMS."
        profile.save()

        response = self.client.get(reverse("blog:list"))

        self.assertContains(response, "Judul beranda pilihan saya")
        self.assertContains(response, "Deskripsi yang dapat diedit melalui CMS.")

    def test_site_profile_uses_adjustable_image_widget(self):
        self.assertIsInstance(SiteProfileAdminForm().fields["photo"].widget, ProfileImageWidget)


class BookCoverUrlTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_superuser(
            username="cover-admin", email="cover@example.com", password="strong-password"
        )

    @patch("blog.cover_url.socket.getaddrinfo", return_value=[(None, None, None, None, ("93.184.215.14", 443))])
    def test_validates_public_https_only(self, _resolve):
        parsed, address = validate_cover_url("https://example.com/cover.jpg")
        self.assertEqual(parsed.hostname, "example.com")
        self.assertEqual(address, "93.184.215.14")
        with self.assertRaises(ValueError):
            validate_cover_url("http://example.com/cover.jpg")
        with self.assertRaises(ValueError):
            validate_cover_url("https://user:pass@example.com/cover.jpg")

    @patch("blog.cover_url.socket.getaddrinfo", return_value=[(None, None, None, None, ("127.0.0.1", 443))])
    def test_rejects_private_addresses(self, _resolve):
        with self.assertRaises(ValueError):
            validate_cover_url("https://localhost/cover.jpg")

    def test_book_form_contains_url_field(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse("admin:blog_book_add"))
        self.assertContains(response, "URL gambar sampul")
        self.assertContains(response, "id_cover_url")
        self.assertNotContains(response, "Cari sampul di Google Books")

    @patch("blog.cover_url.download_cover_url")
    def test_cover_url_is_saved(self, download):
        source = BytesIO()
        Image.new("RGB", (100, 140), "red").save(source, format="PNG")
        download.return_value = SimpleUploadedFile("url-cover.webp", source.getvalue(), content_type="image/png")
        form = BookAdminForm(data={"language": "id", "title": "A book", "slug": "a-book", "author": "Author", "status": "want", "progress": 0, "cover_url": "https://example.com/cover.jpg"})
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["cover"].name, "url-cover.webp")
        download.assert_called_once_with("https://example.com/cover.jpg")

    @patch("blog.cover_url.PinnedHTTPSConnection")
    @patch("blog.cover_url.validate_cover_url")
    def test_download_rejects_redirects(self, validate, connection):
        from urllib.parse import urlsplit
        validate.return_value = (urlsplit("https://example.com/cover.jpg"), "93.184.215.14")
        connection.return_value.getresponse.return_value.status = 302
        with self.assertRaises(ValueError):
            download_cover_url("https://example.com/cover.jpg")
        connection.return_value.close.assert_called_once()

    @patch("blog.cover_url.PinnedHTTPSConnection")
    @patch("blog.cover_url.validate_cover_url")
    def test_download_converts_image_to_local_webp(self, validate, connection):
        from urllib.parse import urlsplit
        validate.return_value = (urlsplit("https://example.com/cover.jpg"), "93.184.215.14")
        source = BytesIO()
        Image.new("RGB", (100, 140), "red").save(source, format="PNG")
        response = connection.return_value.getresponse.return_value
        response.status = 200
        response.getheader.side_effect = lambda name, default=None: {
            "Content-Type": "image/png", "Content-Length": str(len(source.getvalue()))
        }.get(name, default)
        response.read.return_value = source.getvalue()
        cover = download_cover_url("https://example.com/cover.jpg")
        with Image.open(cover) as image:
            self.assertEqual(image.format, "WEBP")
            self.assertEqual(image.size, (300, 424))


class AdminDashboardStatsTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_superuser(
            username="dashboard-admin", email="dashboard@example.com", password="strong-password"
        )
        self.post = Post.objects.create(
            title="Draft post", slug="draft-post", author=self.admin, status=Post.Status.DRAFT
        )
        Post.objects.create(
            title="Published post", slug="published-post", author=self.admin, status=Post.Status.PUBLISHED
        )
        Book.objects.create(title="Reading book", slug="reading-book", author="Writer", status=Book.Status.READING)
        self.comment = Comment.objects.create(
            post=self.post, name="Reader", email="reader@example.com", body="Needs attention"
        )
        self.client.force_login(self.admin)

    def test_admin_index_shows_content_statistics(self):
        response = self.client.get(reverse("admin:index"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Statistik konten")
        self.assertContains(response, "Masih draft")
        self.assertContains(response, "Belum dibaca")
        self.assertContains(response, "Menunggu moderasi")
        self.assertEqual(response.context["post_stats"]["drafts"], Post.objects.filter(status=Post.Status.DRAFT).count())
        self.assertEqual(response.context["book_stats"]["reading"], Book.objects.filter(status=Book.Status.READING).count())
        self.assertEqual(response.context["comment_stats"]["unread"], Comment.objects.filter(is_read=False).count())

    def test_opening_comment_marks_it_as_read(self):
        response = self.client.get(reverse("admin:blog_comment_change", args=[self.comment.pk]))

        self.assertEqual(response.status_code, 200)
        self.comment.refresh_from_db()
        self.assertTrue(self.comment.is_read)


class ReadingTimelineTests(TestCase):
    def test_timeline_groups_reading_history_and_excludes_want_list(self):
        Book.objects.create(
            title="Sedang Dibaca",
            author="Penulis A",
            status=Book.Status.READING,
            started_at=datetime.date(2026, 8, 16),
            progress=38,
        )
        Book.objects.create(
            title="Sudah Selesai",
            author="Penulis B",
            status=Book.Status.FINISHED,
            finished_at=datetime.date(2026, 7, 20),
            rating=4,
        )
        Book.objects.create(
            title="Daftar Nanti",
            author="Penulis C",
            status=Book.Status.WANT,
            started_at=datetime.date(2026, 6, 1),
        )

        response = self.client.get(reverse("blog:reading_timeline"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "2026")
        self.assertContains(response, "August")
        self.assertContains(response, "July")
        self.assertContains(response, "Sedang Dibaca")
        self.assertContains(response, "Sudah Selesai")
        self.assertNotContains(response, "Daftar Nanti")


class YouTubeSanitizationTests(TestCase):
    def test_referrer_policy_added_to_old_embeds_and_preserved(self):
        from django.template import Context, Template

        old = '<iframe class="youtube-embed" src="https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ"></iframe>'
        updated = sanitize_editor_html(old)
        self.assertIn('referrerpolicy="strict-origin-when-cross-origin"', updated)
        self.assertEqual(sanitize_editor_html(updated), updated)
        self.assertEqual(Template('{% load editor_content %}{{ body|editor_content }}').render(Context({'body': old})), updated)
        self.assertNotIn('referrerpolicy="no-referrer"', sanitize_editor_html(old.replace('<iframe ', '<iframe referrerpolicy="no-referrer" ')))


class LocationCardTests(TestCase):
    def test_long_google_maps_url_is_cleaned(self):
        cleaned = clean_google_maps_url(
            "https://www.google.com/maps/place/Monas/@-6.1754,106.8272,17z"
            "?api=1&query=Monas&utm_source=share#details"
        )

        self.assertEqual(
            cleaned,
            "https://www.google.com/maps/place/Monas/@-6.1754,106.8272,17z?api=1&query=Monas",
        )

    def test_non_maps_and_non_google_urls_are_rejected(self):
        with self.assertRaises(ValueError):
            clean_google_maps_url("https://example.com/maps/place/Monas")
        with self.assertRaises(ValueError):
            clean_google_maps_url("https://www.google.com/search?q=Monas")

    def test_location_card_markup_is_sanitized_and_preserved(self):
        html = (
            '<a class="place-card extra" href="https://www.google.com/maps/place/Monas" '
            'target="_blank" rel="noopener noreferrer" onclick="bad()">'
            '<span class="place-card-icon">📍</span><span class="place-card-copy">'
            '<strong>Monas</strong><small>Buka lokasi di Google Maps ↗</small></span></a>'
        )
        cleaned = sanitize_editor_html(html)

        self.assertNotIn("onclick", cleaned)
        self.assertNotIn('class="place-card extra"', cleaned)
        self.assertIn('class="place-card-icon"', cleaned)
        self.assertNotIn("Buka lokasi di Google Maps", cleaned)
        self.assertIn("Open location in Google Maps", cleaned)

    @patch("blog.admin.clean_google_maps_url", return_value="https://www.google.com/maps/place/Monas")
    def test_admin_resolver_returns_cleaned_url(self, resolver):
        admin = get_user_model().objects.create_superuser(
            username="maps-admin", email="maps@example.com", password="strong-password"
        )
        self.client.force_login(admin)

        response = self.client.post(
            reverse("admin:blog_post_resolve_maps_url"),
            {"url": "https://maps.app.goo.gl/example"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["url"], "https://www.google.com/maps/place/Monas")
        resolver.assert_called_once_with("https://maps.app.goo.gl/example")

    def test_only_canonical_youtube_embed_is_allowed(self):
        src = "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ"
        html = sanitize_editor_html(f'<iframe src="{src}" class="youtube-embed" allowfullscreen></iframe>')
        self.assertIn(src, html)
        self.assertIn('class="youtube-embed"', html)
        for unsafe in ["https://evil.example/embed/dQw4w9WgXcQ", src + "?autoplay=1", "javascript:alert(1)", "https://www.youtube-nocookie.com.evil.test/embed/dQw4w9WgXcQ"]:
            cleaned = sanitize_editor_html(f'<iframe src="{unsafe}" srcdoc="bad" onload="bad" style="position:fixed"></iframe>')
            self.assertNotIn("src=", cleaned)
            self.assertNotIn("srcdoc", cleaned)
            self.assertNotIn("onload", cleaned)
            self.assertNotIn("style=", cleaned)


class LibraryDisplayLimitTests(TestCase):
    def test_library_renders_all_books_with_initial_section_limits(self):
        initial_reading = Book.objects.filter(status=Book.Status.READING).count()
        initial_finished = Book.objects.filter(status=Book.Status.FINISHED).count()
        initial_want = Book.objects.filter(status=Book.Status.WANT).count()

        for number in range(6):
            Book.objects.create(
                title=f"Reading Book {number}",
                author="Reader",
                status=Book.Status.READING,
                started_at=datetime.date(2026, 8, number + 1),
            )
        for number in range(5):
            Book.objects.create(
                title=f"Finished Book {number}",
                author="Reader",
                status=Book.Status.FINISHED,
                started_at=datetime.date(2026, 7, number + 1),
                finished_at=datetime.date(2026, 7, number + 10),
            )
            Book.objects.create(
                title=f"Wanted Book {number}",
                author="Reader",
                status=Book.Status.WANT,
            )

        response = self.client.get(reverse("blog:library"))

        self.assertEqual(len(response.context["reading_books"]), initial_reading + 6)
        self.assertEqual(len(response.context["finished_books"]), initial_finished + 5)
        self.assertEqual(len(response.context["want_books"]), initial_want + 5)
        self.assertEqual(
            response.context["stats"],
            {
                "read": initial_finished + 5,
                "reading": initial_reading + 6,
                "want": initial_want + 5,
            },
        )
        self.assertContains(response, 'data-page-size="2"')
        self.assertContains(response, 'data-page-size="4"', count=2)
        self.assertContains(response, "Show more", count=3)


class SearchTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        from django.contrib.auth import get_user_model

        author = get_user_model().objects.create_user(username="penulis")
        post = Post.objects.create(
            title="Belajar PostgreSQL",
            slug="belajar-postgresql",
            body="Catatan basis data",
            author=author,
            status=Post.Status.PUBLISHED,
        )
        post.tags.add(Tag.objects.create(name="Database"))
        Book.objects.create(title="Clean Code", author="Robert C. Martin", thoughts="Kode bersih")

    def test_search_finds_published_posts_and_books(self):
        post_response = self.client.get(reverse("blog:search"), {"q": "Database"})
        book_response = self.client.get(reverse("blog:search"), {"q": "Clean Code"})

        self.assertContains(post_response, "Belajar PostgreSQL")
        self.assertContains(book_response, "Clean Code")

    def test_search_pages_are_independent_and_keep_the_query(self):
        author = get_user_model().objects.get(username="penulis")
        for i in range(11):
            Post.objects.create(title=f"C++ & SQL {i:02}", author=author, status=Post.Status.PUBLISHED)
            Book.objects.create(title=f"C++ & SQL {i:02}", author="Example")
        Post.objects.create(title="C++ & SQL draft", author=author)
        url = reverse("blog:search")
        params = {"q": "C++ & SQL"}
        first = self.client.get(url, params)
        self.assertContains(first, "11 articles and 11 books found.")
        self.assertContains(first, 'class="post-card"', count=10)
        self.assertContains(first, 'class="search-book"', count=10)
        self.assertNotContains(first, "SQL draft")
        self.assertContains(first, "q=C%2B%2B%20%26%20SQL&amp;posts_page=2")
        second = self.client.get(url, {**params, "posts_page": 2})
        self.assertContains(second, 'class="post-card"', count=1)
        self.assertContains(second, 'class="search-book"', count=10)
        self.assertContains(second, "books_page=2&amp;posts_page=2#books")
        self.assertContains(second, "11 articles and 11 books found.")
        self.assertFalse(set(first.context["posts"]) & set(second.context["posts"]))
        last = self.client.get(url, {**params, "posts_page": "bad", "books_page": 999})
        self.assertContains(last, 'class="post-card"', count=10)
        self.assertContains(last, 'class="search-book"', count=1)
        self.assertContains(last, "books_page=1&amp;posts_page=1#books")

    def test_search_hides_pagination_without_additional_results(self):
        for term in ("Database", "Clean Code", "notfound", ""):
            response = self.client.get(reverse("blog:search"), {"q": term})
            self.assertEqual(response.status_code, 200)
            self.assertNotContains(response, 'class="search-pagination"')


class PublicCommentCopyTests(TestCase):
    def setUp(self):
        author = get_user_model().objects.create_user(username="comment-author")
        self.post = Post.objects.create(
            title="Commentable Post",
            slug="commentable-post",
            body="<p>Post body</p>",
            author=author,
            status=Post.Status.PUBLISHED,
        )

    def test_comment_section_uses_english_copy(self):
        response = self.client.get(self.post.get_absolute_url())

        self.assertContains(response, "Comments")
        self.assertContains(response, "No comments yet. Be the first to join the conversation.")
        self.assertContains(response, "Leave a comment")
        self.assertContains(response, "Post comment")
        self.assertContains(response, 'placeholder="Your name"')
        self.assertContains(response, 'placeholder="Write a comment…"')

    def test_post_date_uses_english_month_name(self):
        self.post.published_at = datetime.datetime(
            2026, 8, 21, 10, 0, tzinfo=datetime.timezone.utc
        )
        self.post.save(update_fields=["published_at"])

        response = self.client.get(self.post.get_absolute_url())

        self.assertContains(response, "August 21, 2026")
        self.assertNotContains(response, "Agustus")

    def test_public_post_uses_english_url_and_legacy_url_redirects(self):
        self.assertEqual(self.post.get_absolute_url(), "/posts/commentable-post/")

        response = self.client.get("/tulisan/commentable-post/")

        self.assertRedirects(
            response,
            "/posts/commentable-post/",
            status_code=301,
            fetch_redirect_response=False,
        )

    def test_post_edit_shortcut_is_visible_only_with_change_permission(self):
        public_response = self.client.get(self.post.get_absolute_url())
        self.assertNotContains(public_response, "Edit post")

        admin = get_user_model().objects.create_superuser(
            username="post-admin", email="post-admin@example.com", password="strong-password"
        )
        self.client.force_login(admin)
        admin_response = self.client.get(self.post.get_absolute_url())

        self.assertContains(admin_response, "Edit post")
        self.assertContains(admin_response, reverse("admin:blog_post_change", args=[self.post.pk]))

    def test_comment_submission_uses_english_moderation_notice(self):
        response = self.client.post(
            self.post.get_absolute_url(),
            {"name": "Reader", "email": "reader@example.com", "body": "A useful post."},
            follow=True,
        )

        self.assertContains(response, "Thank you. Your comment is awaiting approval.")
        self.assertNotContains(response, "A useful post.")
        self.assertEqual(response.redirect_chain[0][0], "/posts/commentable-post/#comments")


class ImageOptimizationTests(TestCase):
    def test_external_image_url_is_allowed_but_unsafe_protocol_is_removed(self):
        safe = sanitize_editor_html(
            '<img src="https://images.example.com/cover.jpg" alt="Cover" '
            'class="article-image image-medium" loading="lazy" referrerpolicy="no-referrer">'
        )
        unsafe = sanitize_editor_html('<img src="javascript:alert(1)" alt="Unsafe">')

        self.assertIn('src="https://images.example.com/cover.jpg"', safe)
        self.assertIn('referrerpolicy="no-referrer"', safe)
        self.assertNotIn("javascript:", unsafe)

    def test_uploaded_image_is_cropped_and_converted_to_webp(self):
        source = BytesIO()
        Image.new("RGB", (1200, 1200), "red").save(source, format="PNG")
        upload = SimpleUploadedFile("cover.png", source.getvalue(), content_type="image/png")

        optimized = optimize_uploaded_image(upload, (300, 424), "cover")

        with Image.open(optimized) as image:
            self.assertEqual(image.size, (300, 424))
            self.assertEqual(image.format, "WEBP")
        self.assertTrue(optimized.name.endswith("-cover.webp"))


class BookJournalEditorTests(TestCase):
    def test_empty_book_note_inline_starts_collapsed_until_added(self):
        admin = get_user_model().objects.create_superuser(
            username="note-admin", email="note-admin@example.com", password="strong-password"
        )
        book = Book.objects.create(title="Empty Notes", slug="empty-notes", author="Writer")
        self.client.force_login(admin)

        response = self.client.get(reverse("admin:blog_book_change", args=[book.pk]))

        self.assertNotContains(response, "Catatan buku: #1")
        self.assertContains(response, "Tambahkan Catatan buku lagi")
        self.assertNotContains(response, 'name="rating"')

    def test_existing_book_note_is_still_shown_in_admin(self):
        admin = get_user_model().objects.create_superuser(
            username="existing-note-admin",
            email="existing-note-admin@example.com",
            password="strong-password",
        )
        book = Book.objects.create(title="Saved Notes", slug="saved-notes", author="Writer")
        BookNote.objects.create(book=book, heading="Already saved", body="<p>Keep showing this.</p>")
        self.client.force_login(admin)

        response = self.client.get(reverse("admin:blog_book_change", args=[book.pk]))

        self.assertContains(response, "Already saved")

    def test_book_and_note_forms_use_medium_editor(self):
        self.assertIsInstance(BookAdminForm().fields["thoughts"].widget, MediumEditorWidget)
        note_widget = BookNoteAdminForm().fields["body"].widget
        self.assertIsInstance(note_widget, MediumEditorWidget)
        self.assertEqual(note_widget.variant, "compact")

    def test_book_dates_use_native_date_inputs(self):
        form = BookAdminForm()
        self.assertEqual(form.fields["started_at"].widget.input_type, "date")
        self.assertEqual(form.fields["finished_at"].widget.input_type, "date")
        self.assertEqual(form.fields["started_at"].widget.format, "%Y-%m-%d")

    def test_finished_date_cannot_precede_started_date(self):
        form = BookAdminForm(data={"language": "id",
            "title": "Invalid dates", "slug": "invalid-dates", "author": "Writer",
            "status": "finished", "progress": 100, "started_at": "2026-09-17",
            "finished_at": "2026-09-16", "thoughts": "", "lessons": "",
        })
        self.assertFalse(form.is_valid())
        self.assertIn("Tanggal selesai tidak boleh sebelum tanggal mulai.", form.errors["finished_at"])

    def test_book_and_note_html_is_sanitized(self):
        book_form = BookAdminForm(data={"language": "id",
            "title": "Safe Book",
            "slug": "safe-book",
            "author": "Writer",
            "status": "reading",
            "progress": 10,
            "current_chapter": "",
            "total_chapters": "",
            "started_at": "",
            "finished_at": "",
            "rating": "",
            "thoughts": '<h2>Insight</h2><script>alert(1)</script><p onclick="bad()">Safe</p>',
            "lessons": "One lesson",
        })
        self.assertTrue(book_form.is_valid(), book_form.errors)
        self.assertNotIn("<script", book_form.cleaned_data["thoughts"])
        self.assertNotIn("onclick", book_form.cleaned_data["thoughts"])

        book = Book.objects.create(title="Notes", slug="notes", author="Writer")
        note_form = BookNoteAdminForm(data={
            "book": book.pk,
            "heading": "Chapter 1",
            "body": '<p><strong>Useful</strong></p><img src="javascript:bad" onerror="bad()">',
            "order": 1,
        })
        self.assertTrue(note_form.is_valid(), note_form.errors)
        cleaned = note_form.cleaned_data["body"]
        self.assertIn("<strong>Useful</strong>", cleaned)
        self.assertNotIn("javascript:", cleaned)
        self.assertNotIn("onerror", cleaned)

    def test_book_detail_renders_saved_rich_text_formatting(self):
        staff = get_user_model().objects.create_user(username="book-editor", is_staff=True)
        book = Book.objects.create(
            title="Formatted Journal",
            slug="formatted-journal",
            author="Writer",
            thoughts=(
                '<p><em>A highlighted thought</em></p>'
                '<img src="/media/posts/example.webp" alt="Example" '
                'class="article-image image-small" loading="lazy">'
            ),
        )
        BookNote.objects.create(
            book=book,
            heading="Chapter 2",
            body="<blockquote>A useful note</blockquote>",
        )
        self.client.force_login(staff)

        response = self.client.get(book.get_absolute_url())

        self.assertContains(response, "<em>A highlighted thought</em>", html=True)
        self.assertContains(response, 'class="article-image image-small"')
        self.assertContains(response, "<blockquote>A useful note</blockquote>", html=True)

    def test_public_book_detail_hides_complete_notes(self):
        book = Book.objects.create(title="Private Journal", slug="private-journal", author="Writer")
        BookNote.objects.create(
            book=book,
            heading="A private chapter",
            body="<p>This complete note must not be sent to public visitors.</p>",
        )

        response = self.client.get(book.get_absolute_url())

        self.assertContains(response, "My Notes")
        self.assertContains(response, "A private chapter")
        self.assertContains(response, 'class="private-notes-blur"')
        self.assertNotContains(response, "This complete note must not be sent")

    def test_finished_admin_form_sets_progress_without_changing_chapters(self):
        for status, expected in [("finished", 100), ("reading", 28)]:
            form = BookAdminForm(data={"language": "id",
                "title": "Progress test", "slug": "progress-test", "author": "Writer",
                "status": status, "progress": 28, "current_chapter": 3, "total_chapters": 10,
            })
            self.assertTrue(form.is_valid(), form.errors)
            book = form.save(commit=False)
            self.assertEqual(book.progress, expected)
            self.assertEqual((book.current_chapter, book.total_chapters), (3, 10))

    def test_public_notes_visibility_can_be_toggled(self):
        book = Book.objects.create(title="Mixed notes", slug="mixed-notes", author="Writer")
        note = BookNote.objects.create(book=book, heading="Public chapter", body="<p>Public content</p>", is_public=True)
        BookNote.objects.create(book=book, heading="Secret chapter", body="<p>Secret content</p>")
        self.assertIn("is_public", BookNoteAdminForm().fields)
        response = self.client.get(book.get_absolute_url())
        self.assertContains(response, "Public content")
        self.assertContains(response, "Secret chapter")
        self.assertContains(response, 'class="private-notes-blur"', count=1)
        self.assertNotContains(response, "Secret content")
        note.is_public = False
        note.save()
        self.assertNotContains(self.client.get(book.get_absolute_url()), "Public content")

    def test_staff_can_view_complete_book_notes(self):
        staff = get_user_model().objects.create_user(username="staff-reader", is_staff=True)
        book = Book.objects.create(title="Staff Journal", slug="staff-journal", author="Writer")
        BookNote.objects.create(book=book, heading="Visible to staff", body="<p>Complete staff note.</p>")
        self.client.force_login(staff)

        response = self.client.get(book.get_absolute_url())

        self.assertContains(response, "Visible to staff")
        self.assertContains(response, "Complete staff note.")
        self.assertNotContains(response, "Only the admin can view the full notes.")

    def test_book_edit_shortcut_is_visible_only_with_change_permission(self):
        book = Book.objects.create(title="Editable Book", slug="editable-book", author="Writer")
        public_response = self.client.get(book.get_absolute_url())
        self.assertNotContains(public_response, "Edit book")

        admin = get_user_model().objects.create_superuser(
            username="book-admin", email="book-admin@example.com", password="strong-password"
        )
        self.client.force_login(admin)
        admin_response = self.client.get(book.get_absolute_url())

        self.assertContains(admin_response, "Edit book")
        self.assertContains(admin_response, reverse("admin:blog_book_change", args=[book.pk]))


class ArticleImageUploadTests(TestCase):
    def setUp(self):
        self.media_directory = TemporaryDirectory()
        self.settings_override = self.settings(MEDIA_ROOT=self.media_directory.name)
        self.settings_override.enable()
        self.user = get_user_model().objects.create_superuser(
            username="editor", email="editor@example.com", password="rahasia-kuat"
        )

    def tearDown(self):
        self.settings_override.disable()
        self.media_directory.cleanup()

    def test_staff_upload_is_compressed_and_saved_as_webp(self):
        source = BytesIO()
        Image.new("RGB", (2400, 1200), "blue").save(source, format="PNG")
        upload = SimpleUploadedFile("artikel.png", source.getvalue(), content_type="image/png")
        self.client.force_login(self.user)

        response = self.client.post(reverse("admin:blog_post_upload_image"), {"image": upload})

        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertTrue(result["url"].endswith(".webp"))
        stored_path = Path(self.media_directory.name) / result["url"].removeprefix("/media/")
        with Image.open(stored_path) as image:
            self.assertEqual(image.format, "WEBP")
            self.assertEqual(image.size, (1600, 800))

    def test_upload_requires_staff_login(self):
        response = self.client.post(reverse("admin:blog_post_upload_image"))
        self.assertEqual(response.status_code, 302)

    def test_post_form_keeps_safe_image_attributes_only(self):
        form = PostAdminForm(data={
            "language": "id",
            "title": "Artikel bergambar",
            "slug": "artikel-bergambar",
            "excerpt": "",
            "body": '<p><b>Tebal</b> dan <i>miring</i></p><img src="/media/posts/example.webp" alt="Contoh" class="article-image image-medium" loading="lazy" width="800" height="600" onclick="alert(1)" style="position:fixed">',
            "tags_input": "",
            "author": self.user.pk,
            "status": "draft",
            "published_at": "",
        })

        self.assertTrue(form.is_valid(), form.errors)
        cleaned = form.cleaned_data["body"]
        self.assertIn("<b>Tebal</b>", cleaned)
        self.assertIn("<i>miring</i>", cleaned)
        self.assertIn('class="article-image image-medium"', cleaned)
        self.assertNotIn("onclick", cleaned)
        self.assertNotIn("style=", cleaned)


class HtmlSourceEditorTests(TestCase):
    def test_source_toggle_is_available_in_both_widget_variants(self):
        for variant in ("default", "compact"):
            html = MediumEditorWidget(variant=variant).render("body", "<p>Text</p>")
            self.assertIn('data-html-toggle', html)
            self.assertIn('aria-label="Kode HTML"', html)
            self.assertIn('&lt;p&gt;Text&lt;/p&gt;', html)

    def test_post_source_edits_are_sanitized_and_persisted(self):
        author = get_user_model().objects.create_user(username="source-editor")
        form = PostAdminForm(data={
            "language": "id",
            "title": "HTML edit", "slug": "html-edit", "author": author.pk,
            "status": "draft", "body": '<h2>Edited</h2><p onclick="bad()">Keep</p><img src="javascript:bad()" onerror="bad()">',
        })
        self.assertTrue(form.is_valid(), form.errors)
        post = form.save()
        post.refresh_from_db()
        self.assertIn("<h2>Edited</h2>", post.body)
        self.assertNotIn("onclick", post.body)
        self.assertNotIn("onerror", post.body)
        self.assertNotIn("javascript:", post.body)


class FloatingPostActionsTests(TestCase):
    def test_add_and_change_keep_original_save_actions(self):
        user = get_user_model().objects.create_superuser(username="floating-editor", password="test-password")
        self.client.force_login(user)
        post = Post.objects.create(title="Draft", slug="floating-draft", body="<p>Text</p>", author=user)
        for url in (reverse("admin:blog_post_add"), reverse("admin:blog_post_change", args=[post.pk])):
            response = self.client.get(url)
            self.assertContains(response, "blog/admin/form-actions.css")
            for action in ("_save", "_addanother", "_continue"):
                self.assertContains(response, f'name="{action}"', count=1)
        book = Book.objects.create(title="Book", author="Writer")
        for url in (reverse("admin:blog_book_add"), reverse("admin:blog_book_change", args=[book.pk])):
            response = self.client.get(url)
            self.assertContains(response, "blog/admin/book.css")
            self.assertContains(response, "blog/admin/form-actions.css")
            for action in ("_save", "_addanother", "_continue"):
                self.assertContains(response, f'name="{action}"', count=1)
        for model, obj in (("post", post), ("book", book)):
            response = self.client.get(reverse(f"admin:blog_{model}_change", args=[obj.pk]))
            self.assertContains(response, reverse(f"admin:blog_{model}_delete", args=[obj.pk]))


class DetailMetadataTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="seo-author", is_staff=True)
        self.post = Post.objects.create(
            title="Judul artikel", slug="seo-post", author=self.user,
            status=Post.Status.PUBLISHED, excerpt="Ringkasan pilihan", body="<p>Isi artikel</p>",
        )
        self.book = Book.objects.create(title="Buku pilihan", author="Penulis", thoughts="<p>Pemikiran publik</p>")

    def metadata(self, response):
        from html.parser import HTMLParser

        class HeadParser(HTMLParser):
            def __init__(self):
                super().__init__()
                self.descriptions = []
                self.canonicals = []

            def handle_starttag(self, tag, attrs):
                attrs = dict(attrs)
                if tag == "meta" and attrs.get("name") == "description":
                    self.descriptions.append(attrs["content"])
                if tag == "link" and attrs.get("rel") == "canonical":
                    self.canonicals.append(attrs["href"])

        parser = HeadParser()
        parser.feed(response.content.decode().split("</head>")[0])
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(parser.descriptions), 1)
        self.assertEqual(len(parser.canonicals), 1)
        return parser.descriptions[0], parser.canonicals[0]

    def test_detail_metadata_uses_public_origin_without_query_parameters(self):
        with self.settings(SITE_URL="https://donysnotebook.page/"):
            for obj, expected in ((self.post, "Ringkasan pilihan"), (self.book, "Pemikiran publik")):
                result = self.metadata(self.client.get(obj.get_absolute_url() + "?utm_source=test&page=2"))
                self.assertEqual(result, (expected, "https://donysnotebook.page" + obj.get_absolute_url()))
        with self.settings(SITE_URL="https://example.org"):
            self.assertEqual(self.metadata(self.client.get(self.post.get_absolute_url()))[1], "https://example.org/posts/seo-post/")

    def test_post_fallback_strips_html_decodes_entities_and_normalizes_spaces(self):
        self.post.excerpt = "  "
        self.post.body = '<p>Halo <strong>dunia</strong> &amp; buku.</p><p>Baris\nbaru.</p><script>secret()</script>'
        self.post.save()
        self.assertEqual(self.metadata(self.client.get(self.post.get_absolute_url()))[0], "Halo dunia & buku. Baris baru.")
        self.post.body = '<p>&nbsp;<br></p><img src="/example.webp">'
        self.post.save()
        self.assertEqual(self.metadata(self.client.get(self.post.get_absolute_url()))[0], self.post.title)

    def test_description_is_escaped_and_limited(self):
        self.post.excerpt = 'Kutipan " onclick="bad() & <b>aman</b>'
        self.post.save()
        response = self.client.get(self.post.get_absolute_url())
        self.assertEqual(self.metadata(response)[0], 'Kutipan " onclick="bad() & aman')
        self.assertContains(response, '&quot; onclick=&quot;bad() &amp; aman')
        self.post.excerpt = "Kata panjang " * 24
        self.post.save()
        text = self.metadata(self.client.get(self.post.get_absolute_url()))[0]
        self.assertEqual(len(text), 160)
        self.assertTrue(text.endswith("…"))

    def test_book_fallback_never_uses_private_notes_even_for_staff(self):
        BookNote.objects.create(book=self.book, heading="Privat", body="RAHASIA CATATAN", is_public=False)
        self.book.thoughts = "<p><br></p>"
        self.book.lessons = "Pelajaran satu\nPelajaran dua"
        self.book.save()
        self.assertEqual(self.metadata(self.client.get(self.book.get_absolute_url()))[0], "Pelajaran satu Pelajaran dua")
        self.book.lessons = ""
        self.book.save()
        for authenticated in (False, True):
            if authenticated:
                self.client.force_login(self.user)
            text = self.metadata(self.client.get(self.book.get_absolute_url()))[0]
            self.assertEqual(text, "Buku pilihan — Penulis. Jurnal bacaan di Dony’s Notebook.")
            self.assertNotIn("RAHASIA", text)

    def test_draft_and_missing_pages_do_not_expose_detail_metadata(self):
        self.post.status = Post.Status.DRAFT
        self.post.save()
        for url in (self.post.get_absolute_url(), "/library/missing-book/"):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 404)
            self.assertNotIn(b'name="description"', response.content)
            self.assertNotIn(b'rel="canonical"', response.content)


class SitemapTests(TestCase):
    def setUp(self):
        # Remove migration seed books only inside the isolated test transaction.
        Book.objects.all().delete()

    def sitemap_locations(self):
        from xml.etree import ElementTree
        response = self.client.get('/sitemap.xml?utm_source=test')
        self.assertEqual(response.status_code, 200)
        self.assertIn('application/xml', response['Content-Type'])
        root = ElementTree.fromstring(response.content)
        ns = {'s': 'http://www.sitemaps.org/schemas/sitemap/0.9'}
        return response, root, ns, [node.text for node in root.findall('s:url/s:loc', ns)]

    def test_empty_sitemap_contains_only_public_landing_pages(self):
        with self.settings(SITE_URL='https://donysnotebook.page/'):
            _, _, _, urls = self.sitemap_locations()
        self.assertEqual(set(urls), {
            'https://donysnotebook.page/', 'https://donysnotebook.page/library/',
            'https://donysnotebook.page/reading/', 'https://donysnotebook.page/vocabulary/',
        })
        self.assertEqual(len(urls), 4)

    def test_published_posts_books_and_status_transitions(self):
        user = get_user_model().objects.create_user(username='sitemap-author')
        post = Post.objects.create(title='Post', slug='sitemap-post', body='Isi', author=user)
        book = Book.objects.create(title='Buku', author='Penulis')
        BookNote.objects.create(book=book, heading='Privat', body='RAHASIA', is_public=False)
        with self.settings(SITE_URL='https://example.org/'):
            response, _, _, urls = self.sitemap_locations()
            self.assertIn('https://example.org' + book.get_absolute_url(), urls)
            self.assertNotIn('https://example.org' + post.get_absolute_url(), urls)
            self.assertNotContains(response, 'RAHASIA')
            post.status = Post.Status.PUBLISHED
            post.save()
            _, root, ns, urls = self.sitemap_locations()
            self.assertEqual(len(urls), 6)
            post_url = 'https://example.org' + post.get_absolute_url()
            self.assertIn(post_url, urls)
            entry = next(node for node in root.findall('s:url', ns) if node.find('s:loc', ns).text == post_url)
            self.assertEqual(entry.find('s:lastmod', ns).text, post.updated_at.date().isoformat())
            for url in urls:
                from urllib.parse import urlsplit
                self.assertEqual(self.client.get(urlsplit(url).path).status_code, 200)
            post.status = Post.Status.DRAFT
            post.save()
            book.delete()
            _, _, _, urls = self.sitemap_locations()
            self.assertEqual(len(urls), 4)

    def test_robots_advertises_sitemap_using_public_origin(self):
        with self.settings(SITE_URL='https://example.org/'):
            response = self.client.get('/robots.txt')
        self.assertEqual(response.status_code, 200)
        self.assertIn('text/plain', response['Content-Type'])
        self.assertEqual(response.content.decode(),
                         'User-agent: *\nDisallow: /admin/\nSitemap: https://example.org/sitemap.xml\n')


class PostLanguageSlugTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser(username='slug-editor', password='test')
        self.post = Post.objects.create(title='Judul lama', slug='judul-lama', author=self.user, status='published', body='<p>Isi</p>')

    def form(self, **overrides):
        data = dict(title=self.post.title, slug=self.post.slug, language=self.post.language,
                    author=self.user.pk, status=self.post.status, body=self.post.body)
        data.update(overrides)
        return PostAdminForm(data=data, instance=self.post)

    def test_language_validation_rendering_and_admin_fields(self):
        self.assertEqual(self.post.language, 'id')
        for language in ['en', 'id']:
            form = self.form(language=language)
            self.assertTrue(form.is_valid(), form.errors)
            self.post = form.save()
            self.assertContains(self.client.get(self.post.get_absolute_url()), f'<html lang="{language}">')
        form = self.form(language='xx')
        self.assertFalse(form.is_valid())
        self.assertIn('language', form.errors)
        self.client.force_login(self.user)
        for url in [reverse('admin:blog_post_add'), reverse('admin:blog_post_change', args=[self.post.pk])]:
            response = self.client.get(url)
            self.assertContains(response, 'id_language')
            self.assertContains(response, 'blog/admin/post.js')
            self.assertContains(response, 'blog/admin/post.css')

    def test_form_auto_manual_and_no_change(self):
        form = self.form(title='Judul Baru')
        self.assertTrue(form.is_valid(), form.errors)
        self.post = form.save()
        self.assertEqual(self.post.slug, 'judul-baru')
        form = self.form(title='Judul Berikutnya', slug='pilihan-manual')
        self.assertTrue(form.is_valid(), form.errors)
        self.post = form.save()
        self.assertEqual(self.post.slug, 'pilihan-manual')
        form = self.form()
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.save().slug, 'pilihan-manual')
        form = self.form(title='Judul Kosong Slug', slug='')
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.save().slug, 'judul-kosong-slug')

    def test_invalid_and_reserved_slugs(self):
        other = Post.objects.create(title='Other', slug='reserved', author=self.user, body='Isi')
        other.slug = 'current'
        other.save()
        for slug in ['reserved', 'current', 'a' * 241, 'invalid slug']:
            form = self.form(slug=slug)
            self.assertFalse(form.is_valid(), slug)
            self.assertIn('slug', form.errors)
        form = self.form(title='!!!', slug='')
        self.assertFalse(form.is_valid())
        self.assertIn('slug', form.errors)
        from django.core.exceptions import ValidationError
        self.post.slug = 'reserved'
        with self.assertRaises(ValidationError):
            self.post.save()
        self.post.refresh_from_db()
        self.assertEqual(self.post.slug, 'judul-lama')

    def test_history_redirects_directly_and_disallows_drafts(self):
        urls = [self.post.get_absolute_url()]
        for title in ['Judul Baru', 'Judul Ketiga']:
            self.post.title = title
            self.post.save(update_fields=['title'])
            urls.append(self.post.get_absolute_url())
        for url in urls[:-1]:
            self.assertRedirects(self.client.get(url), urls[-1], status_code=301)
        self.assertContains(self.client.get(urls[-1]), f'href="https://donysnotebook.page{urls[-1]}"')
        sitemap = self.client.get('/sitemap.xml')
        self.assertContains(sitemap, urls[-1])
        for url in urls[:-1]:
            self.assertNotContains(sitemap, url)
        self.post.slug = 'judul-lama'
        self.post.save()
        self.assertRedirects(self.client.get(urls[-1]), urls[0], status_code=301)
        self.post.status = 'draft'
        self.post.save(update_fields=['status'])
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 404)
        self.post.status = 'published'
        self.post.save()
        self.assertRedirects(self.client.get(urls[-1]), urls[0], status_code=301)

    def test_admin_save_persists_language_slug_and_redirect(self):
        self.client.force_login(self.user)
        url = reverse('admin:blog_post_change', args=[self.post.pk])
        response = self.client.post(url, {
            'title': 'Judul dari admin', 'slug': 'judul-lama', 'language': 'en',
            'author': self.user.pk, 'status': 'published', 'body': '<p>Isi</p>',
            '_save': 'Simpan',
        })
        self.assertEqual(response.status_code, 302)
        self.post.refresh_from_db()
        self.assertEqual((self.post.slug, self.post.language), ('judul-dari-admin', 'en'))
        self.assertRedirects(self.client.get('/posts/judul-lama/'), self.post.get_absolute_url(), status_code=301)


from django.test import TransactionTestCase


class PostLanguageMigrationTests(TransactionTestCase):
    def test_existing_posts_keep_english_and_reserve_current_slug(self):
        from django.db import connection
        from django.db.migrations.executor import MigrationExecutor
        executor = MigrationExecutor(connection)
        latest = executor.loader.graph.leaf_nodes()
        old_target = [('blog', '0011_booknote_is_public')]
        try:
            executor.migrate(old_target)
            old_apps = executor.loader.project_state(old_target).apps
            user = old_apps.get_model('auth', 'User').objects.create(username='migration-author')
            post = old_apps.get_model('blog', 'Post').objects.create(
                title='Existing', slug='existing-slug', body='Content', author_id=user.pk,
            )
            executor = MigrationExecutor(connection)
            executor.migrate(latest)
            migrated = Post.objects.get(pk=post.pk)
            self.assertEqual(migrated.language, 'en')
            self.assertTrue(migrated.slug_history.filter(slug='existing-slug').exists())
            new_post = Post.objects.create(title='New', slug='new-post', body='Isi', author_id=user.pk)
            self.assertEqual(new_post.language, 'id')
        finally:
            MigrationExecutor(connection).migrate(latest)


class BookLanguageTests(TestCase):
    def test_language_choices_persist_and_render_in_both_directions(self):
        book = Book.objects.create(title='Language book', author='Writer')
        self.assertEqual(book.language, 'id')
        for language in ['en', 'id']:
            form = BookAdminForm(data={
                'title': book.title, 'slug': book.slug, 'author': book.author,
                'language': language, 'status': 'want', 'progress': 0,
            }, instance=book)
            self.assertTrue(form.is_valid(), form.errors)
            book = form.save()
            book.refresh_from_db()
            self.assertEqual(book.language, language)
            self.assertContains(self.client.get(book.get_absolute_url()), f'<html lang="{language}">')
        form = BookAdminForm(data={
            'title': book.title, 'slug': book.slug, 'author': book.author,
            'language': 'xx', 'status': 'want', 'progress': 0,
        }, instance=book)
        self.assertFalse(form.is_valid())
        self.assertIn('language', form.errors)

    def test_admin_add_and_change_expose_language(self):
        user = get_user_model().objects.create_superuser(username='book-language', password='test')
        self.client.force_login(user)
        book = Book.objects.create(title='Test language', author='Writer')
        for url in [reverse('admin:blog_book_add'), reverse('admin:blog_book_change', args=[book.pk])]:
            response = self.client.get(url)
            self.assertContains(response, 'id_language')
            self.assertContains(response, '<option value="id" selected>Indonesia</option>', html=True)
            self.assertContains(response, '<option value="en">Inggris</option>', html=True)


class BookLanguageMigrationTests(TransactionTestCase):
    def test_existing_books_keep_english(self):
        from django.db import connection
        from django.db.migrations.executor import MigrationExecutor
        executor = MigrationExecutor(connection)
        latest = executor.loader.graph.leaf_nodes()
        old = [('blog', '0012_post_language_postslug')]
        try:
            executor.migrate(old)
            apps = executor.loader.project_state(old).apps
            book = apps.get_model('blog', 'Book').objects.create(title='Old book', slug='old-language-book', author='Writer')
            MigrationExecutor(connection).migrate(latest)
            self.assertEqual(Book.objects.get(pk=book.pk).language, 'en')
            self.assertEqual(Book.objects.create(title='New book', author='Writer').language, 'id')
        finally:
            MigrationExecutor(connection).migrate(latest)


class InlineCodeTests(TestCase):
    def test_inline_code_sanitization_persistence_and_public_rendering(self):
        from .forms import sanitize_editor_html
        content = '<p>Jalankan <code onclick="bad()">docker compose up</code> sekarang.</p>'
        expected = '<p>Jalankan <code>docker compose up</code> sekarang.</p>'
        self.assertEqual(sanitize_editor_html(content), expected)
        user = get_user_model().objects.create_user(username='inline-code')
        post_form = PostAdminForm(data=dict(title='Inline', slug='inline', language='id', author=user.pk, status='published', body=content))
        self.assertTrue(post_form.is_valid(), post_form.errors)
        post = post_form.save()
        self.assertEqual(post.body, expected)
        self.assertContains(self.client.get(post.get_absolute_url()), expected, html=True)
        book_form = BookAdminForm(data=dict(title='Inline book', author='Writer', language='id', status='want', progress=0, thoughts=content))
        self.assertTrue(book_form.is_valid(), book_form.errors)
        book = book_form.save()
        note_form = BookNoteAdminForm(data=dict(book=book.pk, heading='Note', body=content, is_public=True, order=0))
        self.assertTrue(note_form.is_valid(), note_form.errors)
        note = note_form.save()
        self.assertEqual(note.body, expected)
        self.assertContains(self.client.get(book.get_absolute_url()), expected, count=2, html=True)
        for variant in ['default', 'compact']:
            self.assertIn('data-inline-code', MediumEditorWidget(variant=variant).render('body', ''))


class TableEditorTests(TestCase):
    def test_table_survives_forms_and_public_rendering_safely(self):
        markup = '<table onclick="bad()"><thead><tr><th style="color:red">Command</th></tr></thead><tbody><tr><td onmouseover="bad()"><code>docker</code></td></tr></tbody></table>'
        safe = '<table><thead><tr><th>Command</th></tr></thead><tbody><tr><td><code>docker</code></td></tr></tbody></table>'
        self.assertEqual(sanitize_editor_html(markup), safe)
        user = get_user_model().objects.create_user(username='table-author')
        form = PostAdminForm(data=dict(title='Table post', slug='table-post', language='id', author=user.pk, status='published', body=markup))
        self.assertTrue(form.is_valid(), form.errors)
        post = form.save()
        self.assertEqual(post.body, safe)
        self.assertContains(self.client.get(post.get_absolute_url()), safe, html=True)
        form = BookAdminForm(data=dict(title='Table book', author='Writer', language='id', status='want', progress=0, thoughts=markup))
        self.assertTrue(form.is_valid(), form.errors)
        book = form.save()
        form = BookNoteAdminForm(data=dict(book=book.pk, heading='Table note', body=markup, is_public=True, order=0))
        self.assertTrue(form.is_valid(), form.errors)
        note = form.save()
        self.assertEqual(note.body, safe)
        self.assertContains(self.client.get(book.get_absolute_url()), safe, count=2, html=True)
        note.is_public = False
        note.save()
        self.assertContains(self.client.get(book.get_absolute_url()), safe, count=1, html=True)


class TableIconTests(TestCase):
    def test_table_button_has_accessible_svg_for_both_editor_variants(self):
        from html.parser import HTMLParser
        class Parser(HTMLParser):
            def __init__(self):
                super().__init__()
                self.inside = False
                self.icon = False
                self.label = None
                self.text = ''
            def handle_starttag(self, tag, attrs):
                attrs = dict(attrs)
                if tag == 'button' and 'data-table' in attrs:
                    self.inside = True
                    self.label = attrs.get('aria-label')
                if self.inside and tag == 'svg':
                    self.icon = attrs.get('aria-hidden') == 'true'
            def handle_endtag(self, tag):
                if tag == 'button': self.inside = False
            def handle_data(self, data):
                if self.inside: self.text += data.strip()
        for variant in ['default', 'compact']:
            parser = Parser()
            parser.feed(MediumEditorWidget(variant=variant).render('body', ''))
            self.assertTrue(parser.icon)
            self.assertEqual(parser.label, 'Sisipkan tabel')
            self.assertEqual(parser.text, '')


class MergedTableTests(TestCase):
    def test_bounded_spans_survive_sanitizing_persistence_and_rendering(self):
        safe = '<table><tbody><tr><td colspan="2" rowspan="2">A<br>B</td></tr><tr></tr></tbody></table>'
        self.assertEqual(sanitize_editor_html(safe), safe)
        for invalid in ['0', '-1', '21', '10000', '2.5', 'bad']:
            html = sanitize_editor_html(f'<table><tr><td colspan="{invalid}" rowspan="{invalid}" onclick="bad()">A</td></tr></table>')
            self.assertNotIn('colspan', html)
            self.assertNotIn('rowspan', html)
            self.assertNotIn('onclick', html)
        user = get_user_model().objects.create_user(username='merged-author')
        form = PostAdminForm(data=dict(title='Merged', slug='merged', language='id', author=user.pk, status='published', body=safe))
        self.assertTrue(form.is_valid(), form.errors)
        post = form.save()
        self.assertContains(self.client.get(post.get_absolute_url()), safe, html=True)
        form = BookAdminForm(data=dict(title='Merged book', author='Writer', language='id', status='want', progress=0, thoughts=safe))
        self.assertTrue(form.is_valid(), form.errors)
        book = form.save()
        form = BookNoteAdminForm(data=dict(book=book.pk, heading='Merged note', body=safe, is_public=True, order=0))
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        self.assertContains(self.client.get(book.get_absolute_url()), safe, count=2, html=True)
