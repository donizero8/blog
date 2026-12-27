import re
import warnings

from django.db import migrations
from django.utils.text import slugify


def migrate_authors(apps, schema_editor):
    db = schema_editor.connection.alias
    books = apps.get_model("blog", "Book").objects.using(db)
    authors = apps.get_model("blog", "Author").objects.using(db)
    credits = apps.get_model("blog", "BookAuthor").objects.using(db)
    by_name = {}
    # A partial rollback to 0015 retains profiles and their biographies.
    for author in authors.order_by("pk").iterator():
        by_name.setdefault(author.name.casefold(), author)
    linked_books = set(credits.values_list("book_id", flat=True))
    for book in books.order_by("pk").iterator():
        if book.pk in linked_books:
            continue  # 0017 still verifies these against the restored names.
        seen = set()
        for part in re.split(r"[,&]", book.author):
            name = " ".join(part.split())
            key = name.casefold()
            if not name or key in seen:
                warnings.warn(f"Buku {book.pk}: nama kosong atau berulang dilewati.")
                continue
            seen.add(key)
            if key not in by_name:
                base = slugify(name)[:160] or "penulis"
                slug = base
                suffix = 2
                while authors.filter(slug=slug).exists():
                    slug = f"{base}-{suffix}"
                    suffix += 1
                by_name[key] = authors.create(name=name, slug=slug)
            credits.create(book=book, author=by_name[key], position=len(seen))
        if not seen:
            raise ValueError(f"Buku {book.pk} tidak memiliki nama penulis yang valid.")


class Migration(migrations.Migration):
    dependencies = [("blog", "0015_authors")]
    operations = [migrations.RunPython(migrate_authors, migrations.RunPython.noop)]
