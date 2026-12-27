import json
from unittest.mock import patch, MagicMock
from urllib.error import HTTPError, URLError

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from .admin import VocabularyAdminForm
from .forms import PostAdminForm, sanitize_editor_html
from .test_helpers import create_book
from .models import VocabularyNote, Post
from .vocabulary import dictionary_lookup, normalize_entries, render_vocabulary_content


class VocabularyTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser('vocab-admin', 'test@example.invalid', 'testing-password')
        self.note = VocabularyNote.objects.create(word='humility', slug='humility', part_of_speech='noun', definition='A modest view.', status='published')

    def test_form_optional_data_validation_and_persistence(self):
        data = dict(word='thyself', slug='thyself', part_of_speech='pronoun', definition='Yourself.', status='published', phonetics='[]', sources='[]')
        form = VocabularyAdminForm(data=data)
        self.assertTrue(form.is_valid(), form.errors)
        note = form.save()
        self.assertEqual(note.phonetics, [])
        self.assertEqual(note.example, '')
        for field, value in [('phonetics', '[{"audio":"javascript:alert(1)"}]'), ('sources', '["http://example.com"]'), ('phonetics', '{}'), ('license_url', 'http://example.com'), ('definition', '   ')]:
            form = VocabularyAdminForm(data={**data, 'slug': 'different', field: value})
            self.assertFalse(form.is_valid(), field)
        self.note.phonetics = [{'text': '/test/', 'audio': 'https://example.com/test.mp3', 'accent': 'UK'}]
        self.note.full_clean()
        self.note.phonetics = [{'audio': 'https://name:password@example.com/a.mp3'}]
        with self.assertRaises(ValidationError): self.note.full_clean()

    def test_admin_saves_import_timestamp(self):
        self.client.force_login(self.user)
        response = self.client.post(reverse("admin:blog_vocabularynote_add"), dict(word="thyself", slug="thyself", part_of_speech="pronoun", definition="Yourself.", status="published", phonetics="[]", sources="[]", fetched_at="2026-12-07T12:00:00+00:00", _save="Simpan"))
        self.assertEqual(response.status_code, 302)
        self.assertIsNotNone(VocabularyNote.objects.get(slug="thyself").fetched_at)

    def test_public_pages_metadata_sitemap_and_optional_fields(self):
        response = self.client.get(self.note.get_absolute_url())
        self.assertContains(response, '<html lang="en">')
        self.assertContains(response, 'A modest view.')
        self.assertContains(response, 'rel="canonical"')
        self.assertContains(response, 'name="description"')
        self.assertNotContains(response, 'Example sentence')
        self.assertNotContains(response, '<audio')
        self.assertContains(self.client.get(reverse('blog:vocabulary_list')), 'humility')
        self.assertContains(self.client.get(reverse('sitemap')), self.note.get_absolute_url())
        self.note.status = 'draft'; self.note.save()
        self.assertEqual(self.client.get(self.note.get_absolute_url()).status_code, 404)
        self.assertNotContains(self.client.get(reverse('blog:vocabulary_list')), 'humility')
        self.assertNotContains(self.client.get(reverse('sitemap')), self.note.get_absolute_url())

    def test_embeds_share_source_no_n_plus_one_and_no_network(self):
        marker = f'<p data-vocabulary-id="{self.note.pk}">forged preview</p>'
        with patch('blog.vocabulary.dictionary_lookup', side_effect=AssertionError('No API on reads')):
            with self.assertNumQueries(1): html = render_vocabulary_content(marker * 8)
        self.assertEqual(html.count('A modest view.'), 8)
        self.assertNotIn('forged preview', html)
        self.note.definition = 'Updated meaning.'; self.note.slug = 'humility-new'; self.note.save()
        self.assertIn('Updated meaning.', render_vocabulary_content(marker))
        self.assertIn('/vocabulary/humility-new/', render_vocabulary_content(marker))
        self.note.status = 'draft'; self.note.save()
        self.assertEqual(render_vocabulary_content(marker), '')
        self.note.status = 'published'; self.note.save()
        self.assertIn('Updated meaning.', render_vocabulary_content(marker))
        self.note.delete()
        self.assertEqual(render_vocabulary_content(marker), '')

    def test_post_form_roundtrip_and_public_sanitization(self):
        marker = f'<p data-vocabulary-id="{self.note.pk}"></p>'
        form = PostAdminForm(data=dict(title='Vocabulary post', slug='vocabulary-post', language='en', author=self.user.pk, status='published', body='<p>Before</p>'+marker+'<p>After</p>'))
        self.assertTrue(form.is_valid(), form.errors)
        post = form.save()
        self.assertIn(marker, post.body)
        response = self.client.get(post.get_absolute_url())
        self.assertContains(response, 'A modest view.')
        self.note.status = 'draft'; self.note.save()
        response = self.client.get(post.get_absolute_url())
        self.assertNotContains(response, 'A modest view.')
        self.assertContains(response, 'Before')
        self.assertNotContains(response, 'data-vocabulary-id')
        for value in ['0', '-1', 'bad', '9'*19]:
            self.assertNotIn('data-vocabulary-id', sanitize_editor_html(f'<p data-vocabulary-id="{value}" onclick="alert(1)">x</p>'))
        self.assertNotIn('vocabulary-card', render_vocabulary_content('<pre><code>&lt;p data-vocabulary-id="1"&gt;&lt;/p&gt;</code></pre>'))
        self.note.status = 'published'; self.note.definition = '<script>alert(1)</script>'; self.note.save()
        self.assertIn('&lt;script&gt;', render_vocabulary_content(marker))
        self.assertNotIn('<script>', render_vocabulary_content(marker))

    def test_vocabulary_index_design_search_and_pagination(self):
        url = reverse('blog:vocabulary_list')
        response = self.client.get(url)
        self.assertContains(response, 'class="hero"')
        self.assertContains(response, 'class="post-card"')
        self.assertContains(response, 'class="vocabulary-search-field"')
        self.assertNotContains(response, 'aria-label="Vocabulary pages"')
        self.assertContains(self.client.get(url, {'q': 'missing'}), 'No words match your search.')
        self.assertNotContains(self.client.get(url, {'q': 'missing'}), 'class="post-card"')
        VocabularyNote.objects.bulk_create([VocabularyNote(word=f'humility {i}', slug=f'humility-{i}', part_of_speech='noun', definition='Meaning', status='published') for i in range(21)])
        response = self.client.get(url, {'q': 'humility'})
        self.assertContains(response, 'aria-label="Vocabulary pages"')
        self.assertContains(response, '?q=humility&amp;page=2')
        self.assertContains(self.client.get(url, {'q': 'humility', 'page': 2}), 'Previous')

    def test_book_notes_vocabulary_visibility_and_shared_query(self):
        from .models import BookNote
        from .forms import BookNoteAdminForm
        from .vocabulary import render_vocabulary_contents
        marker = f'<p data-vocabulary-id="{self.note.pk}"></p>'
        book = create_book(title='Vocabulary book', author='Writer', thoughts=marker)
        form = BookNoteAdminForm(data={'book': book.pk, 'heading': 'Public', 'body': marker, 'is_public': True, 'order': 0})
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        BookNote.objects.create(book=book, heading='Private', body='<p>SECRET</p>'+marker)
        with self.assertNumQueries(1):
            self.assertEqual(len(render_vocabulary_contents([marker]*8)), 8)
        response = self.client.get(book.get_absolute_url())
        self.assertContains(response, 'A modest view.', count=3)
        self.assertNotContains(response, 'SECRET')
        self.note.status = 'draft'; self.note.save()
        self.assertNotContains(self.client.get(book.get_absolute_url()), 'A modest view.')
        self.note.status = 'published'; self.note.definition = 'Changed meaning'; self.note.save()
        self.assertContains(self.client.get(book.get_absolute_url()), 'Changed meaning', count=3)

    def test_admin_import_buttons_use_admin_button_style(self):
        self.client.force_login(self.user)
        for url in [reverse('admin:blog_vocabularynote_add'), reverse('admin:blog_vocabularynote_change', args=[self.note.pk])]:
            response = self.client.get(url)
            self.assertContains(response, '<button type="button" class="button" data-fetch-word>Ambil dari API</button>', html=True)
            self.assertContains(response, '<button type="button" class="button" data-apply-meaning hidden>Gunakan makna ini</button>', html=True)
            self.assertContains(response, 'blog/admin/vocabulary.css')

    def test_admin_permissions_lookup_and_selection(self):
        lookup = reverse('admin:blog_vocabularynote_lookup')
        selector = reverse('admin:blog_vocabularynote_select')
        self.assertEqual(self.client.get(selector).status_code, 302)
        staff = get_user_model().objects.create_user('staff', is_staff=True)
        self.client.force_login(staff)
        self.assertEqual(self.client.get(selector).status_code, 403)
        self.assertEqual(self.client.post(lookup, {'word': 'test'}).status_code, 403)
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(lookup).status_code, 405)
        with patch('blog.admin.dictionary_lookup', return_value=[{'word':'humility', 'definition':'Sample'}]):
            response = self.client.post(lookup, {'word':'humility'})
        self.assertEqual(response.status_code, 200)
        self.assertIn('fetched_at', response.json())
        with patch('blog.admin.dictionary_lookup', side_effect=ValueError('Unavailable')):
            self.assertEqual(self.client.post(lookup, {'word':'humility'}).status_code, 400)
        self.note.refresh_from_db(); self.assertEqual(self.note.definition, 'A modest view.')
        self.assertEqual(self.client.get(selector, {'ids':f'{self.note.pk},bad,-1'}).json()['notes'][0]['id'], self.note.pk)
        self.assertEqual(self.client.get(selector, {'q':'missing'}).json()['notes'], [])
        self.assertContains(self.client.get(reverse('admin:blog_post_add')), 'data-vocabulary-url')
        self.assertContains(self.client.get(reverse('admin:blog_book_add')), 'data-vocabulary-url')


