const library = document.querySelector('#jd-library');
const detail = document.querySelector('#jd-detail');
const errorBox = document.querySelector('#jd-error');
const toast = document.querySelector('#jd-toast');
let toastTimer;

function escapeHtml(value) {
  return String(value ?? '').replace(/[&<>"']/g, (character) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[character]);
}

async function api(url, options = {}) {
  const response = await fetch(url, options);
  if (!response.ok) {
    let message = `Request failed (${response.status}).`;
    try { message = (await response.json()).detail || message; } catch { /* retain fallback */ }
    throw new Error(message);
  }
  if (response.status === 204) return null;
  return response.json();
}

function showToast(message, isError = false) {
  toast.textContent = message;
  toast.classList.toggle('error', isError);
  toast.classList.add('visible');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toast.classList.remove('visible'), 3200);
}

function setError(message = '') {
  errorBox.textContent = message;
  errorBox.hidden = !message;
}

function renderList(items) {
  document.querySelector('#jd-count').textContent = `${items.length} saved`;
  if (!items.length) {
    library.innerHTML = '<p class="jd-empty">No job descriptions saved yet. Paste text or upload a file to get started.</p>';
    return;
  }
  library.innerHTML = items.map((item) => `<article class="jd-list-card"><div class="jd-list-copy"><h3>${escapeHtml(item.job_title || 'Untitled job description')}</h3><p>${escapeHtml(item.company || 'Company not specified')} · ${escapeHtml(item.location || 'Location not specified')}</p><small>${escapeHtml(item.source_filename || 'Pasted text')} · ${escapeHtml(new Date(item.created_at).toLocaleString())}</small></div><div class="jd-list-actions"><button class="button" data-view="${item.id}" type="button">View</button><button class="button jd-delete" data-delete="${item.id}" type="button">Delete</button></div></article>`).join('');
}

async function loadLibrary() {
  try { renderList(await api('/api/job-descriptions')); }
  catch (error) { library.innerHTML = `<p class="jd-empty">${escapeHtml(error.message)}</p>`; }
}

function section(title, values) {
  if (!values?.length) return '';
  return `<section class="jd-detail-section"><h3>${escapeHtml(title)}</h3><ul>${values.map((value) => `<li>${escapeHtml(value)}</li>`).join('')}</ul></section>`;
}

function renderDetail(item) {
  const fields = [
    ['Company', item.company], ['Location', item.location], ['Experience', item.experience_requirements], ['Employment type', item.employment_type],
  ].map(([label, value]) => `<div class="jd-field"><span>${escapeHtml(label)}</span><b>${escapeHtml(value || 'Not specified')}</b></div>`).join('');
  detail.innerHTML = `<div class="jd-detail-head"><div><div class="eyebrow">EXTRACTED DETAILS</div><h2>${escapeHtml(item.job_title || 'Untitled job description')}</h2></div><button class="button subtle" id="jd-close-detail" type="button">Close</button></div><div class="jd-fields">${fields}</div><div class="jd-detail-columns">${section('Educational qualifications', item.educational_qualifications)}${section('Required skills', item.required_skills)}${section('Preferred skills', item.preferred_skills)}${section('Responsibilities', item.responsibilities)}</div><details class="jd-source-text"><summary>Cleaned job description text</summary><pre>${escapeHtml(item.text_content)}</pre></details>`;
  detail.hidden = false;
  detail.scrollIntoView({ behavior: 'smooth', block: 'start' });
}

document.querySelector('#jd-text-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  setError();
  const button = event.currentTarget.querySelector('button[type="submit"]');
  button.disabled = true;
  try {
    const result = await api('/api/job-descriptions/text', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text: document.querySelector('#jd-text').value }) });
    event.currentTarget.reset();
    showToast('Job description extracted and saved.');
    renderDetail(result);
    await loadLibrary();
  } catch (error) { setError(error.message); }
  finally { button.disabled = false; }
});

document.querySelector('#jd-file-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  setError();
  const input = document.querySelector('#jd-file');
  if (!input.files.length) return;
  const button = event.currentTarget.querySelector('button[type="submit"]');
  const body = new FormData();
  body.append('file', input.files[0]);
  button.disabled = true;
  try {
    const result = await api('/api/job-descriptions/upload', { method: 'POST', body });
    event.currentTarget.reset();
    showToast('File extracted and saved.');
    renderDetail(result);
    await loadLibrary();
  } catch (error) { setError(error.message); }
  finally { button.disabled = false; }
});

library.addEventListener('click', async (event) => {
  const viewButton = event.target.closest('[data-view]');
  const deleteButton = event.target.closest('[data-delete]');
  if (viewButton) {
    try { renderDetail(await api(`/api/job-descriptions/${viewButton.dataset.view}`)); }
    catch (error) { showToast(error.message, true); }
  }
  if (deleteButton) {
    if (!window.confirm('Delete this saved job description?')) return;
    try {
      await api(`/api/job-descriptions/${deleteButton.dataset.delete}`, { method: 'DELETE' });
      detail.hidden = true;
      showToast('Job description deleted.');
      await loadLibrary();
    } catch (error) { showToast(error.message, true); }
  }
});

detail.addEventListener('click', (event) => {
  if (event.target.closest('#jd-close-detail')) detail.hidden = true;
});
document.querySelector('#jd-refresh').addEventListener('click', loadLibrary);
loadLibrary();

