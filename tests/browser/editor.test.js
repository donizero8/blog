window.addEventListener('load', async () => {
  let passed = 0, failed = 0;
  const tick = () => new Promise(resolve => setTimeout(resolve, 0));
  function assert(value, message) { if (!value) throw new Error(message); }
  async function test(name, action) {
    const result = document.createElement('li');
    try { await action(); passed++; result.className = 'pass'; result.textContent = `PASS ${name}`; }
    catch (error) { failed++; result.className = 'fail'; result.textContent = `FAIL ${name}: ${error.message}`; }
    document.querySelector('#results').append(result);
  }
  const editors = [...document.querySelectorAll('[data-medium-editor]')];
  const template = document.querySelector('.empty-form');
  await test('Empty inline stays uninitialized', () => {
    assert(!template.querySelector('[data-editor-initialized]'), 'Template initialized');
  });
  // Match Django's clone-and-rename workflow; event listeners are not cloned.
  const clone = template.cloneNode(true);
  clone.classList.remove('empty-form');
  clone.querySelector('textarea').name = 'notes-1-body';
  template.before(clone);
  clone.dispatchEvent(new CustomEvent('formset:added', {bubbles:true}));
  await tick();
  const added = clone.querySelector('[data-medium-editor]');
  for (const [name, editor] of [['default', editors[0]], ['compact', editors[1]], ['added inline', added]]) {
    const canvas = editor.querySelector('.medium-canvas');
    const button = selector => editor.querySelector(selector);
    async function reset(html = '<p>Alpha beta</p>') {
      canvas.innerHTML = html;
      canvas.focus();
      const range = document.createRange();
      range.selectNodeContents(canvas.firstElementChild);
      const selection = window.getSelection();
      selection.removeAllRanges(); selection.addRange(range);
      document.dispatchEvent(new Event('selectionchange'));
      await tick();
    }
    function activate(selector) {
      const target = button(selector);
      // Focus leaves the editable area, as with keyboard toolbar activation.
      target.focus(); target.click();
    }
    await test(`${name}: merge right/down, split, content and source preservation`, async () => {
      await reset('<table><thead><tr><th>Title</th><th>Other</th></tr></thead><tbody><tr><td><strong>A</strong></td><td>B</td></tr><tr><td>C</td><td><code>D</code></td></tr></tbody></table><p>After</p>');
      async function menu(cell) {
        const range = document.createRange(); range.selectNodeContents(cell); range.collapse(true);
        const selection = window.getSelection(); selection.removeAllRanges(); selection.addRange(range);
        document.dispatchEvent(new Event('selectionchange')); await tick(); activate('[data-table]');
      }
      let table = canvas.querySelector('table');
      await menu(table.rows[0].cells[0]);
      assert(button('[data-table-merge="down"]').disabled, 'Merged header into body');
      button('[data-table-cancel]').click();
      await menu(table.rows[1].cells[0]); button('[data-table-merge="right"]').click();
      assert(table.rows[1].cells[0].colSpan === 2, 'Horizontal merge failed');
      assert(table.querySelector('strong').textContent === 'A', 'Formatting lost');
      await menu(table.rows[1].cells[0]);
      assert(button('[data-table-merge="down"]').disabled, 'Allowed incompatible widths');
      button('[data-table-cancel]').click();
      await menu(table.rows[2].cells[0]); button('[data-table-merge="right"]').click();
      await menu(table.rows[1].cells[0]); button('[data-table-merge="down"]').click();
      assert(table.rows[1].cells[0].rowSpan === 2 && table.rows[1].cells[0].colSpan === 2, 'Rectangular merge failed');
      assert(table.rows[1].cells[0].textContent === 'ABCD', 'Content lost');
      assert(editor.querySelector('textarea').value.includes('rowspan="2"'), 'Spans not synced');
      activate('[data-html-toggle]'); activate('[data-html-toggle]'); table = canvas.querySelector('table');
      assert(table.rows[1].cells[0].rowSpan === 2, 'Source stripped spans');
      await menu(table.rows[1].cells[0]); button('[data-table-split]').click();
      assert(table.rows[1].cells.length === 2 && table.rows[2].cells.length === 2, 'Split failed');
      assert(table.rows[1].cells[0].textContent === 'ABCD', 'Split discarded merged content');
      await menu(table.rows[2].cells[1]);
      assert(button('[data-table-merge="right"]').disabled && button('[data-table-merge="down"]').disabled, 'Boundary merge enabled');
      assert(button('[data-table-split]').disabled, 'Unmerged cell split enabled');
      button('[data-table-cancel]').click();
    });
    await test(`${name}: table insertion, validation, source roundtrip and removal`, async () => {
      await reset('<p>Before table</p>');
      activate('[data-table]');
      button('[data-table-rows]').value = '0';
      button('[data-table-insert]').click();
      assert(button('[data-table-dialog]').open && !canvas.querySelector('table'), 'Invalid dimensions accepted');
      button('[data-table-rows]').value = '3'; button('[data-table-cols]').value = '2';
      button('[data-table-insert]').click();
      let table = canvas.querySelector('table');
      assert(table?.rows.length === 3 && table.rows[0].cells.length === 2, 'Wrong dimensions');
      assert(table.querySelectorAll('th').length === 2, 'Headers missing');
      assert(canvas.firstElementChild.textContent === 'Before table', 'Existing paragraph lost');
      assert(canvas.lastElementChild.tagName === 'P', 'No paragraph after table');
      table.rows[1].cells[0].textContent = 'https://example.com/' + 'long'.repeat(100);
      canvas.dispatchEvent(new Event('input', {bubbles:true}));
      assert(editor.querySelector('textarea').value.includes('<table>'), 'Table not synced');
      activate('[data-html-toggle]'); activate('[data-html-toggle]');
      table = canvas.querySelector('table');
      assert(table?.rows.length === 3, 'Source mode lost table');
      const range = document.createRange(); range.selectNodeContents(table.rows[1].cells[0]); range.collapse(true);
      const selection = window.getSelection(); selection.removeAllRanges(); selection.addRange(range);
      document.dispatchEvent(new Event('selectionchange')); await tick();
      activate('[data-table]'); button('[data-table-cancel]').click();
      assert(canvas.querySelector('table'), 'Cancel deleted table');
      activate('[data-table]'); button('[data-table-remove]').click();
      assert(!canvas.querySelector('table'), 'Remove failed');
      assert(canvas.textContent.includes('Before table'), 'Remove lost surrounding text');
    });
    await test(`${name}: inline code toggles and preserves sentence`, async () => {
      await reset('<p>Run docker compose now</p>');
      const text = canvas.querySelector('p').firstChild;
      const range = document.createRange(); range.setStart(text, 4); range.setEnd(text, 18);
      const selection = window.getSelection(); selection.removeAllRanges(); selection.addRange(range);
      document.dispatchEvent(new Event('selectionchange')); await tick();
      activate('[data-inline-code]');
      assert(canvas.querySelector('p > code')?.textContent === 'docker compose', 'Inline code missing');
      assert(canvas.textContent === 'Run docker compose now', 'Sentence changed');
      assert(button('[data-inline-code]').getAttribute('aria-pressed') === 'true', 'Active state missing');
      assert(editor.querySelector('textarea').value.includes('<code>docker compose</code>'), 'Not synced');
      activate('[data-inline-code]');
      assert(!canvas.querySelector('code'), 'Toggle off failed');
      assert(canvas.textContent === 'Run docker compose now', 'Text lost');
      await reset('<p>One</p><p>Two</p>');
      const across = document.createRange(); across.selectNodeContents(canvas);
      selection.removeAllRanges(); selection.addRange(across);
      document.dispatchEvent(new Event('selectionchange')); await tick();
      activate('[data-inline-code]');
      assert(!canvas.querySelector('code'), 'Wrapped block selection');
      await reset('<pre>docker compose</pre>');
      activate('[data-inline-code]');
      assert(!canvas.querySelector('code'), 'Changed block code');
    });
    await test(`${name}: Escape exits inline code before ordinary typing`, async () => {
      await reset('<p>Run <code>docker</code></p>');
      const code = canvas.querySelector('code');
      const range = document.createRange(); range.selectNodeContents(code); range.collapse(false);
      const selection = window.getSelection(); selection.removeAllRanges(); selection.addRange(range);
      document.dispatchEvent(new Event('selectionchange')); await tick();
      canvas.dispatchEvent(new KeyboardEvent('keydown', {key:'Escape', bubbles:true, cancelable:true}));
      document.execCommand('insertText', false, 'selesai');
      canvas.dispatchEvent(new Event('input', {bubbles:true}));
      assert(canvas.querySelector('code').textContent === 'docker', 'Typing stayed inside code');
      assert(canvas.textContent.endsWith('selesai'), 'Typed text missing');
      assert(button('[data-inline-code]').getAttribute('aria-pressed') === 'false', 'Active state remained');
      assert(editor.querySelector('textarea').value.includes('selesai'), 'Typing not synced');
    });
    await test(`${name}: image controls stick below toolbar and still resize/remove`, async () => {
      await reset('<p>Image test</p><img class="article-image image-medium" alt="Fixture"><p>' + 'https://example.com/'.repeat(30) + '</p><pre><code>Code sample</code></pre>' + '<p>Long content</p>'.repeat(30));
      const img = canvas.querySelector('img');
      img.click();
      const controls = button('[data-image-controls]');
      assert(!controls.hidden, 'Image controls did not open');
      const sticky = button('.medium-sticky-tools');
      for (const offset of [100, 300]) {
        window.scrollTo(0, window.scrollY + editor.getBoundingClientRect().top + offset);
        await tick();
        const toolbarBox = button('.medium-toolbar').getBoundingClientRect();
        const controlsBox = controls.getBoundingClientRect();
        assert(Math.abs(sticky.getBoundingClientRect().top - 8) < 2, 'Tools not sticky');
        assert(Math.abs(controlsBox.top - toolbarBox.bottom) < 2, 'Controls separated from toolbar');
        assert(controls.scrollWidth <= controls.clientWidth, 'Controls overflow');
      }
      activate('[data-image-size="small"]');
      assert(img.classList.contains('image-small'), 'Resize failed while sticky');
      activate('[data-image-size="large"]');
      assert(img.classList.contains('image-large'), 'Reverse resize failed');
      activate('[data-image-remove]');
      assert(!canvas.querySelector('img') && controls.hidden, 'Remove failed');
      await reset();
    });
    await test(`${name}: HTML mode edits, submits, clears and returns to visual`, async () => {
      await reset('<p>Keep <strong>bold</strong></p><div contenteditable="false">Unwanted</div>');
      const source = editor.querySelector('textarea');
      activate('[data-html-toggle]');
      assert(!source.hidden && canvas.hidden && getComputedStyle(source).display !== 'none', 'Source not visible');
      assert(source.value.includes('Unwanted'), 'Existing HTML unavailable');
      assert(button('[data-command="bold"]').disabled, 'Visual tools still enabled');
      source.value = '<h2>Edited</h2><p>https://example.com/' + 'x'.repeat(200) + '</p>';
      source.dispatchEvent(new Event('input', {bubbles:true}));
      editor.closest('form').dispatchEvent(new Event('submit', {cancelable:true}));
      assert(new FormData(editor.closest('form')).get(source.name) === source.value, 'Submit lost source edits');
      window.dispatchEvent(new Event('pagehide'));
      assert(JSON.parse(localStorage.getItem(`dony-notebook:editor-draft:/:${source.name}`)).html === source.value, 'Draft lost source');
      activate('[data-html-toggle]');
      assert(!canvas.hidden && canvas.querySelector('h2').textContent === 'Edited', 'Visual content not updated');
      assert(!canvas.textContent.includes('Unwanted'), 'Removed HTML returned');
      assert(!button('[data-command="bold"]').disabled, 'Visual tools not restored');
      activate('[data-html-toggle]');
      source.value = '';
      activate('[data-html-toggle]');
      assert(!canvas.textContent.trim(), 'Cleared HTML restored old content');
      await reset();
    });
    await test(`${name}: HTML preview strips executable markup`, async () => {
      activate('[data-html-toggle]');
      const source = editor.querySelector('textarea');
      source.value = '<p onclick="alert(1)">Safe</p><img src="javascript:alert(1)" onerror="alert(1)"><iframe src="https://example.com"></iframe><script>alert(1)</script>';
      activate('[data-html-toggle]');
      assert(!canvas.querySelector('script,iframe,[onclick],[onerror],[src^="javascript:"]'), 'Unsafe preview markup');
      assert(canvas.textContent === 'Safe', 'Safe text lost');
      await reset();
    });
    for (const [selector, tag] of [
      ['[data-command="bold"]','strong,b'], ['[data-command="italic"]','em,i'],
      ['[data-command="insertUnorderedList"]','ul'], ['[data-value="blockquote"]','blockquote'],
      ['[data-block="h2"]','h2'], ['[data-block="h3"]','h3'], ['[data-code]','pre'],
    ]) {
      await test(`${name}: ${tag} toggles on/off and preserves text`, async () => {
        await reset(); activate(selector);
        assert(canvas.querySelector(tag), 'Format not applied');
        assert(button(selector).getAttribute('aria-pressed') === 'true', 'Active state missing');
        activate(selector);
        assert(!canvas.querySelector(tag), 'Format not removed');
        assert(canvas.textContent === 'Alpha beta', 'Text changed');
        assert(button(selector).getAttribute('aria-pressed') === 'false', 'Active state not cleared');
        assert(editor.querySelector('textarea').value.includes('Alpha beta'), 'Form not synchronized');
      });
    }
    for (const html of ['<blockquote>Alpha beta</blockquote>', '<blockquote><p><b>Alpha beta</b></p></blockquote>', '<blockquote><br></blockquote>']) {
      await test(`${name}: Enter exits quote ${html}`, async () => {
        await reset(html);
        window.getSelection().collapseToEnd();
        const event = new KeyboardEvent('keydown', {key:'Enter', bubbles:true, cancelable:true});
        canvas.dispatchEvent(event);
        assert(event.defaultPrevented, 'Native quote continuation not prevented');
        assert(canvas.lastElementChild.tagName === 'P', 'New block not a paragraph');
        assert(button('[data-value="blockquote"]').getAttribute('aria-pressed') === 'false', 'Quote still active');
        document.execCommand('insertText', false, 'Next paragraph');
        assert(canvas.lastElementChild.textContent === 'Next paragraph', 'Caret not in new paragraph');
        assert(editor.querySelector('textarea').value.includes('<p>Next paragraph</p>'), 'Form not synchronized');
      });
    }
    await test(`${name}: Shift+Enter leaves quote handling to browser`, async () => {
      await reset('<blockquote>Alpha beta</blockquote>');
      window.getSelection().collapseToEnd();
      const event = new KeyboardEvent('keydown', {key:'Enter', shiftKey:true, bubbles:true, cancelable:true});
      canvas.dispatchEvent(event);
      assert(!event.defaultPrevented && canvas.children.length === 1, 'Shift+Enter intercepted');
    });
    await test(`${name}: paragraph converts heading without losing text`, async () => {
      await reset('<h2>Alpha beta</h2>'); activate('[data-block="p"]');
      assert(canvas.querySelector('p') && !canvas.querySelector('h2'), 'Not a paragraph');
      assert(canvas.textContent === 'Alpha beta', 'Text changed');
    });
    await test(`${name}: pointer click toggles bold exactly once`, async () => {
      await reset();
      const bold = button('[data-command="bold"]');
      for (const expected of [true, false]) {
        bold.dispatchEvent(new MouseEvent('mousedown', {bubbles:true, cancelable:true}));
        bold.dispatchEvent(new MouseEvent('mouseup', {bubbles:true}));
        bold.click();
        assert(Boolean(canvas.querySelector('b,strong')) === expected, 'Pointer toggle incorrect');
      }
    });
    await test(`${name}: empty editor accepts bold typing then toggles off`, async () => {
      await reset('<p><br></p>');
      activate('[data-command="bold"]');
      document.execCommand('insertText', false, 'Bold');
      assert(canvas.querySelector('b,strong')?.textContent === 'Bold', 'Typing not bold');
      activate('[data-command="bold"]');
      document.execCommand('insertText', false, ' plain');
      assert(canvas.querySelector('b,strong')?.textContent === 'Bold', 'Bold stayed enabled');
      assert(canvas.textContent === 'Bold plain', 'Typing lost');
    });
    await test(`${name}: emoji opens/closes via click`, async () => {
      await reset(); activate('[data-emoji-toggle]');
      assert(!button('[data-emoji-picker]').hidden, 'Picker not opened');
      assert(button('[data-emoji-toggle]').getAttribute('aria-expanded') === 'true', 'Expanded state missing');
      activate('[data-emoji-toggle]');
      assert(button('[data-emoji-picker]').hidden, 'Picker not closed');
    });
    await test(`${name}: emoji inserts into selected editor and Escape closes picker`, async () => {
      await reset(); activate('[data-emoji-toggle]');
      activate('[data-emoji="📚"]');
      assert(canvas.textContent === '📚', 'Emoji inserted in wrong selection');
      assert(button('[data-emoji-picker]').hidden, 'Picker remained open');
      activate('[data-emoji-toggle]');
      canvas.focus();
      canvas.dispatchEvent(new KeyboardEvent('keydown', {key:'Escape', bubbles:true}));
      assert(button('[data-emoji-picker]').hidden, 'Escape failed');
    });
    for (const kind of ['youtube', 'location', 'image']) {
      await test(`${name}: ${kind} dialog opens via click`, async () => {
        await reset(); activate(`[data-${kind}]`);
        const dialog = button(`[data-${kind}-dialog]`);
        try { assert(dialog.open, 'Dialog not opened'); }
        finally { if (dialog.open) dialog.close(); }
      });
    }
    await test(`${name}: link dialog creates, edits and removes selected link`, async () => {
      await reset();
      activate('[data-command="createLink"]');
      assert(button('[data-link-dialog]').open, 'Dialog not open');
      button('[data-link-url]').value = 'https://example.com/';
      button('[data-link-save]').click();
      assert(canvas.querySelector('a')?.textContent === 'Alpha beta', 'Link not inserted');
      activate('[data-command="createLink"]');
      button('[data-link-url]').value = 'https://example.com/edited';
      button('[data-link-save]').click();
      assert(canvas.querySelector('a')?.getAttribute('href') === 'https://example.com/edited', 'Link not edited');
      activate('[data-command="createLink"]');
      button('[data-link-remove]').click();
      assert(!canvas.querySelector('a') && canvas.textContent === 'Alpha beta', 'Link removal lost text');
    });
    await test(`${name}: link inserts at collapsed cursor and rejects unsafe URL`, async () => {
      await reset();
      window.getSelection().collapseToEnd();
      document.dispatchEvent(new Event('selectionchange'));
      activate('[data-command="createLink"]');
      button('[data-link-url]').value = 'javascript:alert(1)';
      button('[data-link-save]').click();
      assert(button('[data-link-dialog]').open && !canvas.querySelector('a'), 'Unsafe URL accepted');
      button('[data-link-url]').value = 'https://example.com/';
      button('[data-link-save]').click();
      assert(canvas.querySelector('a')?.textContent === 'https://example.com/', 'Collapsed link missing');
      assert(canvas.textContent === 'Alpha betahttps://example.com/', 'Existing text changed');
    });
    await test(`${name}: cancelling link preserves contents`, async () => {
      await reset(); activate('[data-command="createLink"]');
      button('[data-link-cancel]').click();
      assert(canvas.innerHTML === '<p>Alpha beta</p>', 'Cancel changed content');
    });
    await test(`${name}: paragraph clears malformed outer headings at a caret`, async () => {
      await reset();
      const outer = document.createElement('h3');
      const inner = document.createElement('h2');
      const p = document.createElement('p'); p.textContent = 'Legacy heading';
      inner.append(p); outer.append(inner); canvas.replaceChildren(outer);
      const range = document.createRange(); range.setStart(p.firstChild, 5); range.collapse(true);
      window.getSelection().removeAllRanges(); window.getSelection().addRange(range);
      document.dispatchEvent(new Event('selectionchange'));
      activate('[data-block="p"]');
      assert(!canvas.querySelector('h2,h3'), 'Outer heading survived');
      assert(canvas.textContent === 'Legacy heading', 'Text lost');
      assert(button('[data-block="p"]').getAttribute('aria-pressed') === 'true', 'Paragraph inactive');
    });
    await test(`${name}: heading to paragraph inside list with collapsed cursor`, async () => {
      await reset('<ul><li><h2>List heading</h2></li></ul>');
      const range = document.createRange(); range.setStart(canvas.querySelector('h2').firstChild, 4); range.collapse(true);
      window.getSelection().removeAllRanges(); window.getSelection().addRange(range);
      document.dispatchEvent(new Event('selectionchange'));
      activate('[data-block="p"]');
      assert(!canvas.querySelector('h2,h3,ul,li') && canvas.querySelector('p'), 'List conversion failed');
      assert(canvas.textContent === 'List heading', 'List text changed');
    });
    for (const collapsed of [false, true]) {
      await test(`${name}: bullet to paragraph removes bullets (caret=${collapsed})`, async () => {
        await reset(); activate('[data-command="insertUnorderedList"]');
        assert(canvas.querySelector('li'), 'Bullet not created');
        if (collapsed) window.getSelection().collapseToEnd();
        document.dispatchEvent(new Event('selectionchange'));
        activate('[data-block="p"]');
        assert(!canvas.querySelector('ul,ol,li'), 'Bullet remains after paragraph conversion');
        assert(canvas.querySelector('p')?.textContent === 'Alpha beta', 'Paragraph text changed');
        assert(button('[data-command="insertUnorderedList"]').getAttribute('aria-pressed') === 'false', 'Bullet button active');
        window.getSelection().collapseToEnd();
        document.execCommand('insertParagraph');
        document.execCommand('insertText', false, 'Next line');
        assert(!canvas.querySelector('li') && canvas.lastElementChild.tagName === 'P', 'Bullet returned below paragraph');
        assert(editor.querySelector('textarea').value.includes('Next line'), 'Form not synchronized');
      });
    }
    await test(`${name}: leaving empty last bullet preserves earlier items`, async () => {
      await reset('<ul><li>Keep this bullet</li><li><br></li></ul>');
      const range = document.createRange();
      range.setStart(canvas.querySelector('li:last-child'), 0); range.collapse(true);
      window.getSelection().removeAllRanges(); window.getSelection().addRange(range);
      document.dispatchEvent(new Event('selectionchange'));
      activate('[data-block="p"]');
      document.execCommand('insertText', false, 'Plain paragraph');
      document.execCommand('insertParagraph');
      document.execCommand('insertText', false, 'Still plain');
      assert(canvas.querySelectorAll('li').length === 1, 'Extra bullet remains');
      assert(canvas.querySelector('li').textContent === 'Keep this bullet', 'Earlier bullet modified');
      assert(canvas.lastElementChild.tagName === 'P' && canvas.lastElementChild.textContent === 'Still plain', 'Next line not plain paragraph');
    });
  }
  await test('Repeated formset events do not register duplicate toggles', async () => {
    clone.dispatchEvent(new CustomEvent('formset:added', {bubbles:true}));
    clone.dispatchEvent(new CustomEvent('formset:added', {bubbles:true}));
    const canvas = added.querySelector('.medium-canvas');
    canvas.innerHTML = '<p>Once</p>'; canvas.focus();
    const range = document.createRange(); range.selectNodeContents(canvas.firstChild);
    window.getSelection().removeAllRanges(); window.getSelection().addRange(range);
    document.dispatchEvent(new Event('selectionchange'));
    added.querySelector('[data-command="bold"]').click();
    assert(canvas.querySelector('b,strong'), 'Handler skipped or toggled twice');
  });
  await test('Formatting one editor does not modify another', async () => {
    const before = editors[0].querySelector('.medium-canvas').innerHTML;
    const canvas = added.querySelector('.medium-canvas');
    canvas.focus();
    const range = document.createRange(); range.selectNodeContents(canvas);
    window.getSelection().removeAllRanges(); window.getSelection().addRange(range);
    document.dispatchEvent(new Event('selectionchange'));
    added.querySelector('[data-command="bold"]').click();
    assert(editors[0].querySelector('.medium-canvas').innerHTML === before, 'Other editor changed');
  });
  for (const [vocabIndex, editor] of [editors[0], editors[1], added].entries()) await test(`Vocabulary ${vocabIndex}: insert, preview, source roundtrip, replace, remove and isolation`, async () => {
    const canvas = editor.querySelector('.medium-canvas');
    const waitFor = async fn => { for (let i=0;i<100;i++) { if(fn()) return; await new Promise(r=>setTimeout(r,20)); } throw Error('Timed out'); };
    assert(editor.querySelector('[data-vocabulary]'), 'Missing post toolbar button');
    assert(editors[1].querySelector('[data-vocabulary]') && added.querySelector('[data-vocabulary]'), 'Missing book note toolbar button');
    canvas.innerHTML = '<p>Before</p>'; canvas.focus();
    const range = document.createRange(); range.selectNodeContents(canvas.firstChild); range.collapse(false);
    window.getSelection().removeAllRanges(); window.getSelection().addRange(range); document.dispatchEvent(new Event('selectionchange'));
    editor.querySelector('[data-vocabulary]').click();
    await waitFor(()=>editor.querySelector('[data-vocabulary-pick="42"]'));
    const dialog = editor.querySelector('.medium-vocabulary-dialog');
    assert(dialog && dialog.open, 'Missing admin-themed dialog');
    const input = dialog.querySelector('[data-vocabulary-search]'), label = input.closest('label');
    assert(Math.abs(input.getBoundingClientRect().width - label.getBoundingClientRect().width) < 2, 'Search input does not fill label');
    assert(getComputedStyle(dialog.querySelector('[data-vocabulary-find]')).borderRadius === '4px', 'Search button style missing');
    assert(dialog.querySelector('.medium-vocabulary-actions [data-vocabulary-cancel]'), 'Missing dialog footer');
    editor.querySelector('[data-vocabulary-pick="42"]').click();
    await waitFor(()=>canvas.textContent.includes('A modest view.'));
    assert(canvas.querySelector('[data-vocabulary-block]').contentEditable === 'false', 'Preview is editable');
    canvas.dispatchEvent(new Event('input'));
    const source = editor.querySelector('textarea');
    assert(source.value.includes('<p data-vocabulary-id="42"></p>'), 'Reference missing');
    assert(!source.value.includes('A modest view.') && !source.value.includes('Hapus sisipan'), 'Saved preview HTML');
    editor.querySelector('[data-html-toggle]').click(); editor.querySelector('[data-html-toggle]').click();
    await waitFor(()=>canvas.textContent.includes('A modest view.'));
    canvas.querySelector('[data-vocabulary-action="replace"]').click();
    await waitFor(()=>editor.querySelector('[data-vocabulary-pick="43"]'));
    editor.querySelector('[data-vocabulary-pick="43"]').click();
    await waitFor(()=>canvas.textContent.includes('Draf (tidak tampil di publik)'));
    canvas.querySelector('[data-vocabulary-action="after"]').click();
    assert(window.getSelection().anchorNode.parentElement.closest('.medium-canvas') === canvas, 'Cannot type after card');
    canvas.querySelector('[data-vocabulary-action="remove"]').click();
    assert(!source.value.includes('data-vocabulary-id'), 'Remove did not sync');
    assert(canvas.textContent.includes('Before'), 'Prose lost');
    canvas.innerHTML = '<p data-vocabulary-id="999"></p>'; await waitFor(()=>canvas.textContent.includes('Catatan tidak tersedia'));
    canvas.dispatchEvent(new Event('input'));
    assert(source.value.includes('data-vocabulary-id="999"'), 'Missing reference discarded');
    editor.querySelector('[data-html-toggle]').click(); source.value='<p>Ready</p>'; editor.querySelector('[data-html-toggle]').click();
  });
  document.querySelector('#summary').textContent = `${passed} passed, ${failed} failed`;
  document.title = `${failed ? 'FAIL' : 'PASS'} — Editor toggles`;
});
