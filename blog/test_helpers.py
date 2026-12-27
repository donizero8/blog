from django.db import transaction

from .models import Author, Book, BookAuthor


@transaction.atomic
def create_book(*, author, **fields):
    book = Book.objects.create(**fields)
    writer, _ = Author.objects.get_or_create(name=author)
    BookAuthor.objects.create(book=book, author=writer, position=1)
    return book
