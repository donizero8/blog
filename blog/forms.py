import bleach
import re
from io import BytesIO
from pathlib import Path

from django import forms
from django.utils.text import slugify
from django.core.files.base import ContentFile
from PIL import Image, ImageOps

from .models import Author, Book, BookNote, Comment, Post, SiteProfile, Tag
from .widgets import BookCoverWidget, MediumEditorWidget, ProfileImageWidget, TagInputWidget

ALLOWED_TAGS = ["p", "br", "h2", "h3", "strong", "em", "b", "i", "u", "s", "a", "span", "small", "blockquote", "ul", "ol", "li", "pre", "code", "img", "iframe", "table", "thead", "tbody", "tfoot", "tr", "th", "td", "caption"]


def youtube_attributes(tag, name, value):
    if name == "src":
        return bool(re.fullmatch(r"https://www\.youtube-nocookie\.com/embed/[A-Za-z0-9_-]{11}", value))
    return (
        (name == "class" and value == "youtube-embed")
        or (name == "loading" and value == "lazy")
        or (name == "referrerpolicy" and value == "strict-origin-when-cross-origin")
        or name in ("title", "allowfullscreen")
    )


def anchor_attributes(tag, name, value):
    if name == "class":
        return value == "place-card"
    return name in ("href", "title", "target", "rel")


def span_attributes(tag, name, value):
    return name == "class" and value in ("place-card-icon", "place-card-copy")


def table_cell_attributes(tag, name, value):
    limits = {"colspan": 10, "rowspan": 20}
    return name in limits and bool(re.fullmatch(r"[1-9][0-9]?", value)) and int(value) <= limits[name]


def sanitize_editor_html(value):
    cleaned = bleach.clean(
        value,
        tags=ALLOWED_TAGS,
        attributes={
            "p": lambda tag, name, value: name == "data-vocabulary-id" and bool(re.fullmatch(r"[1-9][0-9]{0,17}", value)),
            "a": anchor_attributes,
            "span": span_attributes,
            "img": ["src", "alt", "class", "loading", "width", "height", "referrerpolicy"],
            "iframe": youtube_attributes,
            "td": table_cell_attributes,
            "th": table_cell_attributes,
        },
        protocols=["http", "https", "mailto"],
        strip=True,
    )
    # Apply before the browser requests the player, including older saved embeds.
    cleaned = re.sub(
        r'<iframe\b[^>]*>',
        lambda match: match.group(0) if 'referrerpolicy=' in match.group(0)
        else match.group(0)[:-1] + ' referrerpolicy="strict-origin-when-cross-origin">',
        cleaned,
    )
    # Keep legacy location cards consistent with the English public interface.
    return cleaned.replace(
        ">Buka lokasi di Google Maps ↗</small>",
        ">Open location in Google Maps ↗</small>",
    )


def optimize_uploaded_image(upload, size, suffix):
    if not upload or getattr(upload, "_committed", False):
        return upload
    upload.seek(0)
    with Image.open(upload) as source:
        image = ImageOps.exif_transpose(source)
        if image.mode in ("RGBA", "LA") or (image.mode == "P" and "transparency" in image.info):
            rgba = image.convert("RGBA")
            background = Image.new("RGB", rgba.size, "white")
            background.paste(rgba, mask=rgba.getchannel("A"))
            image = background
        else:
            image = image.convert("RGB")
        image = ImageOps.fit(image, size, method=Image.Resampling.LANCZOS)
        output = BytesIO()
        image.save(output, format="WEBP", quality=82, method=6, optimize=True)
    filename = f"{Path(upload.name).stem}-{suffix}.webp"
    return ContentFile(output.getvalue(), name=filename)


def optimize_article_image(upload):
    upload.seek(0)
    with Image.open(upload) as source:
        image = ImageOps.exif_transpose(source)
        if image.width * image.height > 25_000_000:
            raise ValueError("Resolusi gambar terlalu besar.")
        if image.mode not in ("RGB", "RGBA"):
            image = image.convert("RGBA" if "transparency" in image.info else "RGB")
        image.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
        width, height = image.size
        output = BytesIO()
        image.save(output, format="WEBP", quality=82, method=6, optimize=True)
    return ContentFile(output.getvalue(), name="article-image.webp"), width, height

