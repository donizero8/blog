from django.contrib import messages
from django.conf import settings
from django.http import HttpResponse
from django.urls import reverse
from django.core.paginator import Paginator
from django.db.models import Prefetch, Q
from django.shortcuts import get_object_or_404, redirect, render
from .forms import CommentForm
from .seo import detail_metadata
from .models import Author, Book, BookNote, Comment, Post, PostSlug

def post_list(request):
    posts = Post.objects.filter(status=Post.Status.PUBLISHED).select_related("author").prefetch_related("tags")
    page = Paginator(posts, 5).get_page(request.GET.get("page"))
    context = {"posts": page.object_list, "page": page}
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        response = render(request, "blog/_post_cards.html", context)
        response["X-Next-Page"] = page.next_page_number() if page.has_next() else ""
        return response
    return render(request, "blog/post_list.html", context)

def post_detail(request, slug):
    if not Post.objects.filter(slug=slug, status=Post.Status.PUBLISHED).exists():
        alias = get_object_or_404(PostSlug.objects.select_related("post"), slug=slug, post__status=Post.Status.PUBLISHED)
        return redirect(alias.post.get_absolute_url(), permanent=True)
    post = get_object_or_404(
        Post.objects.select_related("author").prefetch_related(
            "tags",
            Prefetch("comments", queryset=Comment.objects.filter(is_approved=True), to_attr="approved_comments"),
        ),
        slug=slug,
        status=Post.Status.PUBLISHED,
    )
    form = CommentForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        comment = form.save(commit=False)
        comment.post = post
        comment.save()
        messages.success(request, "Thank you. Your comment is awaiting approval.")
        return redirect(f"{post.get_absolute_url()}#comments")
    return render(request, "blog/post_detail.html", {
        "post": post, "comment_form": form,
        **detail_metadata(post, post.excerpt, post.body, post.title),
    })


def search(request):
    query = " ".join(request.GET.get("q", "").split())[:100]
    posts = Post.objects.none()
    books = Book.objects.none()
    if query:
        posts = (
            Post.objects.filter(status=Post.Status.PUBLISHED)
            .filter(
                Q(title__icontains=query)
                | Q(excerpt__icontains=query)
                | Q(body__icontains=query)
                | Q(tags__name__icontains=query)
            )
            .select_related("author")
            .prefetch_related("tags")
            .order_by("-published_at", "-created_at", "-pk")
            .distinct()
        )
        books = Book.objects.with_authors().filter(
            Q(title__icontains=query)
            | Q(authors__name__icontains=query)
            | Q(thoughts__icontains=query)
            | Q(lessons__icontains=query)
        ).distinct().order_by("-started_at", "title", "pk")
    return render(request, "blog/search.html", {
        "query": query,
        "posts": Paginator(posts, 10).get_page(request.GET.get("posts_page")),
        "books": Paginator(books, 10).get_page(request.GET.get("books_page")),
    })


def library(request):
    books = Book.objects.with_authors()
    context = {
        "stats": {
            "read": books.filter(status__in=[Book.Status.FINISHED, Book.Status.FAVORITE]).count(),
            "reading": books.filter(status=Book.Status.READING).count(),
            "want": books.filter(status=Book.Status.WANT).count(),
        },
        "reading_books": books.filter(status=Book.Status.READING),
        "favorite_books": books.filter(status=Book.Status.FAVORITE),
        "finished_books": books.filter(status=Book.Status.FINISHED),
        "want_books": books.filter(status=Book.Status.WANT),
    }
    return render(request, "blog/library.html", context)


def reading_timeline(request):
    books = list(
        Book.objects.with_authors().filter(
            status__in=[Book.Status.READING, Book.Status.FINISHED, Book.Status.FAVORITE]
        )
    )
    entries = []
    for book in books:
        activity_date = book.finished_at or book.started_at
        if not activity_date:
            continue
        rating = int(book.rating or 0)
        entries.append(
            {
                "book": book,
                "date": activity_date,
                "stars": "★" * rating + "☆" * (5 - rating),
            }
        )
    entries.sort(key=lambda entry: (entry["date"], entry["book"].title), reverse=True)

    years = []
    for entry in entries:
        year_number = entry["date"].year
        month_number = entry["date"].month
        if not years or years[-1]["year"] != year_number:
            years.append({"year": year_number, "months": []})
        months = years[-1]["months"]
        if not months or months[-1]["number"] != month_number:
            months.append({"number": month_number, "date": entry["date"], "entries": []})
        months[-1]["entries"].append(entry)

    return render(request, "blog/reading_timeline.html", {"timeline_years": years})


def author_detail(request, slug):
    author = get_object_or_404(Author.objects.prefetch_related("sources"), slug=slug)
    return render(request, "blog/author_detail.html", {
        "author": author,
        "sources": [s for s in author.sources.all() if s.url.lower().startswith(("http://", "https://"))],
        "books": author.books.with_authors().order_by("title", "pk"),
        **detail_metadata(author, author.biography, f"Buku karya {author.name} di Dony’s Notebook."),
    })


def book_detail(request, slug):
    notes = BookNote.objects.all()
    book = get_object_or_404(Book.objects.with_authors().prefetch_related(Prefetch("notes", queryset=notes)), slug=slug)
    from .vocabulary import render_vocabulary_contents
    visible_notes = [note for note in book.notes.all() if note.is_public or request.user.is_staff]
    rendered = render_vocabulary_contents([book.thoughts] + [note.body for note in visible_notes])
    book.rendered_thoughts = rendered[0]
    for note, body in zip(visible_notes, rendered[1:]):
        note.rendered_body = body
    return render(request, "blog/book_detail.html", {
        "book": book,
        **detail_metadata(book, book.thoughts, book.lessons, f"{book.title} — {book.author_names}. Jurnal bacaan di Dony’s Notebook."),
    })


def robots(request):
    sitemap_url = settings.SITE_URL.rstrip("/") + reverse("sitemap")
    return HttpResponse(
        f"User-agent: *\nDisallow: /admin/\nSitemap: {sitemap_url}\n",
        content_type="text/plain",
    )


def vocabulary_list(request):
    from .models import VocabularyNote
    notes = VocabularyNote.objects.filter(status='published')
    query = ' '.join(request.GET.get('q', '').split())[:120]
    if query:
        notes = notes.filter(word__icontains=query)
    page = Paginator(notes, 20).get_page(request.GET.get('page'))
    return render(request, 'blog/vocabulary_list.html', {'page': page, 'query': query})


def vocabulary_detail(request, slug):
    from .models import VocabularyNote
    note = get_object_or_404(VocabularyNote, slug=slug, status='published')
    return render(request, 'blog/vocabulary_detail.html', {'note': note, **detail_metadata(note, note.definition)})
