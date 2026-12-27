import json
import warnings
from pathlib import Path

from django.db import migrations


DATA = Path(__file__).with_name("data") / "0019_biographies.json"


def fill_biographies(apps, schema_editor):
    db = schema_editor.connection.alias
    authors = apps.get_model("blog", "Author").objects.using(db)
    books = apps.get_model("blog", "Book").objects.using(db)
    sources = apps.get_model("blog", "AuthorSource").objects.using(db)
    for slug, entry in json.loads(DATA.read_text(encoding="utf-8")).items():
        # The public catalogue spells Malcolm Gladwell's surname "Gladwel".
        # Match the recorded identity without renaming or merging any profile.
        eligible = books.filter(status="finished", title__in=entry["titles"])
        matches = list(authors.select_for_update().filter(
            name=entry["name"], pk__in=eligible.values("authors"),
        ))
        if not matches:
            if authors.filter(slug=slug).exclude(name=entry["name"]).exists():
                warnings.warn(f"Nama penulis tidak cocok, lewati {slug}.")
            continue
        if len(matches) != 1 or matches[0].slug != slug:
            warnings.warn(f"Profil penulis tidak pasti, lewati {slug}.")
            continue
        author = matches[0]
        if author.biography.strip():
            continue
        authors.filter(pk=author.pk).update(biography=entry["biography"])
        for source in entry["sources"]:
            sources.get_or_create(
                author_id=author.pk, url=source["url"], defaults={"label": source["label"]},
            )


class Migration(migrations.Migration):
    dependencies = [("blog", "0018_authorsource")]
    # Reversing must not erase later edits or sources entered by the owner.
    operations = [migrations.RunPython(fill_biographies, migrations.RunPython.noop)]