class DictionaryImportTests(TestCase):
    def test_normalize_multiple_meanings_optional_data_and_attribution(self):
        payload = [{'phonetic':'/word/', 'license':{'name':'CC BY-SA', 'url':'https://example.com/license'}, 'sourceUrls':['https://example.com/source'], 'meanings':[{'partOfSpeech':'noun', 'definitions':[{'definition':'One'}, {'definition':'Two','example':'Example'}]}]}]
        options = normalize_entries(payload, 'word')
        self.assertEqual(len(options), 2)
        self.assertEqual(options[0]['example'], '')
        self.assertEqual(options[1]['example'], 'Example')
        self.assertEqual(options[0]['phonetics'], [{'text':'/word/'}])
        self.assertEqual(options[0]['sources'], ['https://example.com/source'])
        payload[0]['phonetics'] = [{'text':'/word/', 'audio':'https://example.com/word-uk.mp3', 'license':{'name':'Audio license','url':'https://example.com/audio-license'}}]
        sound = normalize_entries(payload,'word')[0]['phonetics'][0]
        self.assertEqual(sound['accent'], 'UK')
        self.assertEqual(sound['license_name'], 'Audio license')
        for invalid in [None, {}, [], [{'phonetics':{}, 'meanings':[]}], [{'phonetics':42}]]:
            with self.assertRaises(ValueError): normalize_entries(invalid,'word')

    @patch('blog.vocabulary.build_opener')
    def test_http_limits_timeout_and_failure(self, opener):
        for word in ['https://evil.test', '../etc', '', 'x'*121]:
            with self.assertRaises(ValueError): dictionary_lookup(word)
        opener.assert_not_called()
        response = MagicMock()
        opener.return_value.open.return_value.__enter__.return_value = response
        response.read.return_value = json.dumps([{'meanings':[{'partOfSpeech':'pronoun','definitions':[{'definition':'Yourself.'}]}]}]).encode()
        self.assertEqual(dictionary_lookup('Thyself')[0]['definition'], 'Yourself.')
        self.assertEqual(opener.return_value.open.call_args.kwargs['timeout'],6)
        for raw in [b'bad-json', b'x'*512001]:
            response.read.return_value = raw
            with self.assertRaises(ValueError): dictionary_lookup('word')
        for failure in [HTTPError('url',404,'missing',{},None), URLError('offline'), TimeoutError()]:
            opener.return_value.open.side_effect = failure
            with self.assertRaises(ValueError): dictionary_lookup('word')

