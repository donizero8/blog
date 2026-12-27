import re

from django.db import migrations, models


def verify_authors(apps, schema_editor):
    db = schema_editor.connection.alias
    books = apps.get_model("blog", "Book").objects.using(db)
    for book in books.prefetch_related("credits__author").iterator(chunk_size=200):
        expected = list(dict.fromkeys(
            " ".join(part.split()).casefold()
            for part in re.split(r"[,&]", book.author) if part.strip()
        ))
        actual = [credit.author.name.casefold() for credit in book.credits.all()]
        if not expected or actual != expected:
            raise ValueError(f"Periksa relasi penulis buku {book.pk} sebelum menghapus kolom lama.")


def restore_names(apps, schema_editor):
    db = schema_editor.connection.alias
    books = apps.get_model("blog", "Book").objects.using(db)
    for book in books.prefetch_related("credits__author").iterator(chunk_size=200):
        names = ", ".join(credit.author.name for credit in book.credits.all())
        if len(names) > 160:
            raise ValueError(f"Nama penulis buku {book.pk} melebihi kapasitas kolom lama.")
        books.filter(pk=book.pk).update(author=names)


# Admin saves the parent before its inlines. Check the final transaction state
# and serialize concurrent removals on the same book.
REQUIRE_AUTHOR = """
CREATE FUNCTION blog_require_author() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE target_id bigint;
BEGIN
    IF TG_OP = 'INSERT' THEN
        target_id := NEW.id;
    ELSE
        target_id := OLD.book_id;
    END IF;
    PERFORM 1 FROM blog_book WHERE id = target_id FOR NO KEY UPDATE;
    IF FOUND AND NOT EXISTS (SELECT 1 FROM blog_bookauthor WHERE book_id = target_id) THEN
        RAISE EXCEPTION 'Buku % wajib memiliki penulis', target_id USING ERRCODE = '23514';
    END IF;
    RETURN NULL;
END;
$$;
CREATE CONSTRAINT TRIGGER book_requires_author AFTER INSERT ON blog_book
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION blog_require_author();
CREATE CONSTRAINT TRIGGER book_keeps_author AFTER DELETE OR UPDATE OF book_id ON blog_bookauthor
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION blog_require_author();
"""


class Migration(migrations.Migration):
    dependencies = [("blog", "0016_migrate_authors")]
    operations = [
        # Supply a temporary value when rolling back onto a populated table.
        migrations.AlterField(model_name="book", name="author",
                              field=models.CharField("penulis", max_length=160, default="")),
        migrations.RunPython(verify_authors, restore_names),
        migrations.RemoveField(model_name="book", name="author"),
        migrations.RunSQL(REQUIRE_AUTHOR, """
            DROP TRIGGER book_keeps_author ON blog_bookauthor;
            DROP TRIGGER book_requires_author ON blog_book;
            DROP FUNCTION blog_require_author();
        """),
    ]
