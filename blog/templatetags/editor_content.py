from django import template
from django.utils.safestring import mark_safe

from blog.forms import sanitize_editor_html

register = template.Library()


@register.filter
def editor_content(value):
    return mark_safe(sanitize_editor_html(value or ""))


@register.filter
def vocabulary_content(value):
    from blog.vocabulary import render_vocabulary_content
    return render_vocabulary_content(value)


@register.filter
def vocabulary_audio_url(sound):
    from blog.vocabulary_audio import local_audio_url
    return local_audio_url(sound)
