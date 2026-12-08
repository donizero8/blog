"""Dictionary import and safe rendering of stored vocabulary references."""
import json
import re
from html import escape
from html.parser import HTMLParser
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from django.core.exceptions import ValidationError
from django.template.loader import render_to_string
from django.utils.safestring import mark_safe

ID_PATTERN = re.compile(r'[1-9][0-9]{0,17}')


def https_url(value):
    if not isinstance(value, str) or len(value) > 2000:
        return False
    try:
        url = urlsplit(value)
        return url.scheme == 'https' and bool(url.hostname) and not url.username and not url.password and url.port in (None, 443)
    except ValueError:
        return False


def validate_sources(value):
    if not isinstance(value, list) or len(value) > 20 or any(not https_url(url) for url in value):
        raise ValidationError('Sumber harus berupa daftar URL HTTPS (maksimal 20).')


def validate_phonetics(value):
    allowed = {'text', 'audio', 'accent', 'source_url', 'license_name', 'license_url', 'local_audio', 'audio_credit'}
    if not isinstance(value, list) or len(value) > 20:
        raise ValidationError('Pelafalan harus berupa daftar (maksimal 20).')
    for item in value:
        if not isinstance(item, dict) or set(item) - allowed:
            raise ValidationError('Format pelafalan tidak valid.')
        for key, content in item.items():
            if not isinstance(content, str) or len(content) > (2000 if key in {'audio', 'source_url', 'license_url'} else 200):
                raise ValidationError('Nilai pelafalan tidak valid.')
            if content and key in {'audio', 'source_url', 'license_url'} and not https_url(content):
                raise ValidationError('URL pelafalan harus HTTPS.')
        if item.get('local_audio'):
            from .vocabulary_audio import cache_prefix, EXTENSIONS
            if item['local_audio'] not in [cache_prefix(item.get('source_url', '')) + '.' + ext for ext in EXTENSIONS.values()]:
                raise ValidationError('Path audio lokal tidak valid.')
        if item.get('accent', '') not in {'', 'UK', 'US', 'AU'}:
            raise ValidationError('Aksen harus UK, US, AU, atau kosong.')


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError('Dictionary API mengembalikan redirect yang tidak didukung.')


def dictionary_lookup(word):
    word = ' '.join(word.strip().split()).lower()
    if not re.fullmatch(r"[a-z]+(?:[ '\-][a-z]+)*", word) or len(word) > 120:
        raise ValueError('Masukkan kata bahasa Inggris, maksimal 120 karakter.')
    try:
        req = Request('https://api.dictionaryapi.dev/api/v2/entries/en/' + quote(word, safe=''), headers={'User-Agent': 'DonyNotebook/1.0', 'Accept': 'application/json'})
        with build_opener(NoRedirect()).open(req, timeout=6) as response:
            raw = response.read(512_001)
        if len(raw) > 512_000:
            raise ValueError('Respons dictionary terlalu besar.')
        payload = json.loads(raw)
    except HTTPError as exc:
        raise ValueError('Kata tidak ditemukan.' if exc.code == 404 else 'Dictionary API sedang tidak tersedia. Coba lagi nanti.') from exc
    except (URLError, TimeoutError, OSError, json.JSONDecodeError, UnicodeError) as exc:
        raise ValueError('Dictionary API tidak dapat dihubungi atau responsnya tidak valid.') from exc
    return normalize_entries(payload, word)


