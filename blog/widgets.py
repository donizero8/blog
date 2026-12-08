from django import forms


class BookCoverWidget(forms.ClearableFileInput):
    template_name = "blog/admin/widgets/book_cover.html"

    class Media:
        css = {"all": ("blog/admin/book-cover.css",)}
        js = ("blog/admin/book-cover.js",)

class MediumEditorWidget(forms.Textarea):
    template_name = "blog/admin/widgets/medium_editor.html"

    def __init__(self, attrs=None, variant="default", vocabulary=False):
        super().__init__(attrs)
        self.variant = variant
        self.vocabulary = vocabulary

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        context["widget"]["variant"] = self.variant
        context["widget"]["vocabulary"] = self.vocabulary
        return context

    class Media:
        css = {"all": ("blog/admin/editor.css",)}
        js = ("blog/admin/editor.js",)


class TagInputWidget(forms.TextInput):
    template_name = "blog/admin/widgets/tag_input.html"

    def __init__(self, suggestions=None, attrs=None):
        super().__init__(attrs)
        self.suggestions = suggestions or []

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        context["widget"]["suggestions"] = self.suggestions
        return context

    class Media:
        css = {"all": ("blog/admin/tags.css",)}
        js = ("blog/admin/tags.js",)


class ProfileImageWidget(forms.ClearableFileInput):
    template_name = "blog/admin/widgets/profile_image.html"

    class Media:
        css = {"all": ("blog/admin/profile-image.css",)}
        js = ("blog/admin/profile-image.js",)
