import json
from importlib import import_module
from types import SimpleNamespace

from django.apps import apps
from django.core.exceptions import ValidationError
from django.db import connection
from django.test import TestCase

from .models import Author, AuthorSource, Book, BookAuthor
from .test_helpers import create_book


migration = import_module("blog.migrations.0019_author_biographies")


class BiographyTests(TestCase):
    def fill(self):
        migration.fill_biographies(apps, SimpleNamespace(connection=connection))

    def test_complete_catalogue_and_shared_books(self):
        data = json.loads(migration.DATA.read_text(encoding="utf-8"))
        self.assertEqual(len(data), 20)
        existing = list(Book.objects.values())
        for slug, entry in data.items():
            author = Author.objects.create(name=entry["name"])
            self.assertEqual(author.slug, slug)
            for title in entry["titles"]:
                book, _ = Book.objects.get_or_create(title=title, defaults={"status": "finished"})
                BookAuthor.objects.create(book=book, author=author, position=book.credits.count() + 1)
        self.assertEqual(Book.objects.filter(status="finished").count(), 22)
        self.fill()
        self.fill()
        self.assertEqual(list(Book.objects.exclude(status="finished").values()), existing)
        self.assertFalse(Author.objects.exclude(slug__in=data).exclude(biography="").exists())
        for author in Author.objects.filter(slug__in=data).prefetch_related("sources"):
            with self.subTest(slug=author.slug):
                entry = data[author.slug]
                self.assertEqual(author.biography, entry["biography"])
                self.assertIn(len(author.biography.split()), range(100, 151))
                self.assertIn(len(author.biography.split("\n\n")), (2, 3))
                self.assertTrue(entry["sources"])
                self.assertEqual(list(author.sources.values("label", "url")), entry["sources"])
                for source in author.sources.all():
                    source.full_clean()

    def test_status_identity_and_existing_content(self):
        book = create_book(title="Animal Farm", author="George Orwell")
        author = book.authors.get()
        for status in (Book.Status.WANT, Book.Status.READING, Book.Status.FAVORITE):
            book.status = status
            book.save()
            self.fill()
            author.refresh_from_db()
            self.assertFalse(author.biography or author.sources.exists())
        book.status = Book.Status.FINISHED
        book.title = "Lain"
        book.save()
        self.fill()
        author.refresh_from_db()
        self.assertFalse(author.biography)
        book.title = "Animal Farm"
        book.save()
        author.biography = "Tulisan lama"
        author.save()
        author.sources.create(label="Lama", url="https://example.org/")
        self.fill()
        author.refresh_from_db()
        self.assertEqual(author.biography, "Tulisan lama")
        self.assertEqual(author.sources.get().label, "Lama")
        author.biography = "  "
        author.save()
        other = Author.objects.create(name=author.name)
        BookAuthor.objects.create(book=book, author=other, position=2)
        with self.assertWarnsRegex(UserWarning, "tidak pasti"):
            self.fill()
        author.refresh_from_db()
        self.assertEqual(author.biography, "  ")
        self.assertFalse(other.sources.exists())
        other.name = "Penulis lain"
        other.save()
        self.fill()
        author.refresh_from_db()
        self.assertIn("George Orwell", author.biography)
        self.assertEqual(author.sources.count(), 2)

    def test_public_sources_are_safe_and_separate(self):
        author = Author.objects.create(name="Penulis", biography="Teks <b>lama</b>")
        url = author.get_absolute_url()
        self.assertNotContains(self.client.get(url), "author-sources")
        source = AuthorSource(author=author, label="Buruk", url="javascript:alert(1)")
        with self.assertRaises(ValidationError):
            source.full_clean()
        source.save()
        self.assertNotContains(self.client.get(url), "author-sources")
        author.sources.create(label="A & B", url="https://example.org/buku")
        response = self.client.get(url)
        self.assertContains(response, '<a href="https://example.org/buku">A &amp; B</a>')
        self.assertNotContains(response, "javascript:alert")
        self.assertContains(response, "&lt;b&gt;lama&lt;/b&gt;")
        self.assertNotIn("example.org", response.context["meta_description"])
        author.biography = ""
        author.save()
        self.assertNotContains(self.client.get(url), "author-sources")
