document.addEventListener('DOMContentLoaded', () => {
  const root = document.querySelector('[data-vocabulary-import]');
  if (!root) return;
  const fetchButton = root.querySelector('[data-fetch-word]'), apply = root.querySelector('[data-apply-meaning]');
  const select = root.querySelector('[data-meaning]'), status = root.querySelector('[data-import-status]');
  let result = null;
  fetchButton.addEventListener('click', async () => {
    fetchButton.disabled = true; apply.hidden = true; select.hidden = true; result = null;
    status.textContent = 'Mengambil definisi…';
    try {
      const data = new FormData(); data.append('word', document.querySelector('#id_word').value);
      const response = await fetch(root.dataset.url, {method:'POST', body:data, headers:{'X-CSRFToken':document.querySelector('[name=csrfmiddlewaretoken]').value}, signal:AbortSignal.timeout(10000)});
      const payload = await response.json();
      if (!response.ok) throw Error(payload.error || 'Gagal mengambil definisi.');
      result = payload; select.replaceChildren();
      payload.options.forEach((item, i) => { const option = document.createElement('option'); option.value = i; option.textContent = `${item.part_of_speech}: ${item.definition}`; select.append(option); });
      select.hidden = false; apply.hidden = false;
      status.textContent = 'Pilih satu makna lalu klik Gunakan makna ini. Form belum berubah.';
    } catch (error) { status.textContent = error.message || 'Tidak dapat mengambil data. Isi form tetap dipertahankan.'; }
    finally { fetchButton.disabled = false; }
  });
  apply.addEventListener('click', () => {
    if (!result) return;
    const item = result.options[Number(select.value)];
    if (document.querySelector('#id_word').value.trim().toLowerCase().replace(/\s+/g, ' ') !== item.word) {
      status.textContent = 'Kata berubah. Ambil ulang data API untuk kata yang baru.'; return;
    }
    for (const key of ['part_of_speech','definition','example','license_name','license_url','phonetics','sources']) {
      const field = document.querySelector(`#id_${key}`);
      field.value = ['phonetics','sources'].includes(key) ? JSON.stringify(item[key], null, 2) : item[key];
      field.dispatchEvent(new Event('change', {bubbles:true}));
    }
    document.querySelector('#id_countability').value = '';
    document.querySelector('#id_fetched_at').value = result.fetched_at;
    status.textContent = 'Makna diterapkan pada form. Periksa lalu simpan perubahan.';
  });
});