def normalize_entries(payload, word):
    if not isinstance(payload, list):
        raise ValueError('Respons dictionary tidak valid.')
    def text(value, limit):
        return value[:limit] if isinstance(value, str) else ''
    def url(value):
        return value if https_url(value) else ''
    options = []
    for entry in payload[:20]:
        if not isinstance(entry, dict):
            continue
        phonetics = []
        items = entry.get('phonetics') or []
        if not isinstance(items, list):
            raise ValueError('Respons pelafalan tidak valid.')
        for item in items[:20]:
            if not isinstance(item, dict):
                continue
            license = item.get('license') or {}
            if not isinstance(license, dict):
                license = {}
            audio = url(item.get('audio'))
            # The API has no explicit accent field. Only recognized filename suffixes are used.
            accent_match = re.search(r'-(uk|us|au)\.mp3$', urlsplit(audio).path, re.I)
            phonetics.append({'text': text(item.get('text'), 200), 'audio': audio,
                'accent': accent_match[1].upper() if accent_match else '',
                'source_url': url(item.get('sourceUrl')), 'license_name': text(license.get('name'), 200), 'license_url': url(license.get('url'))})
        if not phonetics and entry.get('phonetic'):
            phonetics = [{'text': text(entry['phonetic'], 200)}]
        license = entry.get('license') or {}
        if not isinstance(license, dict):
            license = {}
        sources = entry.get('sourceUrls') or []
        meanings = entry.get('meanings') or []
        if not isinstance(meanings, list) or not isinstance(sources, list):
            raise ValueError('Respons dictionary tidak valid.')
        for meaning in meanings[:20]:
            if not isinstance(meaning, dict) or not isinstance(meaning.get('definitions', []), list):
                continue
            for definition in meaning.get('definitions', [])[:30]:
                if not isinstance(definition, dict) or not isinstance(definition.get('definition'), str):
                    continue
                options.append({'word': word, 'part_of_speech': text(meaning.get('partOfSpeech'), 100),
                    'definition': text(definition['definition'], 3000), 'example': text(definition.get('example'), 3000),
                    'phonetics': phonetics, 'sources': [source for source in sources[:20] if https_url(source)],
                    'license_name': text(license.get('name'), 200), 'license_url': url(license.get('url'))})
                if len(options) >= 100:
                    return options
    if not options:
        raise ValueError('Tidak ada definisi yang dapat digunakan.')
    return options


class VocabularyMarkup(HTMLParser):
    """Parse sanitized HTML; never expand marker-like text inside code blocks."""
    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.parts = []
        self.ids = set()
        self.skip = False
        self.code_depth = 0

    def handle_starttag(self, tag, attrs):
        if self.skip:
            return
        value = dict(attrs).get('data-vocabulary-id', '')
        if tag == 'p' and not self.code_depth and ID_PATTERN.fullmatch(value):
            pk = int(value)
            self.parts.append(pk)
            self.ids.add(pk)
            self.skip = True
            return
        if tag in {'pre', 'code'}:
            self.code_depth += 1
        self.parts.append('<' + tag + ''.join(f' {name}="{escape(value or "", quote=True)}"' for name, value in attrs) + '>')

    def handle_endtag(self, tag):
        if self.skip:
            if tag == 'p':
                self.skip = False
            return
        if tag in {'pre', 'code'}:
            self.code_depth = max(0, self.code_depth - 1)
        self.parts.append(f'</{tag}>')

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)

    def handle_entityref(self, name):
        self.handle_data('&' + name + ';')

    def handle_charref(self, name):
        self.handle_data('&#' + name + ';')


def render_vocabulary_content(value):
    return render_vocabulary_contents([value])[0]


def render_vocabulary_contents(values):
    """Render a page's editor fields using one shared vocabulary query."""
    from .forms import sanitize_editor_html
    from .models import VocabularyNote
    parsers, ids = [], set()
    for value in values:
        parser = VocabularyMarkup()
        parser.feed(sanitize_editor_html(value or ''))
        parsers.append(parser)
        ids.update(parser.ids)
    notes = VocabularyNote.objects.filter(pk__in=ids, status='published') if ids else []
    cards = {note.pk: render_to_string('blog/_vocabulary_card.html', {'note': note, 'embedded': True}) for note in notes}
    return [mark_safe(''.join(cards.get(part, '') if isinstance(part, int) else part for part in parser.parts)) for parser in parsers]