class VocabularyAudioTests(TestCase):
    def test_wikimedia_cache_attribution_and_reuse(self):
        import tempfile
        from .vocabulary_audio import cache_sound, local_audio_url
        source = 'https://commons.wikimedia.org/w/index.php?curid=98050409'
        sound = {'audio': 'https://api.dictionaryapi.dev/broken.mp3', 'source_url': source}
        payload = {'query': {'pages': {'1': {'imageinfo': [{'url': 'https://upload.wikimedia.org/a.wav', 'mime': 'audio/wav', 'extmetadata': {'Artist': {'value': '<b>Speaker</b>'}, 'LicenseShortName': {'value': 'CC BY-SA 4.0'}, 'LicenseUrl': {'value': 'https://creativecommons.org/licenses/by-sa/4.0'}}}]}}}}
        with tempfile.TemporaryDirectory() as directory, self.settings(MEDIA_ROOT=directory):
            with patch('blog.vocabulary_audio.read_remote', side_effect=[json.dumps(payload).encode(), b'RIFF1234WAVEdata']) as remote:
                cached = cache_sound(sound)
                self.assertEqual(remote.call_count, 2)
                self.assertEqual(cached['audio_credit'], 'Speaker')
                self.assertTrue(local_audio_url(cached).endswith('.wav'))
                self.assertEqual(cache_sound(cached), cached)
                self.assertEqual(remote.call_count, 2)
            from .vocabulary import validate_phonetics
            validate_phonetics([cached])
            with self.assertRaises(ValidationError): validate_phonetics([{**cached, 'local_audio': '../secret.wav'}])
            with patch('blog.vocabulary_audio.read_remote', side_effect=AssertionError('No remote fetch')):
                self.assertEqual(cache_sound({'source_url': 'https://localhost/audio'}), {'source_url': 'https://localhost/audio'})
            payload['query']['pages']['1']['imageinfo'][0]['url'] = 'https://localhost/internal'
            with patch('blog.vocabulary_audio.read_remote', return_value=json.dumps(payload).encode()):
                with self.assertRaises(ValueError): cache_sound(sound)

    def test_audio_failure_preserves_original(self):
        from .vocabulary_audio import cache_note_audio
        note = VocabularyNote(phonetics=[{'audio': 'https://example.com/a.mp3', 'source_url': 'https://commons.wikimedia.org/w/index.php?curid=1'}])
        original = note.phonetics.copy()
        with patch('blog.vocabulary_audio.read_remote', side_effect=OSError('404')):
            self.assertEqual(cache_note_audio(note), 1)
        self.assertEqual(note.phonetics, original)


