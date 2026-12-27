from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("blog", "0017_verify_book_authors")]

    operations = [
        migrations.AddField(
            model_name="author",
            name="photo",
            field=models.ImageField(blank=True, upload_to="authors/", verbose_name="foto penulis"),
        ),
    ]
