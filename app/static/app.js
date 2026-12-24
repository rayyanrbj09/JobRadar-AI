const grid = document.querySelector('#resume-grid');
const count = document.querySelector('#profile-count');
const toast = document.querySelector('#toast');
let toastTimer;

function escapeHtml(value) {
  return String(value ?? '').replace(/[&<>"']/g, (character) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[character]);
}

function dateLabel(isoDate) {
  if (!isoDate) return '';
  return new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(isoDate));
}

function showToast(message, error = false) {
  toast.textContent = message;
  toast.classList.toggle('error', error);
  toast.classList.add('visible');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toast.classList.remove('visible'), 3400);
}

async function request(url, options = {}) {
  const response = await fetch(url, options);
  if (!response.ok) {
    let message = `Request failed (${response.status}).`;
    try { message = (await response.json()).detail || message; } catch { /* keep fallback */ }
    throw new Error(message);
  }
  return response.json();
}

function cardMarkup(slot) {
  const current = slot.current_version;
  const isReady = Boolean(current);
  const history = slot.versions.map((version) => `
    <div class="history-item">
      <div class="history-info"><div class="history-title">Version ${version.version_number}${version.source === 'edit' ? ' · edited' : ''}</div><div class="history-date">${escapeHtml(dateLabel(version.created_at))}</div></div>
      <div class="history-actions">${version.is_current ? '<span class="current-mark">CURRENT</span>' : `<button class="restore-button" data-restore="${version.id}" data-slot="${slot.id}">Restore</button>`}</div>
    </div>`).join('');
  const currentDetails = current ? `
    <div class="file-summary"><div class="file-meta"><div class="file-name" title="${escapeHtml(current.filename)}">${escapeHtml(current.filename)}</div><div class="file-detail">VERSION ${current.version_number} · ${escapeHtml(dateLabel(current.created_at))}</div></div>
    ${current.has_pdf ? `<a class="download-link" href="/api/resumes/${slot.id}/versions/${current.id}/download">Download ↗</a>` : '<span class="file-detail">TEXT VERSION</span>'}</div>
    ${current.has_pdf && !current.text_extracted ? '<p class="text-empty-note">No selectable text was found. The PDF is saved, but its text editor is empty.</p>' : ''}
    <div class="editor-wrap"><label class="editor-label" for="editor-${slot.id}"><span>RESUME TEXT</span><span>Save creates a new version</span></label><textarea class="resume-editor" id="editor-${slot.id}" placeholder="Add or edit the text for this resume…">${escapeHtml(current.text_content)}</textarea></div>` : `
    <div class="empty-state"><span class="empty-icon">＋</span><span>No resume saved yet<br><label class="upload-label" for="file-${slot.id}">Upload a PDF</label></span></div>`;
  return `<article class="resume-card ${isReady ? 'ready' : ''}">
    <div class="card-top"><div><div class="slot-number">PROFILE 0${slot.id}</div><h3>${escapeHtml(slot.label)}</h3></div><span class="state ${isReady ? 'ready' : ''}">${isReady ? 'SAVED' : 'EMPTY'}</span></div>
    ${currentDetails}
    <input class="file-input" id="file-${slot.id}" type="file" accept="application/pdf,.pdf" data-upload="${slot.id}">
    <div class="card-actions"><label class="button ${isReady ? '' : 'primary'} upload-label" for="file-${slot.id}">${isReady ? 'Replace PDF' : 'Choose PDF'}</label>${isReady ? `<button class="button primary" data-save="${slot.id}">Save text version</button>` : ''}<button class="button subtle" data-history="${slot.id}" aria-expanded="true" ${slot.versions.length ? '' : 'disabled'}>${slot.versions.length ? `History · ${slot.versions.length}` : 'No history'}</button></div>
    ${slot.versions.length ? `<div class="history"><div class="history-heading">VERSION HISTORY</div>${history}</div>` : ''}
  </article>`;
}

async function loadResumes() {
  const slots = await request('/api/resumes');
  count.textContent = `${slots.filter((slot) => slot.current_version).length} / 4 ready`;
  grid.innerHTML = slots.map(cardMarkup).join('');
}

grid.addEventListener('change', async (event) => {
  const input = event.target.closest('[data-upload]');
  if (!input || !input.files?.length) return;
  const slotId = input.dataset.upload;
  const file = input.files[0];
  const body = new FormData();
  body.append('file', file);
  input.disabled = true;
  try {
    await request(`/api/resumes/${slotId}/versions`, { method: 'POST', body });
    showToast(`Resume ${slotId} saved as a new version.`);
    await loadResumes();
  } catch (error) { showToast(error.message, true); input.disabled = false; }
});

grid.addEventListener('click', async (event) => {
  const historyButton = event.target.closest('[data-history]');
  if (historyButton) {
    const history = historyButton.closest('.resume-card').querySelector('.history');
    if (history) {
      const expanded = historyButton.getAttribute('aria-expanded') === 'true';
      history.hidden = expanded;
      historyButton.setAttribute('aria-expanded', String(!expanded));
      historyButton.textContent = expanded ? `Show history · ${history.querySelectorAll('.history-item').length}` : `History · ${history.querySelectorAll('.history-item').length}`;
    }
  }
  const save = event.target.closest('[data-save]');
  const restore = event.target.closest('[data-restore]');
  if (save) {
    const slotId = save.dataset.save;
    const text = document.querySelector(`#editor-${slotId}`).value;
    save.disabled = true;
    try {
      await request(`/api/resumes/${slotId}/content`, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text }) });
      showToast(`Resume ${slotId} saved as a new text version.`);
      await loadResumes();
    } catch (error) { showToast(error.message, true); save.disabled = false; }
  }
  if (restore) {
    const { slot, restore: versionId } = restore.dataset;
    restore.disabled = true;
    try {
      await request(`/api/resumes/${slot}/versions/${versionId}/restore`, { method: 'POST' });
      showToast(`Resume ${slot} restored to that version.`);
      await loadResumes();
    } catch (error) { showToast(error.message, true); restore.disabled = false; }
  }
});

loadResumes().catch((error) => {
  grid.innerHTML = '<div class="loading-state">Could not load resume profiles. Refresh the page to try again.</div>';
  showToast(error.message, true);
});

