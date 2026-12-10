import random

from django import template

from blog.models import VocabularyNote

register = template.Library()


@register.inclusion_tag('includes/random_vocabulary.html')
def random_vocabulary():
    notes = VocabularyNote.objects.filter(status='published').order_by('pk')
    count = notes.count()
    # Random offset avoids sorting every row and only loads one saved note.
    note = notes[random.randrange(count):][:1].first() if count else None
    return {'note': note}