class PostAdminForm(forms.ModelForm):
    slug = forms.SlugField(max_length=240, required=False)

    tags_input = forms.CharField(label="Tags", required=False)

    class Meta:
        model = Post
        exclude = ("tags",)
        widgets = {"body": MediumEditorWidget(vocabulary=True)}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        suggestions = list(Tag.objects.values_list("name", flat=True))
        self.fields["tags_input"].widget = TagInputWidget(suggestions=suggestions)
        if self.instance.pk:
            self.initial["tags_input"] = ", ".join(self.instance.tags.values_list("name", flat=True))

    def clean(self):
        data = super().clean()
        title = data.get("title")
        if title and "slug" not in self.errors:
            slug = data.get("slug")
            if not slug or (self.instance.pk and title != self.instance.title and slug == self.instance.slug):
                slug = slugify(title)
                data["slug"] = slug
            if not slug:
                self.add_error("slug", "Isi slug dengan huruf atau angka yang valid.")
        return data

    def clean_body(self):
        return sanitize_editor_html(self.cleaned_data["body"])

    def clean_tags_input(self):
        raw_names = self.cleaned_data.get("tags_input", "").split(",")
        names = []
        seen = set()
        for raw_name in raw_names:
            name = " ".join(raw_name.strip().split())[:60]
            key = name.casefold()
            if name and key not in seen:
                names.append(name)
                seen.add(key)
        if len(names) > 12:
            raise forms.ValidationError("Maksimal 12 tag untuk satu tulisan.")
        return ", ".join(names)

    def _save_m2m(self):
        super()._save_m2m()
        tags = []
        for name in self.cleaned_data.get("tags_input", "").split(", "):
            if not name:
                continue
            tag = Tag.objects.filter(name__iexact=name).first()
            if not tag:
                tag = Tag.objects.create(name=name)
            tags.append(tag)
        self.instance.tags.set(tags)


class CommentForm(forms.ModelForm):
    website = forms.CharField(required=False, widget=forms.HiddenInput, label="")

    class Meta:
        model = Comment
        fields = ("name", "email", "body")
        widgets = {
            "name": forms.TextInput(attrs={"placeholder": "Your name", "autocomplete": "name"}),
            "email": forms.EmailInput(attrs={"placeholder": "you@example.com", "autocomplete": "email"}),
            "body": forms.Textarea(attrs={"placeholder": "Write a comment…", "rows": 5}),
        }
        error_messages = {
            "name": {
                "required": "Please enter your name.",
                "max_length": "Your name is too long.",
            },
            "email": {
                "required": "Please enter your email address.",
                "invalid": "Enter a valid email address.",
            },
            "body": {
                "required": "Please write a comment.",
                "max_length": "Your comment is too long.",
            },
        }

    def clean_website(self):
        if self.cleaned_data.get("website"):
            raise forms.ValidationError("Your comment could not be processed.")
        return ""


class PhotoAdminForm(forms.ModelForm):
    class Meta:
        fields = "__all__"
        widgets = {"photo": ProfileImageWidget()}

    def clean_photo(self):
        photo = self.cleaned_data.get("photo")
        if photo and getattr(photo, "size", 0) > 3 * 1024 * 1024:
            raise forms.ValidationError("Ukuran foto maksimal 3 MB.")
        return optimize_uploaded_image(photo, (416, 416), "profile")


class SiteProfileAdminForm(PhotoAdminForm):
    class Meta(PhotoAdminForm.Meta):
        model = SiteProfile


class AuthorAdminForm(PhotoAdminForm):
    class Meta(PhotoAdminForm.Meta):
        model = Author


class BookAdminForm(forms.ModelForm):
    cover_url = forms.URLField(
        label="URL gambar sampul",
        required=False,
        help_text="Tempel URL langsung ke gambar HTTPS. Gambar diunduh saat buku disimpan.",
        widget=forms.HiddenInput,
    )

    class Meta:
        model = Book
        exclude = ("authors",)
        widgets = {
            "thoughts": MediumEditorWidget(vocabulary=True),
            "cover": BookCoverWidget(),
            "started_at": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
            "finished_at": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
        }

    def clean_thoughts(self):
        return sanitize_editor_html(self.cleaned_data["thoughts"])

    def clean_progress(self):
        if self.cleaned_data.get("status") == Book.Status.FINISHED:
            return 100
        return self.cleaned_data["progress"]

    def clean_cover(self):
        cover = self.cleaned_data.get("cover")
        if cover and getattr(cover, "size", 0) > 5 * 1024 * 1024:
            raise forms.ValidationError("Ukuran sampul maksimal 5 MB.")
        return optimize_uploaded_image(cover, (300, 424), "cover")

    def clean(self):
        cleaned = super().clean()
        started_at = cleaned.get("started_at")
        finished_at = cleaned.get("finished_at")
        if started_at and finished_at and finished_at < started_at:
            self.add_error("finished_at", "Tanggal selesai tidak boleh sebelum tanggal mulai.")
        cover_url = cleaned.get("cover_url", "").strip()
        if cover_url:
            if cleaned.get("cover") and not getattr(cleaned["cover"], "_committed", False):
                self.add_error("cover", "Pilih upload manual atau URL gambar, bukan keduanya.")
            else:
                from .cover_url import download_cover_url

                try:
                    cleaned["cover"] = download_cover_url(cover_url)
                except ValueError as exc:
                    self.add_error("cover", str(exc))
        return cleaned


class BookNoteAdminForm(forms.ModelForm):
    class Meta:
        model = BookNote
        fields = "__all__"
        widgets = {"body": MediumEditorWidget(variant="compact", vocabulary=True)}

    def clean_body(self):
        return sanitize_editor_html(self.cleaned_data["body"])
