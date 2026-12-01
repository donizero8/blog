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

    // Parse source in an inert document; never insert executable pasted markup.
    function safeSourceHtml(html) {
      const parsed = new DOMParser().parseFromString(html, "text/html");
      const tags = new Set("p br h2 h3 strong em b i u s a span small blockquote ul ol li pre code img iframe".split(" "));
      parsed.body.querySelectorAll("script,style,object,embed,svg,math,template").forEach(node => node.remove());
      parsed.body.querySelectorAll("*").forEach(node => {
        const tag = node.localName;
        if (!tags.has(tag)) { node.replaceWith(...node.childNodes); return; }
        const allowed = {
          a: ["href", "title", "target", "rel", "class"],
          span: ["class"], img: ["src", "alt", "class", "loading", "width", "height", "referrerpolicy"],
          iframe: ["src", "class", "title", "allowfullscreen", "loading", "referrerpolicy"],
        }[tag] || [];
        for (const attr of [...node.attributes]) {
          if (!allowed.includes(attr.name)) node.removeAttribute(attr.name);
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
