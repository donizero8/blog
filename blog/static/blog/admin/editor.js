document.addEventListener("DOMContentLoaded", () => {
  const initializedEditors = new WeakSet();
  function initializeEditor(wrapper) {
    // Django clones the empty inline's markup, but not its event listeners.
    // Never initialize that template or trust a cloned data attribute.
    if (wrapper.closest(".empty-form") || wrapper.querySelector("textarea")?.name.includes("__prefix__")) return;
    if (initializedEditors.has(wrapper)) return;
    initializedEditors.add(wrapper);
    wrapper.dataset.editorInitialized = "true";
    wrapper.closest(".form-row")?.classList.add("has-medium-editor");
    const canvas = wrapper.querySelector(".medium-canvas");
    const textarea = wrapper.querySelector("textarea");
    const imageDialog = wrapper.querySelector("[data-image-dialog]");
    const imageControls = wrapper.querySelector("[data-image-controls]");
    const emojiToggle = wrapper.querySelector("[data-emoji-toggle]");
    const emojiPicker = wrapper.querySelector("[data-emoji-picker]");
    const draftStatus = wrapper.querySelector("[data-draft-status]");
    const baselineHtml = textarea.value;
    const draftKey = `dony-notebook:editor-draft:${window.location.pathname}:${textarea.name}`;
    const localDraftEnabled = !/^\/admin\/blog\/post\/add\/?$/.test(window.location.pathname);
    let sourceMode = false;
    const htmlToggle = wrapper.querySelector("[data-html-toggle]");
    let savedRange = null;
    let selectedImage = null;
    let draftTimer = null;
    let draftReady = false;
    document.execCommand("defaultParagraphSeparator", false, "p");
    document.execCommand("styleWithCSS", false, false);

    function normalizedHtml() {
      if (sourceMode) return textarea.value;
      const clone = canvas.cloneNode(true);
      clone.querySelectorAll('[data-vocabulary-block]').forEach(block => {
        const marker = document.createElement('p');
        marker.dataset.vocabularyId = block.dataset.vocabularyBlock;
        block.replaceWith(marker);
      });
      clone.querySelectorAll("[data-video-block]").forEach((block) => {
        const frame = block.querySelector("iframe.youtube-embed");
        if (frame) block.replaceWith(frame);
        else block.remove();
      });
      clone.querySelectorAll("b, i").forEach((element) => {
        const semantic = document.createElement(element.tagName === "B" ? "strong" : "em");
        semantic.innerHTML = element.innerHTML;
        element.replaceWith(semantic);
      });
      clone.querySelectorAll("p > ul, p > ol").forEach((list) => {
        const paragraph = list.parentElement;
        paragraph.replaceWith(...paragraph.childNodes);
      });
      Array.from(clone.childNodes).forEach((child) => {
        if (child.nodeType === Node.TEXT_NODE && child.textContent.trim()) {
          const paragraph = document.createElement("p");
          child.replaceWith(paragraph);
          paragraph.appendChild(child);
        } else if (child.nodeType === Node.ELEMENT_NODE && child.tagName === "DIV") {
          const paragraph = document.createElement("p");
          paragraph.innerHTML = child.innerHTML || "<br>";
          child.replaceWith(paragraph);
        }
      });
      return clone.innerHTML;
    }

    function setDraftStatus(message, warning = false) {
      draftStatus.textContent = message;
      draftStatus.classList.toggle("is-warning", warning);
    }

    function persistLocalDraft() {
      if (!draftReady || !localDraftEnabled) return;
      window.clearTimeout(draftTimer);
      const html = normalizedHtml();
      textarea.value = html;
      try {
        if (html === baselineHtml) {
          window.localStorage.removeItem(draftKey);
          setDraftStatus("Tidak ada perubahan lokal yang belum disimpan.");
          return;
        }
        window.localStorage.setItem(draftKey, JSON.stringify({html, updatedAt: Date.now()}));
        const time = new Intl.DateTimeFormat("id-ID", {hour: "2-digit", minute: "2-digit"}).format(new Date());
        setDraftStatus(`Draft lokal tersimpan pada ${time}.`);
      } catch (error) {
        setDraftStatus("Draft tidak dapat disimpan di browser ini.", true);
      }
    }

    function scheduleLocalDraft() {
      window.clearTimeout(draftTimer);
      draftTimer = window.setTimeout(persistLocalDraft, 500);
    }

    const sync = () => {
      textarea.value = normalizedHtml();
      if (draftReady) scheduleLocalDraft();
    };
    if (!canvas.innerHTML.trim()) canvas.innerHTML = "<p><br></p>";
    try {
      if (!localDraftEnabled) {
        window.localStorage.removeItem(draftKey);
        setDraftStatus("Artikel baru selalu dimulai kosong; draft lokal tidak digunakan.");
      }
      const savedDraft = JSON.parse(window.localStorage.getItem(draftKey) || "null");
      if (localDraftEnabled && savedDraft?.html && savedDraft.html !== baselineHtml) {
        const draftTemplate = document.createElement("template");
        draftTemplate.innerHTML = savedDraft.html;
        draftTemplate.content.querySelectorAll("iframe.youtube-embed").forEach((frame) => {
          frame.setAttribute("referrerpolicy", "strict-origin-when-cross-origin");
        });
        canvas.innerHTML = safeSourceHtml(draftTemplate.innerHTML);
        textarea.value = savedDraft.html;
        setDraftStatus("Draft lokal dipulihkan. Perubahan Anda belum disimpan ke server.");
      } else if (localDraftEnabled && savedDraft) {
        window.localStorage.removeItem(draftKey);
      }
    } catch (error) {
      try { window.localStorage.removeItem(draftKey); } catch (storageError) { /* unavailable */ }
      setDraftStatus("Draft lokal yang rusak telah diabaikan.", true);
    }
    function enhanceVideos() {
      canvas.querySelectorAll("iframe.youtube-embed").forEach((frame) => {
        if (frame.closest("[data-video-block]")) return;
        const block = document.createElement("div");
        block.dataset.videoBlock = "";
        block.className = "medium-video-block";
        block.contentEditable = "false";
        const controls = document.createElement("div");
        controls.className = "medium-video-actions";
        for (const [action, label] of [["after", "Tulis setelah video"], ["remove", "Hapus video"]]) {
          const button = document.createElement("button");
          button.type = "button";
          button.dataset.videoAction = action;
          button.textContent = label;
          controls.appendChild(button);
        }
        frame.before(block);
        block.append(controls, frame);
      });
    }
    canvas.addEventListener("click", (event) => {
      const button = event.target.closest("[data-video-action]");
      if (!button) return;
      event.preventDefault();
      const block = button.closest("[data-video-block]");
      let paragraph = block.nextElementSibling;
      if (!paragraph || paragraph.tagName !== "P") {
        paragraph = document.createElement("p");
        paragraph.appendChild(document.createElement("br"));
        block.after(paragraph);
      }
      if (button.dataset.videoAction === "remove") block.remove();
      canvas.focus();
      const range = document.createRange();
      range.selectNodeContents(paragraph);
      range.collapse(true);
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
      rememberSelection();
      sync();
      updateToolbar();
    });
    enhanceVideos();
    new MutationObserver(enhanceVideos).observe(canvas, {childList: true, subtree: true});
    draftReady = true;
    canvas.addEventListener("input", sync);
    canvas.addEventListener("blur", sync);
    window.addEventListener("pagehide", persistLocalDraft);


    const vocabularyButton = wrapper.querySelector('[data-vocabulary]');
    let vocabularyDialog, replacingVocabulary = null, vocabularySearch;
    let vocabularyRequest = 0;
    async function vocabularyData(params) {
      const response = await fetch(wrapper.dataset.vocabularyUrl + '?' + new URLSearchParams(params), {signal:AbortSignal.timeout(10000)});
      if (!response.ok) throw Error('Vocabulary tidak dapat dimuat. Periksa izin Anda.');
      return response.json();
    }
    function enhanceVocabulary() {
      if (!vocabularyButton) return;
      const blocks = [];
      canvas.querySelectorAll('p[data-vocabulary-id]').forEach(marker => {
        if (marker.closest('pre,code') || !/^[1-9][0-9]{0,17}$/.test(marker.dataset.vocabularyId)) return;
        const block = document.createElement('div');
        block.dataset.vocabularyBlock = marker.dataset.vocabularyId;
        block.className = 'medium-vocabulary-block'; block.contentEditable = 'false';
        const title = document.createElement('strong'); title.dataset.vocabularyTitle = ''; title.textContent = 'Memuat vocabulary…';
        const definition = document.createElement('p'); definition.dataset.vocabularyDefinition = '';
        const actions = document.createElement('div');
        for (const [action, label] of [['replace','Ganti vocabulary'], ['after','Tulis setelah kartu'], ['remove','Hapus sisipan']]) {
          const button = document.createElement('button'); button.type = 'button'; button.dataset.vocabularyAction = action; button.textContent = label; actions.append(button);
        }
        block.append(title, definition, actions); marker.replaceWith(block); blocks.push(block);
      });
      if (!blocks.length) return;
      // Chunk limits match the staff-only endpoint; repeated IDs are fetched once.
      const ids = [...new Set(blocks.map(block => block.dataset.vocabularyBlock))];
      for (let start = 0; start < ids.length; start += 100) {
        const chunk = ids.slice(start, start + 100);
        vocabularyData({ids:chunk.join(',')}).then(data => {
          const notes = new Map(data.notes.map(note => [String(note.id), note]));
          blocks.filter(block => chunk.includes(block.dataset.vocabularyBlock)).forEach(block => {
            if (!canvas.contains(block)) return;
            const note = notes.get(block.dataset.vocabularyBlock);
            block.querySelector('[data-vocabulary-title]').textContent = note ? `${note.word} · ${note.part_of_speech}${note.status === 'published' ? '' : ' — Draf (tidak tampil di publik)'}` : 'Catatan tidak tersedia';
            block.querySelector('[data-vocabulary-definition]').textContent = note?.definition || '';
          });
        }).catch(() => blocks.forEach(block => { block.querySelector('[data-vocabulary-title]').textContent = 'Pratinjau tidak tersedia; referensi tetap tersimpan.'; }));
      }
    }
    function closeVocabulary() {
      vocabularyRequest++;
      vocabularyDialog.close(); canvas.focus({preventScroll:true}); restoreSelection();
    }
    async function searchVocabulary() {
      const request = ++vocabularyRequest;
      const status = vocabularyDialog.querySelector('[data-vocabulary-status]');
      const results = vocabularyDialog.querySelector('[data-vocabulary-results]');
      results.replaceChildren(); status.textContent = 'Memuat…';
      try {
        const data = await vocabularyData({q:vocabularySearch.value});
        if (request !== vocabularyRequest || !vocabularyDialog.open) return;
        status.textContent = data.notes.length ? 'Pilih catatan. Draf tidak ditampilkan pada artikel publik.' : 'Belum ada catatan yang cocok. Buat catatan di menu Vocabulary terlebih dahulu.';
        data.notes.forEach(note => {
          const button = document.createElement('button'); button.type = 'button';
          button.dataset.vocabularyPick = String(note.id);
          button.textContent = `${note.word} (${note.part_of_speech})${note.status === 'published' ? '' : ' — Draf'}: ${note.definition}`;
          button.addEventListener('click', () => {
            closeVocabulary();
            const marker = document.createElement('p'); marker.dataset.vocabularyId = note.id;
            if (replacingVocabulary && canvas.contains(replacingVocabulary)) replacingVocabulary.replaceWith(marker);
            else {
              let block = selectionElement();
              while (block && block !== canvas && block.parentElement !== canvas) block = block.parentElement;
              if (block && block !== canvas) block.after(marker); else canvas.append(marker);
            }
            const paragraph = document.createElement('p'); paragraph.append(document.createElement('br')); marker.after(paragraph);
            enhanceVocabulary(); focusTableNode(paragraph);
          });
          results.append(button);
        });
      } catch (error) { if (request === vocabularyRequest) status.textContent = error.message; }
    }
    if (vocabularyButton) {
      vocabularyDialog = document.createElement('dialog'); vocabularyDialog.className = 'medium-image-dialog medium-vocabulary-dialog';
      vocabularyDialog.dataset.vocabularyDialog = ''; vocabularyDialog.setAttribute('aria-label','Sisipkan vocabulary');
      vocabularyDialog.innerHTML = '<div class="medium-dialog-body"><h3>Sisipkan vocabulary</h3><label>Cari kata<input data-vocabulary-search maxlength="120"></label><button type="button" class="button" data-vocabulary-find>Cari</button><p role="status" data-vocabulary-status></p><div data-vocabulary-results></div><div class="medium-vocabulary-actions"><button type="button" class="button" data-vocabulary-cancel>Batal</button></div></div>';
      wrapper.append(vocabularyDialog); vocabularySearch = vocabularyDialog.querySelector('[data-vocabulary-search]');
      vocabularyButton.addEventListener('mousedown', event => { rememberSelection(); event.preventDefault(); });
      vocabularyButton.addEventListener('click', event => {
        prepareToolbarAction(event); replacingVocabulary = null; vocabularyDialog.showModal(); vocabularySearch.focus(); searchVocabulary();
      });
      vocabularyDialog.querySelector('[data-vocabulary-find]').addEventListener('click', searchVocabulary);
      vocabularySearch.addEventListener('keydown', event => { if (event.key === 'Enter') { event.preventDefault(); searchVocabulary(); } });
      vocabularyDialog.querySelector('[data-vocabulary-cancel]').addEventListener('click', closeVocabulary);
      vocabularyDialog.addEventListener('cancel', event => { event.preventDefault(); closeVocabulary(); });
      canvas.addEventListener('click', event => {
        const button = event.target.closest('[data-vocabulary-action]'); if (!button) return;
        event.preventDefault(); const block = button.closest('[data-vocabulary-block]');
        if (button.dataset.vocabularyAction === 'replace') {
          rememberSelection(); replacingVocabulary = block; vocabularyDialog.showModal(); vocabularySearch.focus(); searchVocabulary(); return;
        }
        let paragraph = block.nextElementSibling;
        if (!paragraph || paragraph.tagName !== 'P') { paragraph = document.createElement('p'); paragraph.append(document.createElement('br')); block.after(paragraph); }
        if (button.dataset.vocabularyAction === 'remove') block.remove();
        focusTableNode(paragraph);
      });
      enhanceVocabulary();
      new MutationObserver(enhanceVocabulary).observe(canvas, {childList:true, subtree:true});
    }

    // Parse source in an inert document; never insert executable pasted markup.
    function safeSourceHtml(html) {
      const parsed = new DOMParser().parseFromString(html, "text/html");
      const tags = new Set("p br h2 h3 strong em b i u s a span small blockquote ul ol li pre code img iframe table thead tbody tfoot tr th td caption".split(" "));
      parsed.body.querySelectorAll("script,style,object,embed,svg,math,template").forEach(node => node.remove());
      parsed.body.querySelectorAll("*").forEach(node => {
        const tag = node.localName;
        if (!tags.has(tag)) { node.replaceWith(...node.childNodes); return; }
        const allowed = {
          p: ["data-vocabulary-id"],
          td: ["colspan", "rowspan"], th: ["colspan", "rowspan"],
          a: ["href", "title", "target", "rel", "class"],
          span: ["class"], img: ["src", "alt", "class", "loading", "width", "height", "referrerpolicy"],
          iframe: ["src", "class", "title", "allowfullscreen", "loading", "referrerpolicy"],
        }[tag] || [];
        for (const attr of [...node.attributes]) {
          if (!allowed.includes(attr.name)) node.removeAttribute(attr.name);
        }
        if (tag === 'p' && node.hasAttribute('data-vocabulary-id') && !/^[1-9][0-9]{0,17}$/.test(node.dataset.vocabularyId)) node.removeAttribute('data-vocabulary-id');
        if (tag === 'td' || tag === 'th') {
          for (const [attr, max] of [['colspan', 10], ['rowspan', 20]]) {
            const value = node.getAttribute(attr);
            if (value !== null && (!/^[1-9][0-9]?$/.test(value) || Number(value) > max)) node.removeAttribute(attr);
          }
        }
        for (const attr of ["href", "src"]) {
          if (!node.hasAttribute(attr)) continue;
          try {
            const url = new URL(node.getAttribute(attr), window.location.href);
            if (!["http:", "https:", ...(tag === "a" ? ["mailto:"] : [])].includes(url.protocol)) node.removeAttribute(attr);
          } catch { node.removeAttribute(attr); }
        }
        if (tag === "iframe") {
          if (!/^https:\/\/www\.youtube-nocookie\.com\/embed\/[A-Za-z0-9_-]{11}$/.test(node.getAttribute("src") || "")) {
            node.remove();
          } else {
            node.className = "youtube-embed";
            node.setAttribute("referrerpolicy", "strict-origin-when-cross-origin");
          }
        }
      });
      return parsed.body.innerHTML;
    }

    htmlToggle.addEventListener("click", () => {
      if (!sourceMode) {
        sync();
        sourceMode = true;
        closeEmojiPicker();
        imageControls.hidden = true;
        selectedImage = null;
      } else {
        canvas.innerHTML = safeSourceHtml(textarea.value) || "<p><br></p>";
        sourceMode = false;
        savedRange = null;
        enhanceVideos();
        enhanceVocabulary();
        sync();
      }
      wrapper.classList.toggle("is-source-mode", sourceMode);
      canvas.hidden = sourceMode;
      htmlToggle.textContent = sourceMode ? "Visual" : "HTML";
      htmlToggle.setAttribute("aria-pressed", String(sourceMode));
      htmlToggle.title = sourceMode ? "Kembali ke tampilan visual" : "Edit kode HTML";
      wrapper.querySelectorAll(".medium-toolbar button").forEach(button => {
        if (button !== htmlToggle) button.disabled = sourceMode;
      });
      wrapper.querySelector(".medium-hint").textContent = sourceMode
        ? "Edit atau hapus tag HTML di sini. Tag dan atribut yang tidak diizinkan dibuang saat kembali ke tampilan visual atau menyimpan."
        : "⌘/Ctrl + Enter untuk masuk/keluar blok kode. Tekan Esc atau Enter dua kali untuk kembali ke paragraf.";
      (sourceMode ? textarea : canvas).focus();
      updateToolbar();
    });
    textarea.addEventListener("input", () => { if (sourceMode) sync(); });

    function rememberSelection() {
      const selection = window.getSelection();
      if (selection?.rangeCount && canvas.contains(selection.anchorNode)) {
        savedRange = selection.getRangeAt(0).cloneRange();
      }
    }

    function restoreSelection() {
      if (!savedRange || !canvas.contains(savedRange.commonAncestorContainer)) return false;
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(savedRange);
      return true;
    }

    function selectionElement() {
      const selection = window.getSelection();
      if (!selection?.rangeCount || !canvas.contains(selection.anchorNode)) return null;
      return selection.anchorNode.nodeType === Node.ELEMENT_NODE
        ? selection.anchorNode
        : selection.anchorNode.parentElement;
    }

    function setActive(button, active) {
      button.classList.toggle("is-active", active);
      button.setAttribute("aria-pressed", String(active));
    }

    function updateToolbar() {
      const node = selectionElement();
      if (!node) return;
      wrapper.querySelectorAll("[data-block], [data-command], [data-code], [data-inline-code]").forEach((button) => {
        let active = false;
        if (button.dataset.block) {
          const block = node.closest("p, h2, h3, blockquote, pre, li, div");
          active = block?.tagName.toLowerCase() === button.dataset.block;
          if (button.dataset.block === "p" && (
            !block || block === canvas || block.tagName === "DIV"
          )) active = true;
        } else if (button.hasAttribute("data-inline-code")) {
          active = Boolean(node.closest("code")) && !node.closest("pre");
        } else if (button.hasAttribute("data-code")) {
          active = Boolean(node.closest("pre"));
        } else if (button.dataset.command === "bold") {
          active = document.queryCommandState("bold");
        } else if (button.dataset.command === "italic") {
          active = document.queryCommandState("italic");
        } else if (button.dataset.command === "createLink") {
          active = Boolean(node.closest("a"));
        } else if (button.dataset.value === "blockquote") {
          active = Boolean(node.closest("blockquote"));
        } else if (button.dataset.command === "insertUnorderedList") {
          active = Boolean(node.closest("ul"));
        }
        setActive(button, active);
      });
    }

    wrapper.querySelectorAll("[data-block], [data-command], [data-code], [data-inline-code]").forEach((button) => {
      button.setAttribute("aria-pressed", "false");
      button.addEventListener("mousedown", (event) => {
        rememberSelection();
        event.preventDefault();
      });
    });
    document.addEventListener("selectionchange", () => {
      rememberSelection();
      updateToolbar();
    });
    canvas.addEventListener("keyup", updateToolbar);
    canvas.addEventListener("mouseup", updateToolbar);
    canvas.addEventListener("input", updateToolbar);

    function prepareToolbarAction(event) {
      rememberSelection();
      event.preventDefault();
      canvas.focus({preventScroll: true});
      restoreSelection();
      // Older formatBlock calls can leave headings around lists/paragraphs.
      // Remove invalid outer blocks while keeping the selection's text nodes.
      const range = window.getSelection()?.rangeCount ? window.getSelection().getRangeAt(0) : null;
      const endpoints = range && [range.startContainer, range.startOffset, range.endContainer, range.endOffset];
      canvas.querySelectorAll('h2, h3, p').forEach((block) => {
        if (block.querySelector('p, h2, h3, ul, ol, pre, blockquote')) {
          block.replaceWith(...block.childNodes);
        }
      });
      if (endpoints && canvas.contains(endpoints[0]) && canvas.contains(endpoints[2])) {
        const restored = document.createRange();
        restored.setStart(endpoints[0], Math.min(endpoints[1], endpoints[0].length ?? endpoints[0].childNodes.length));
        restored.setEnd(endpoints[2], Math.min(endpoints[3], endpoints[2].length ?? endpoints[2].childNodes.length));
        window.getSelection().removeAllRanges();
        window.getSelection().addRange(restored);
      }
      rememberSelection();
    }

    const tableDialog = document.createElement('dialog');
    tableDialog.className = 'medium-image-dialog';
    tableDialog.setAttribute('data-table-dialog', '');
    tableDialog.setAttribute('aria-label', 'Tabel');
    tableDialog.innerHTML = `<div class="medium-dialog-body">
      <div class="medium-dialog-header"><h3>Tabel</h3><button type="button" data-table-cancel aria-label="Tutup tabel">×</button></div>
      <label>Jumlah baris (termasuk judul)<input data-table-rows type="number" min="1" max="20" value="3"></label>
      <label>Jumlah kolom<input data-table-cols type="number" min="1" max="10" value="3"></label>
      <p>Baris pertama menjadi judul kolom. Tabel disisipkan setelah paragraf saat ini. Tab berpindah sel; Esc keluar dari tabel.</p>
      <div data-table-cell-actions class="medium-dialog-actions" hidden>
        <button type="button" data-table-merge="right">Gabung ke kanan</button>
        <button type="button" data-table-merge="down">Gabung ke bawah</button>
        <button type="button" data-table-split>Pisahkan sel</button>
      </div>
      <p data-table-status role="status"></p>
      <div class="medium-dialog-actions"><button type="button" data-table-remove>Hapus tabel</button><button type="button" data-table-cancel>Batal</button><button type="button" data-table-insert>Sisipkan tabel</button></div>
    </div>`;
    wrapper.append(tableDialog);
    let selectedTable = null;
    let selectedCell = null;
    // Map logical coordinates, including slots covered by rowspan/colspan.
    // A section boundary (thead/tbody/tfoot) is never merged across.
    function cellGrid(cell) {
      const section = cell?.parentElement?.parentElement;
      if (!section || !['THEAD', 'TBODY', 'TFOOT'].includes(section.tagName)) return null;
      const rows = [...section.rows], grid = [], positions = new Map();
      if (rows.length > 200) return null;
      for (let r = 0; r < rows.length; r++) {
        grid[r] ||= [];
        let c = 0;
        for (const item of rows[r].cells) {
          while (grid[r][c]) c++;
          const h = item.rowSpan, w = item.colSpan;
          if (h < 1 || h > 20 || w > 10 || c + w > 100 || r + h > rows.length) return null;
          positions.set(item, {r, c, h, w});
          for (let y = r; y < r + h; y++) {
            grid[y] ||= [];
            for (let x = c; x < c + w; x++) {
              if (grid[y][x]) return null;
              grid[y][x] = item;
            }
          }
          c += w;
        }
      }
      return {rows, grid, positions};
    }
    function mergeTarget(cell, direction) {
      const map = cellGrid(cell), pos = map?.positions.get(cell);
      if (!pos) return null;
      const other = direction === 'right' ? map.grid[pos.r]?.[pos.c + pos.w] : map.grid[pos.r + pos.h]?.[pos.c];
      const target = map.positions.get(other);
      if (!target || other.tagName !== cell.tagName) return null;
      if (direction === 'right' && (target.r !== pos.r || target.h !== pos.h || pos.w + target.w > 10)) return null;
      if (direction === 'down' && (target.c !== pos.c || target.w !== pos.w || pos.h + target.h > 20)) return null;
      return other;
    }

    const tableRows = tableDialog.querySelector('[data-table-rows]');
    const tableCols = tableDialog.querySelector('[data-table-cols]');
    function closeTableDialog() {
      tableDialog.close(); canvas.focus({preventScroll:true}); restoreSelection();
    }
    function focusTableNode(node) {
      const range = document.createRange(); range.selectNodeContents(node); range.collapse(true);
      const selection = window.getSelection(); selection.removeAllRanges(); selection.addRange(range);
      canvas.focus({preventScroll:true}); rememberSelection(); sync(); updateToolbar();
    }
    function exitTable(table) {
      let next = table.nextElementSibling;
      if (!next || next.tagName !== 'P') {
        next = document.createElement('p'); next.append(document.createElement('br')); table.after(next);
      }
      focusTableNode(next);
    }
    const tableButton = wrapper.querySelector('[data-table]');
    tableButton.addEventListener('mousedown', event => { rememberSelection(); event.preventDefault(); });
    tableButton.addEventListener('click', event => {
      prepareToolbarAction(event);
      selectedTable = selectionElement()?.closest('table');
      selectedCell = selectionElement()?.closest('td,th');
      tableDialog.querySelector('[data-table-cell-actions]').hidden = !selectedCell;
      tableDialog.querySelectorAll('[data-table-merge]').forEach(button => {
        button.disabled = !mergeTarget(selectedCell, button.dataset.tableMerge);
      });
      tableDialog.querySelector('[data-table-split]').disabled = !cellGrid(selectedCell) || !(selectedCell?.colSpan > 1 || selectedCell?.rowSpan > 1);
      tableDialog.querySelector('[data-table-remove]').hidden = !selectedTable;
      tableDialog.querySelector('[data-table-status]').textContent = '';
      tableDialog.showModal(); tableRows.focus();
    });
    tableDialog.querySelectorAll('[data-table-cancel]').forEach(button => button.addEventListener('click', closeTableDialog));
    tableDialog.addEventListener('cancel', event => { event.preventDefault(); closeTableDialog(); });
    tableDialog.querySelector('[data-table-insert]').addEventListener('click', () => {
      const rows = Number(tableRows.value), cols = Number(tableCols.value);
      if (!Number.isInteger(rows) || rows < 1 || rows > 20 || !Number.isInteger(cols) || cols < 1 || cols > 10) {
        tableDialog.querySelector('[data-table-status]').textContent = 'Isi 1–20 baris dan 1–10 kolom dengan bilangan bulat.';
        return;
      }
      closeTableDialog();
      const table = document.createElement('table');
      const head = table.createTHead(), body = table.createTBody();
      for (let r = 0; r < rows; r++) {
        const row = (r === 0 ? head : body).insertRow();
        for (let c = 0; c < cols; c++) {
          const cell = document.createElement(r === 0 ? 'th' : 'td'); cell.append(document.createElement('br')); row.append(cell);
        }
      }
      let block = selectionElement();
      while (block && block !== canvas && block.parentElement !== canvas) block = block.parentElement;
      if (block && block !== canvas) block.after(table); else canvas.append(table);
      const after = document.createElement('p'); after.append(document.createElement('br')); table.after(after);
      focusTableNode(table.rows[0].cells[0]);
    });
    tableDialog.querySelector('[data-table-remove]').addEventListener('click', () => {
      closeTableDialog();
      if (selectedTable && canvas.contains(selectedTable)) { exitTable(selectedTable); selectedTable.remove(); rememberSelection(); sync(); }
    });
    tableDialog.querySelectorAll('[data-table-merge]').forEach(button => button.addEventListener('click', () => {
      const direction = button.dataset.tableMerge;
      const other = mergeTarget(selectedCell, direction);
      if (!other || !canvas.contains(selectedCell)) return;
      closeTableDialog();
      if (selectedCell.textContent.trim() && other.textContent.trim()) selectedCell.append(document.createElement('br'));
      selectedCell.append(...other.childNodes);
      if (direction === 'right') selectedCell.colSpan += other.colSpan;
      else selectedCell.rowSpan += other.rowSpan;
      other.remove(); focusTableNode(selectedCell);
    }));
    tableDialog.querySelector('[data-table-split]').addEventListener('click', () => {
      const map = cellGrid(selectedCell), pos = map?.positions.get(selectedCell);
      if (!pos || !canvas.contains(selectedCell)) return;
      closeTableDialog();
      selectedCell.removeAttribute('colspan'); selectedCell.removeAttribute('rowspan');
      for (let r = pos.r; r < pos.r + pos.h; r++) {
        for (let c = pos.c; c < pos.c + pos.w; c++) {
          if (r === pos.r && c === pos.c) continue;
          const blank = document.createElement(selectedCell.tagName.toLowerCase()); blank.append(document.createElement('br'));
          const next = [...map.rows[r].cells].find(cell => (map.positions.get(cell)?.c ?? -1) > c);
          map.rows[r].insertBefore(blank, next || null);
        }
      }
      focusTableNode(selectedCell);
    });
    canvas.addEventListener('keydown', event => {
      const cell = selectionElement()?.closest('td,th');
      if (!cell || !canvas.contains(cell)) return;
      const table = cell.closest('table');
      if (event.key === 'Escape') { event.preventDefault(); exitTable(table); }
      if (event.key === 'Tab') {
        event.preventDefault();
        const cells = [...table.rows].flatMap(row => [...row.cells]);
        const next = cells[cells.indexOf(cell) + (event.shiftKey ? -1 : 1)];
        if (next) focusTableNode(next);
        else if (!event.shiftKey) exitTable(table);
      }
    });

    const linkDialog = document.createElement('dialog');
    linkDialog.className = 'medium-image-dialog';
    linkDialog.setAttribute('data-link-dialog', '');
    linkDialog.setAttribute('aria-label', 'Sisipkan atau ubah tautan');
    linkDialog.innerHTML = `<div class="medium-dialog-body">
      <div class="medium-dialog-header"><h3>Tautan</h3><button type="button" data-link-cancel aria-label="Tutup">×</button></div>
      <label>Teks tautan<input type="text" data-link-text></label>
      <label>URL tautan<input type="url" data-link-url placeholder="https://example.com"></label>
      <p data-link-status role="status"></p>
      <div class="medium-dialog-actions"><button type="button" data-link-remove>Hapus tautan</button><button type="button" data-link-cancel>Batal</button><button type="button" data-link-save>Simpan tautan</button></div>
    </div>`;
    wrapper.append(linkDialog);
    const linkUrl = linkDialog.querySelector('[data-link-url]');
    const linkText = linkDialog.querySelector('[data-link-text]');
    const linkStatus = linkDialog.querySelector('[data-link-status]');
    let editedLink = null;
    function openLinkDialog() {
      editedLink = selectionElement()?.closest('a');
      if (editedLink?.classList.contains('place-card')) return;
      linkUrl.value = editedLink?.getAttribute('href') || '';
      linkText.value = editedLink?.textContent || window.getSelection().toString();
      linkStatus.textContent = '';
      linkDialog.querySelector('[data-link-remove]').hidden = !editedLink;
      rememberSelection();
      linkDialog.showModal();
      linkUrl.focus();
    }
    function closeLinkDialog() {
      linkDialog.close();
      canvas.focus({preventScroll:true});
      restoreSelection();
      updateToolbar();
    }
    linkDialog.querySelectorAll('[data-link-cancel]').forEach(button => button.addEventListener('click', closeLinkDialog));
    linkDialog.addEventListener('cancel', event => { event.preventDefault(); closeLinkDialog(); });
    linkDialog.addEventListener('keydown', event => {
      if (event.key === 'Enter' && event.target.matches('input')) {
        event.preventDefault();
        linkDialog.querySelector('[data-link-save]').click();
      }
    });
    linkDialog.querySelector('[data-link-save]').addEventListener('click', () => {
      let url;
      try {
        url = new URL(linkUrl.value.trim());
        if (!['https:', 'http:', 'mailto:'].includes(url.protocol)) throw new Error();
      } catch {
        linkStatus.textContent = 'Masukkan URL lengkap dengan https://, http://, atau mailto:.';
        return;
      }
      closeLinkDialog();
      if (editedLink && canvas.contains(editedLink)) {
        editedLink.setAttribute('href', url.href);
        if (linkText.value && linkText.value !== editedLink.textContent) editedLink.textContent = linkText.value;
      } else {
        const selection = window.getSelection();
        if (selection.isCollapsed || linkText.value !== selection.toString()) {
          document.execCommand('insertText', false, linkText.value || url.href);
          const range = window.getSelection().getRangeAt(0);
          const length = (linkText.value || url.href).length;
          range.setStart(range.endContainer, Math.max(0, range.endOffset - length));
          selection.removeAllRanges(); selection.addRange(range);
        }
        document.execCommand('createLink', false, url.href);
      }
      rememberSelection(); sync(); updateToolbar();
    });
    linkDialog.querySelector('[data-link-remove]').addEventListener('click', () => {
      closeLinkDialog();
      if (editedLink && canvas.contains(editedLink)) editedLink.replaceWith(...editedLink.childNodes);
      rememberSelection(); sync(); updateToolbar();
    });

    wrapper.querySelectorAll("[data-command]").forEach((button) => {
      button.addEventListener("click", (event) => {
        prepareToolbarAction(event);
        let command = button.dataset.command;
        let value = button.dataset.value || null;
        if (command === "createLink") {
          openLinkDialog();
          return;
        }
        if (
          button.dataset.command === "formatBlock"
          && button.dataset.value === "blockquote"
          && selectionElement()?.closest("blockquote")
        ) {
          value = "p";
        }
        document.execCommand(command, false, value);
        sync();
        updateToolbar();
      });
    });
    wrapper.querySelectorAll("[data-block]").forEach((button) => {
      button.addEventListener("click", (event) => {
        prepareToolbarAction(event);
        const block = button.dataset.block;
        if (block === "p") {
          // formatBlock alone wraps list text in <p> but leaves its bullet.
          // Remove list formatting from the selection before making paragraphs.
          if (document.queryCommandState("insertUnorderedList")) {
            document.execCommand("insertUnorderedList", false, null);
          } else if (document.queryCommandState("insertOrderedList")) {
            document.execCommand("insertOrderedList", false, null);
          }
        }
        const active = selectionElement()?.closest("p, h2, h3, pre")?.tagName.toLowerCase() === block;
        document.execCommand("formatBlock", false, active ? "p" : block);
        sync();
        updateToolbar();
      });
    });

    const youtubeButton = wrapper.querySelector("[data-youtube]");
    const youtubeDialog = wrapper.querySelector("[data-youtube-dialog]");
    const youtubeInput = youtubeDialog.querySelector("[data-youtube-html]");
    const youtubeStatus = youtubeDialog.querySelector("[data-youtube-status]");
    youtubeButton.addEventListener("mousedown", (event) => {
      event.preventDefault();
      rememberSelection();
    });
    youtubeButton.addEventListener("click", () => {
      rememberSelection();
      youtubeInput.value = "";
      youtubeStatus.textContent = "";
      youtubeDialog.showModal();
      youtubeInput.focus();
    });
    youtubeDialog.querySelectorAll("[data-youtube-cancel]").forEach((button) => {
      button.addEventListener("click", () => youtubeDialog.close());
    });
    youtubeInput.addEventListener("keydown", (event) => {
      if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
        event.preventDefault();
        youtubeDialog.querySelector("[data-youtube-insert]").click();
      }
    });
    youtubeDialog.querySelector("[data-youtube-insert]").addEventListener("click", () => {
      const value = youtubeInput.value;
      let id;
      try {
        // Parse in an inert template; never insert the supplied HTML into the page.
        const template = document.createElement("template");
        template.innerHTML = value.trim();
        const frames = template.content.querySelectorAll("iframe");
        if (frames.length !== 1) throw new Error();
        const url = new URL(frames[0].getAttribute("src"));
        if (url.protocol !== "https:" || url.username || url.password || url.port) throw new Error();
        if (!["youtube.com", "www.youtube.com", "youtube-nocookie.com", "www.youtube-nocookie.com"].includes(url.hostname)) throw new Error();
        id = url.pathname.match(/^\/embed\/([A-Za-z0-9_-]{11})\/?$/)?.[1];
        if (!/^[A-Za-z0-9_-]{11}$/.test(id || "")) throw new Error();
      } catch {
        youtubeStatus.textContent = "Kode embed tidak valid. Tempel HTML iframe untuk satu video YouTube, bukan URL.";
        youtubeInput.focus();
        return;
      }
      youtubeDialog.close();
      canvas.focus();
      if (!restoreSelection()) {
        const range = document.createRange();
        range.selectNodeContents(canvas);
        range.collapse(false);
        window.getSelection().removeAllRanges();
        window.getSelection().addRange(range);
      }
      document.execCommand("insertHTML", false, `<iframe class="youtube-embed" src="https://www.youtube-nocookie.com/embed/${id}" title="Video YouTube" loading="lazy" referrerpolicy="strict-origin-when-cross-origin" allowfullscreen></iframe><p><br></p>`);
      rememberSelection();
      sync();
      updateToolbar();
    });

    const locationButton = wrapper.querySelector("[data-location]");
    const locationDialog = wrapper.querySelector("[data-location-dialog]");
    const locationName = locationDialog.querySelector("[data-location-name]");
    const locationUrl = locationDialog.querySelector("[data-location-url]");
    const locationNote = locationDialog.querySelector("[data-location-note]");
    const locationStatus = locationDialog.querySelector("[data-location-status]");
    const locationInsert = locationDialog.querySelector("[data-location-insert]");

    locationButton.addEventListener("mousedown", (event) => {
      event.preventDefault();
      rememberSelection();
    });
    locationButton.addEventListener("click", () => {
      locationName.value = "";
      locationUrl.value = "";
      locationNote.value = "";
      locationStatus.textContent = "";
      locationDialog.showModal();
      locationName.focus();
    });
    locationDialog.querySelectorAll("[data-location-cancel]").forEach((button) => {
      button.addEventListener("click", () => locationDialog.close());
    });
    locationDialog.addEventListener("keydown", (event) => {
      if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
        event.preventDefault();
        locationInsert.click();
      }
    });
    locationInsert.addEventListener("click", async () => {
      const name = locationName.value.trim();
      const rawUrl = locationUrl.value.trim();
      const note = locationNote.value.trim();
      if (!name || !rawUrl) {
        locationStatus.textContent = "Isi nama tempat dan URL Google Maps.";
        return;
      }
      locationInsert.disabled = true;
      locationStatus.textContent = "Memeriksa dan membersihkan URL…";
      try {
        const data = new FormData();
        data.append("url", rawUrl);
        const csrfToken = wrapper.closest("form")?.querySelector("[name=csrfmiddlewaretoken]")?.value;
        const response = await fetch(wrapper.querySelector("[data-maps-resolve-url]").dataset.mapsResolveUrl, {
          method: "POST",
          headers: {"X-CSRFToken": csrfToken},
          body: data,
        });
        const result = await response.json();
        if (!response.ok) throw new Error(result.error || "URL Google Maps tidak dapat diproses.");

        const card = document.createElement("a");
        card.className = "place-card";
        card.href = result.url;
        card.target = "_blank";
        card.rel = "noopener noreferrer";
        card.title = `Buka ${name} di Google Maps`;
        const icon = document.createElement("span");
        icon.className = "place-card-icon";
        icon.textContent = "📍";
        const copy = document.createElement("span");
        copy.className = "place-card-copy";
        const heading = document.createElement("strong");
        heading.textContent = name;
        const detail = document.createElement("small");
        detail.textContent = note || "Open location in Google Maps ↗";
        copy.append(heading, detail);
        card.append(icon, copy);

        const range = savedRange && canvas.contains(savedRange.commonAncestorContainer)
          ? savedRange
          : document.createRange();
        if (!savedRange || !canvas.contains(range.commonAncestorContainer)) {
          range.selectNodeContents(canvas);
          range.collapse(false);
        }
        range.deleteContents();
        range.insertNode(card);
        const paragraph = document.createElement("p");
        paragraph.appendChild(document.createElement("br"));
        card.after(paragraph);
        locationDialog.close();
        canvas.focus();
        const cursor = document.createRange();
        cursor.selectNodeContents(paragraph);
        cursor.collapse(true);
        window.getSelection().removeAllRanges();
        window.getSelection().addRange(cursor);
        rememberSelection();
        sync();
        updateToolbar();
      } catch (error) {
        locationStatus.textContent = error.message || "URL Google Maps tidak dapat diproses.";
      } finally {
        locationInsert.disabled = false;
      }
    });

    function closeEmojiPicker() {
      emojiPicker.hidden = true;
      emojiToggle.setAttribute("aria-expanded", "false");
    }

    emojiToggle.addEventListener("mousedown", (event) => {
      event.preventDefault();
      rememberSelection();
    });
    emojiToggle.addEventListener("click", () => {
      emojiPicker.hidden = !emojiPicker.hidden;
      emojiToggle.setAttribute("aria-expanded", String(!emojiPicker.hidden));
    });
    emojiPicker.querySelectorAll("[data-emoji]").forEach((button) => {
      button.addEventListener("click", (event) => {
        prepareToolbarAction(event);
        document.execCommand("insertText", false, button.dataset.emoji);
        rememberSelection();
        closeEmojiPicker();
        sync();
        updateToolbar();
      });
    });
    document.addEventListener("mousedown", (event) => {
      if (!event.target.closest(".medium-emoji-menu")) closeEmojiPicker();
    });

    function currentCodeBlock() {
      const selection = window.getSelection();
      if (!selection?.rangeCount || !canvas.contains(selection.anchorNode)) return null;
      const node = selection.anchorNode.nodeType === Node.ELEMENT_NODE
        ? selection.anchorNode
        : selection.anchorNode.parentElement;
      return node?.closest("pre") || null;
    }

    function exitCodeBlock() {
      const pre = currentCodeBlock();
      if (!pre) return false;
      const paragraph = document.createElement("p");
      paragraph.appendChild(document.createElement("br"));
      pre.after(paragraph);
      const range = document.createRange();
      range.setStart(paragraph, 0);
      range.collapse(true);
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
      canvas.focus();
      sync();
      updateToolbar();
      return true;
    }

    const toggleCode = () => {
      if (!exitCodeBlock()) document.execCommand("formatBlock", false, "pre");
      sync();
      updateToolbar();
    };
    wrapper.querySelector("[data-code]").addEventListener("click", (event) => {
      prepareToolbarAction(event);
      document.execCommand("formatBlock", false, currentCodeBlock() ? "p" : "pre");
      sync();
      updateToolbar();
    });
    wrapper.querySelector("[data-inline-code]").addEventListener("click", event => {
      prepareToolbarAction(event);
      const selection = window.getSelection();
      if (!selection?.rangeCount) return;
      const range = selection.getRangeAt(0);
      const start = range.startContainer.nodeType === Node.ELEMENT_NODE ? range.startContainer : range.startContainer.parentElement;
      const end = range.endContainer.nodeType === Node.ELEMENT_NODE ? range.endContainer : range.endContainer.parentElement;
      if (!canvas.contains(start) || !canvas.contains(end) || start.closest('pre') || end.closest('pre')) return;
      const code = start.closest('code');
      if (code && code.contains(end)) {
        // Keep the existing text nodes so the selection survives unwrapping.
        const endpoints = [range.startContainer, range.startOffset, range.endContainer, range.endOffset];
        const first = code.firstChild, last = code.lastChild;
        code.replaceWith(...code.childNodes);
        if (endpoints[0] === code || endpoints[2] === code) {
          if (first && last) { range.setStartBefore(first); range.setEndAfter(last); }
        } else {
          range.setStart(endpoints[0], endpoints[1]); range.setEnd(endpoints[2], endpoints[3]);
        }
      } else {
        if (range.collapsed || !range.toString().trim()) return;
        const fragment = range.cloneContents();
        if (start.closest('p,h2,h3,li,blockquote,div') !== end.closest('p,h2,h3,li,blockquote,div') ||
            fragment.querySelector('p,div,h2,h3,pre,li,ul,ol,blockquote,br,img,iframe')) return;
        const inline = document.createElement('code');
        const content = range.extractContents();
        content.querySelectorAll('code').forEach(node => node.replaceWith(...node.childNodes));
        inline.append(content);
        range.insertNode(inline);
        range.selectNodeContents(inline);
      }
      selection.removeAllRanges(); selection.addRange(range);
      rememberSelection(); sync(); updateToolbar();
    });

    canvas.addEventListener("keydown", (event) => {
      if (event.key === 'Escape' && emojiPicker.hidden && !selectionElement()?.closest('pre')) {
        const selection = window.getSelection();
        const range = selection?.rangeCount ? selection.getRangeAt(0) : null;
        // ArrowRight can leave the caret just after <code> while the browser
        // still inherits its typing format. Escape must handle that boundary.
        const previous = range?.collapsed && range.startContainer.nodeType === Node.ELEMENT_NODE
          ? range.startContainer.childNodes[range.startOffset - 1] : null;
        const code = selectionElement()?.closest('code') || (previous?.nodeName === 'CODE' ? previous : null);
        if (code && canvas.contains(code)) {
          event.preventDefault();
          const spacer = document.createTextNode('\u00a0');
          code.after(spacer);
          const cursor = document.createRange(); cursor.setStart(spacer, 1); cursor.collapse(true);
          const selection = window.getSelection(); selection.removeAllRanges(); selection.addRange(cursor);
          rememberSelection(); sync(); updateToolbar();
          return;
        }
      }

      if (event.key === "Enter" && !event.shiftKey && !event.ctrlKey && !event.metaKey && !event.altKey && !event.isComposing) {
        const selection = window.getSelection();
        const quote = selectionElement()?.closest("blockquote");
        if (quote && canvas.contains(quote) && selection?.rangeCount && selection.isCollapsed) {
          const trailing = selection.getRangeAt(0).cloneRange();
          trailing.setEnd(quote, quote.childNodes.length);
          const remainder = trailing.cloneContents();
          // A trailing placeholder <br> is not content. Leave mid-quote edits
          // and Shift+Enter to the browser; Enter at the end exits the quote.
          if (!remainder.textContent && !remainder.querySelector("img, iframe, video, hr")) {
            event.preventDefault();
            const paragraph = document.createElement("p");
            paragraph.appendChild(document.createElement("br"));
            quote.after(paragraph);
            if (!quote.textContent && !quote.querySelector("img, iframe, video, hr")) quote.remove();
            const cursor = document.createRange();
            cursor.setStart(paragraph, 0);
            cursor.collapse(true);
            selection.removeAllRanges();
            selection.addRange(cursor);
            rememberSelection();
            sync();
            updateToolbar();
            return;
          }
        }
      }
      if (event.key === "Escape" && !emojiPicker.hidden) {
        event.preventDefault();
        closeEmojiPicker();
        return;
      }
      if ((event.metaKey || event.ctrlKey) && event.key === "Enter") {
        event.preventDefault();
        toggleCode();
        return;
      }
      const pre = currentCodeBlock();
      if (pre && event.key === "Escape") {
        event.preventDefault();
        exitCodeBlock();
        return;
      }
      if (pre && event.key === "Enter" && pre.textContent.endsWith("\n")) {
        event.preventDefault();
        pre.textContent = pre.textContent.slice(0, -1);
        exitCodeBlock();
      }
    });

    function selectImage(image) {
      selectedImage = image;
      imageControls.hidden = !image;
      imageControls.querySelectorAll("[data-image-size]").forEach((button) => {
        setActive(button, Boolean(image?.classList.contains(`image-${button.dataset.imageSize}`)));
      });
    }

    canvas.addEventListener("click", (event) => {
      selectImage(event.target.closest("img.article-image"));
    });
    wrapper.querySelectorAll("[data-image-size]").forEach((button) => {
      button.addEventListener("click", (event) => {
        event.preventDefault();
        if (!selectedImage) return;
        selectedImage.classList.remove("image-small", "image-medium", "image-large");
        selectedImage.classList.add(`image-${button.dataset.imageSize}`);
        sync();
        selectImage(selectedImage);
      });
    });
    wrapper.querySelector("[data-image-remove]").addEventListener("click", (event) => {
      event.preventDefault();
      if (!selectedImage) return;
      selectedImage.remove();
      selectImage(null);
      sync();
    });

    wrapper.querySelector("[data-image]").addEventListener("click", (event) => {
      event.preventDefault();
      rememberSelection();
      imageDialog.querySelector("[data-image-file]").value = "";
      imageDialog.querySelector("[data-image-url]").value = "";
      imageDialog.querySelector("[data-image-alt]").value = "";
      imageDialog.querySelector("[data-image-initial-size]").value = "medium";
      imageDialog.querySelector("[data-image-status]").textContent = "";
      imageDialog.showModal();
    });
    imageDialog.querySelectorAll("[data-image-cancel]").forEach((button) => {
      button.addEventListener("click", () => imageDialog.close());
    });
    imageDialog.querySelector("[data-image-file]").addEventListener("change", (event) => {
      if (event.target.files.length) imageDialog.querySelector("[data-image-url]").value = "";
    });
    imageDialog.querySelector("[data-image-url]").addEventListener("input", (event) => {
      if (event.target.value.trim()) imageDialog.querySelector("[data-image-file]").value = "";
    });

    function insertImage({src, width, height, external = false}) {
      const image = document.createElement("img");
      const size = imageDialog.querySelector("[data-image-initial-size]").value;
      image.src = src;
      image.alt = imageDialog.querySelector("[data-image-alt]").value.trim();
      image.className = `article-image image-${size}`;
      image.loading = "lazy";
      if (width) image.width = width;
      if (height) image.height = height;
      if (external) image.referrerPolicy = "no-referrer";

      const range = savedRange && canvas.contains(savedRange.commonAncestorContainer)
        ? savedRange
        : document.createRange();
      if (!savedRange || !canvas.contains(range.commonAncestorContainer)) {
        range.selectNodeContents(canvas);
        range.collapse(false);
      }
      range.deleteContents();
      range.insertNode(image);
      const paragraph = document.createElement("p");
      paragraph.appendChild(document.createElement("br"));
      image.after(paragraph);
      imageDialog.close();
      canvas.focus();
      selectImage(image);
      sync();
    }

    imageDialog.querySelector("[data-image-upload]").addEventListener("click", async () => {
      const fileInput = imageDialog.querySelector("[data-image-file]");
      const urlInput = imageDialog.querySelector("[data-image-url]");
      const status = imageDialog.querySelector("[data-image-status]");
      const uploadButton = imageDialog.querySelector("[data-image-upload]");
      const rawUrl = urlInput.value.trim();
      if (!fileInput.files.length && !rawUrl) {
        status.textContent = "Pilih file atau masukkan URL gambar.";
        return;
      }
      uploadButton.disabled = true;
      try {
        if (rawUrl) {
          const url = new URL(rawUrl);
          if (!['http:', 'https:'].includes(url.protocol)) {
            throw new Error("URL gambar harus menggunakan http:// atau https://.");
          }
          insertImage({src: url.href, external: true});
          return;
        }

        const data = new FormData();
        data.append("image", fileInput.files[0]);
        status.textContent = "Mengompresi dan mengunggah…";
        const csrfToken = wrapper.closest("form")?.querySelector("[name=csrfmiddlewaretoken]")?.value;
        const response = await fetch(wrapper.querySelector("[data-image-upload-url]").dataset.imageUploadUrl, {
          method: "POST",
          headers: {"X-CSRFToken": csrfToken},
          body: data,
        });
        const result = await response.json();
        if (!response.ok) throw new Error(result.error || "Gambar gagal diunggah.");
        insertImage({src: result.url, width: result.width, height: result.height});
      } catch (error) {
        status.textContent = error instanceof TypeError
          ? "URL gambar tidak valid."
          : error.message;
      } finally {
        uploadButton.disabled = false;
      }
    });
    wrapper.closest("form")?.addEventListener("submit", () => {
      sync();
      persistLocalDraft();
    });
  }

  function initializeEditorsWithin(root) {
    if (root.matches?.("[data-medium-editor]")) initializeEditor(root);
    root.querySelectorAll?.("[data-medium-editor]").forEach(initializeEditor);
  }

  document.querySelectorAll("[data-medium-editor]").forEach(initializeEditor);
  document.addEventListener("formset:added", (event) => {
    initializeEditorsWithin(event.target);
  });
  // Django admin has emitted formset events through both native DOM events and
  // jQuery across releases. Observing inserted inline rows keeps dynamically
  // added BookNote editors working regardless of which event implementation is
  // present. Initialization remains safe because each wrapper is marked once.
  new MutationObserver((mutations) => {
    mutations.forEach((mutation) => {
      mutation.addedNodes.forEach((node) => {
        if (node.nodeType !== Node.ELEMENT_NODE) return;
        window.queueMicrotask(() => initializeEditorsWithin(node));
      });
    });
  }).observe(document.body, {childList: true, subtree: true});
});
