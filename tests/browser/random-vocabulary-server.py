"""Serve unsaved vocabulary fixtures with the built application's template/CSS."""
from http.server import HTTPServer, BaseHTTPRequestHandler
import subprocess

card = subprocess.check_output(['docker', 'compose', 'exec', '-T', 'web', 'python', 'manage.py', 'shell', '-c', "from blog.models import VocabularyNote; from django.template.loader import render_to_string; print('CARDSTART'+render_to_string('includes/random_vocabulary.html', {'note':VocabularyNote(word='humility',slug='humility',part_of_speech='noun',definition='https://example.com/'+'long-definition-'*30,example='True wisdom begins with humility.')}))"], text=True).split('CARDSTART', 1)[1]
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        html = '''<!doctype html><meta charset="utf-8"><h1>Random vocabulary layout</h1><p id="result">Running…</p><script>
(async()=>{let passed=0;for(const width of [390,1008,1280]) for(const theme of ['light','dark']) {
const frame=document.createElement('iframe');frame.style.cssText=`width:${width}px;height:600px;border:0;display:block`;
const loaded=new Promise(resolve=>frame.onload=resolve);
frame.srcdoc=`<html data-theme="${theme}"><link rel="stylesheet" href="http://localhost:8000/static/blog/site.css"><main class="container site-grid"><div class="content-column">Article</div><aside class="profile-sidebar">CARD</aside></main></html>`;
document.body.append(frame);await loaded;const doc=frame.contentDocument,card=doc.querySelector('.random-vocabulary');
if(doc.documentElement.scrollWidth>width||card.scrollWidth>card.clientWidth)throw Error(`Overflow ${width}/${theme}`);
if(!card.textContent.includes('True wisdom'))throw Error('Missing example');passed++;}
document.querySelector('#result').textContent=`${passed} passed, 0 failed`;
})().catch(e=>document.querySelector('#result').textContent='FAIL '+e.message);
</script>'''.replace('CARD', card.replace('`','&#96;'))
        self.send_response(200); self.send_header('Content-Type','text/html; charset=utf-8');self.end_headers();self.wfile.write(html.encode())
HTTPServer(('127.0.0.1',8773), Handler).serve_forever()
