"""Bounded, admin-only downloads of original Wikimedia pronunciation audio."""
import hashlib
import json
from urllib.parse import parse_qs, unquote, urlencode, urlsplit
from urllib.request import Request, build_opener

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.utils.html import strip_tags

from .vocabulary import NoRedirect, https_url

EXTENSIONS = {'audio/wav': 'wav', 'audio/x-wav': 'wav', 'audio/ogg': 'ogg', 'application/ogg': 'ogg', 'audio/mpeg': 'mp3', 'audio/flac': 'flac'}


def cache_prefix(source):
    return 'vocabulary/audio/' + hashlib.sha256(source.encode()).hexdigest()


def local_audio_url(sound):
    name = sound.get('local_audio', '')
    source = sound.get('source_url', '')
    if name in [cache_prefix(source) + '.' + ext for ext in EXTENSIONS.values()] and default_storage.exists(name):
        return default_storage.url(name)
    return sound.get('audio', '')


def read_remote(url, limit):
    request = Request(url, headers={'User-Agent': 'DonysNotebook/1.0 (vocabulary pronunciation cache)'})
    with build_opener(NoRedirect()).open(request, timeout=6) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError('File audio terlalu besar.')
    return data


def cache_sound(sound):
    source = sound.get('source_url', '')
    parsed = urlsplit(source)
    if not https_url(source) or parsed.hostname != 'commons.wikimedia.org':
        return sound
    existing = sound.get('local_audio', '')
    if existing and local_audio_url(sound) != sound.get('audio', ''):
        return sound
    query = {'action': 'query', 'prop': 'imageinfo', 'iiprop': 'url|mime|extmetadata', 'format': 'json'}
    pageid = parse_qs(parsed.query).get('curid', [''])[0]
    if pageid.isascii() and pageid.isdigit():
        query['pageids'] = pageid
    elif parsed.path.startswith('/wiki/File:'):
        query['titles'] = unquote(parsed.path[len('/wiki/'):])
    else:
        raise ValueError('Tautan sumber Wikimedia tidak dikenali.')
    payload = json.loads(read_remote('https://commons.wikimedia.org/w/api.php?' + urlencode(query), 512_000))
    info = next(iter(payload['query']['pages'].values()))['imageinfo'][0]
    url = info['url']
    if not https_url(url) or urlsplit(url).hostname != 'upload.wikimedia.org':
        raise ValueError('Host file audio tidak diizinkan.')
    extension = EXTENSIONS.get(info.get('mime'))
    if not extension:
        raise ValueError('Format sumber bukan audio yang didukung.')
    metadata = info.get('extmetadata', {})
    credit = strip_tags(metadata.get('Artist', {}).get('value', ''))[:200]
    license_url = metadata.get('LicenseUrl', {}).get('value', '')
    license_name = strip_tags(metadata.get('LicenseShortName', {}).get('value', ''))[:200]
    if not credit or not license_name or not https_url(license_url):
        raise ValueError('Atribusi atau lisensi audio tidak lengkap.')
    name = cache_prefix(source) + '.' + extension
    if not default_storage.exists(name):
        data = read_remote(url, 5_000_000)
        valid = ((extension == 'wav' and data[:4] == b'RIFF' and data[8:12] == b'WAVE') or
                 (extension == 'ogg' and data[:4] == b'OggS') or
                 (extension == 'flac' and data[:4] == b'fLaC') or
                 (extension == 'mp3' and (data[:3] == b'ID3' or (len(data) > 2 and data[0] == 255 and data[1] & 224 == 224))))
        if not valid:
            raise ValueError('Isi file bukan audio yang valid.')
        saved = default_storage.save(name, ContentFile(data))
        if saved != name:  # A concurrent save already stored the canonical file.
            default_storage.delete(saved)
    return {**sound, 'local_audio': name, 'audio_credit': credit, 'license_name': license_name, 'license_url': license_url}


def cache_note_audio(note):
    sounds, failures = [], 0
    for sound in note.phonetics:
        try:
            sounds.append(cache_sound(sound))
        except (ValueError, KeyError, IndexError, TypeError, OSError, StopIteration):
            sounds.append(sound)
            failures += 1
    note.phonetics = sounds
    return failures