class RandomVocabularyWidgetTests(TestCase):
    def test_empty_drafts_and_optional_example(self):
        from django.template import Template, Context
        template = Template('{% load vocabulary_widgets %}{% random_vocabulary %}')
        self.assertEqual(template.render(Context()).strip(), '')
        note = VocabularyNote.objects.create(word='word', slug='word', part_of_speech='noun', definition='Definition', status='draft')
        self.assertEqual(template.render(Context()).strip(), '')
        note.status = 'published'; note.save()
        html = template.render(Context())
        self.assertIn('Definition', html)
        self.assertIn('Random Vocabulary', html)
        self.assertIn('View vocabulary', html)
        self.assertNotIn('Vocabulary acak', html)
        self.assertNotIn('Example sentence', html)
        note.example = '<script>Example</script>'; note.save()
        html = template.render(Context())
        self.assertIn('Example sentence', html)
        self.assertIn('&lt;script&gt;', html)
        note.status = 'draft'; note.save()
        self.assertEqual(template.render(Context()).strip(), '')

    def test_random_selection_and_public_sidebar(self):
        from blog.templatetags.vocabulary_widgets import random_vocabulary
        first = VocabularyNote.objects.create(word='first', slug='first', part_of_speech='noun', definition='First', status='published')
        second = VocabularyNote.objects.create(word='second', slug='second', part_of_speech='noun', definition='Second', example='Example sentence.', status='published')
        for index, expected in [(0, first), (1, second)]:
            with patch('blog.templatetags.vocabulary_widgets.random.randrange', return_value=index):
                with self.assertNumQueries(2): self.assertEqual(random_vocabulary()['note'], expected)
        with patch('blog.templatetags.vocabulary_widgets.random.randrange', return_value=1):
            response = self.client.get('/')
            self.assertContains(response, 'class="random-vocabulary"')
            self.assertContains(response, 'Example sentence.')
