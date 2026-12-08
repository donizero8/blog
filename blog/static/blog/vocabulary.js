document.addEventListener('click', async event => {
  const button = event.target.closest('[data-vocabulary-play]');
  if (!button) return;
  const row = button.closest('.vocabulary-pronunciation'), audio = row.querySelector('audio'), status = row.querySelector('[data-audio-status]');
  document.querySelectorAll('.vocabulary-card audio').forEach(other => { if (other !== audio) other.pause(); });
  status.textContent = '';
  try { audio.currentTime = 0; await audio.play(); }
  catch { status.textContent = 'Audio unavailable. Please try again later.'; }
});
