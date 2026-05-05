/* ── Prontuário — app.js ──────────────────────────────── */

let _subjects = [];
let _deleteId = null;

// ── Init ──────────────────────────────────────────────────

document.addEventListener('DOMContentLoaded', async () => {
  // Live date/time in header and footer
  function setDates() {
    const now = new Date();
    const fmt = now.toLocaleDateString('pt-BR', {
      weekday: 'short', day: '2-digit', month: '2-digit', year: 'numeric'
    });
    const time = now.toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' });
    const el = document.getElementById('pront-date');
    if (el) el.textContent = `${fmt} — ${time}`;
    const fe = document.getElementById('footer-date');
    if (fe) fe.textContent = `${fmt} ${time}`;
  }
  setDates();
  setInterval(setDates, 30000);

  // Load subjects into modal dropdown
  await loadSubjects();

  // Default modal date to today
  const dateInput = document.getElementById('modal-date');
  if (dateInput && !dateInput.value) {
    dateInput.value = new Date().toISOString().slice(0, 10);
  }
});

async function loadSubjects() {
  const resp = await fetch('/api/subjects');
  _subjects = await resp.json();
  const sel = document.getElementById('modal-subject');
  if (!sel) return;
  const curr = sel.value;
  sel.innerHTML = '<option value="">— Sem assunto —</option>';
  _subjects.forEach(s => {
    const o = document.createElement('option');
    o.value = s.id;
    o.textContent = s.name;
    o.style.color = s.color;
    sel.appendChild(o);
  });
  if (curr) sel.value = curr;
}

// ── Modal: Abrir / Resetar ────────────────────────────────

function openModal(data) {
  const modal = bootstrap.Modal.getOrCreateInstance(document.getElementById('itemModal'));
  resetModal();
  if (data) fillModal(data);
  modal.show();
}

function resetModal() {
  document.getElementById('modalTitle').innerHTML = '<i class="bi bi-file-medical"></i> Novo Registro';
  document.getElementById('modal-id').value = '';
  document.getElementById('modal-date').value = new Date().toISOString().slice(0, 10);
  document.getElementById('modal-time').value = '';
  document.getElementById('modal-title').value = '';
  document.getElementById('modal-notes').value = '';
  document.getElementById('modal-responsible').value = '';
  document.getElementById('modal-subject').value = '';
  document.getElementById('modal-status').value = 'pendente';
  document.getElementById('modal-has-recurrence').checked = false;
  document.getElementById('recurrence-block').style.display = 'none';
  document.getElementById('scope-block').style.display = 'none';
  document.getElementById('modal-frequency').value = 'weekly';
  document.getElementById('modal-interval').value = '1';
  document.getElementById('modal-rec-end').value = '';
  document.querySelectorAll('.dow-check').forEach(c => c.checked = false);
}

function fillModal(data) {
  document.getElementById('modalTitle').innerHTML = '<i class="bi bi-pencil"></i> Editar Registro';
  document.getElementById('modal-id').value = data.id;
  document.getElementById('modal-date').value = data.date || '';
  document.getElementById('modal-time').value = data.time || '';
  document.getElementById('modal-title').value = data.title || '';
  document.getElementById('modal-notes').value = data.notes || '';
  document.getElementById('modal-responsible').value = data.responsible || '';
  document.getElementById('modal-subject').value = data.subject_id || '';
  document.getElementById('modal-status').value = data.status || 'pendente';

  if (data.recurrence_id) {
    document.getElementById('scope-block').style.display = 'block';
  }
}

async function editItem(id) {
  const resp = await fetch(`/api/appointments/${id}`);
  if (!resp.ok) return;
  const data = await resp.json();
  openModal(data);
}

// ── Recorrência UI ────────────────────────────────────────

function toggleRecurrence() {
  const on = document.getElementById('modal-has-recurrence').checked;
  document.getElementById('recurrence-block').style.display = on ? 'block' : 'none';
  toggleDays();
}

function toggleDays() {
  const freq = document.getElementById('modal-frequency').value;
  document.getElementById('days-block').style.display = freq === 'weekly' ? 'block' : 'none';
}

// ── Salvar ────────────────────────────────────────────────

async function saveItem() {
  const id = document.getElementById('modal-id').value;
  const hasRec = document.getElementById('modal-has-recurrence').checked;
  const dow = [...document.querySelectorAll('.dow-check:checked')].map(c => parseInt(c.value));

  const body = {
    date: document.getElementById('modal-date').value,
    time: document.getElementById('modal-time').value || null,
    title: document.getElementById('modal-title').value.trim(),
    notes: document.getElementById('modal-notes').value.trim() || null,
    responsible: document.getElementById('modal-responsible').value.trim() || null,
    subject_id: document.getElementById('modal-subject').value || null,
    status: document.getElementById('modal-status').value,
  };

  if (!body.title || !body.date) {
    alert('Data e Descrição são obrigatórios.');
    return;
  }

  if (!id && hasRec) {
    body.has_recurrence = true;
    body.frequency = document.getElementById('modal-frequency').value;
    body.rec_interval = document.getElementById('modal-interval').value;
    body.rec_end_date = document.getElementById('modal-rec-end').value || null;
    body.days_of_week = dow.length ? JSON.stringify(dow) : null;
  }

  if (id) {
    body.scope = document.getElementById('modal-scope').value;
  }

  const url = id ? `/api/appointments/${id}` : '/api/appointments';
  const method = id ? 'PUT' : 'POST';

  const resp = await fetch(url, {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });

  if (resp.ok) {
    bootstrap.Modal.getInstance(document.getElementById('itemModal')).hide();
    location.reload();
  } else {
    alert('Erro ao salvar. Verifique os campos.');
  }
}

// ── Excluir ───────────────────────────────────────────────

function deleteItem(id, isRecurrent) {
  _deleteId = id;
  if (isRecurrent) {
    document.getElementById('delete-scope-label').textContent =
      'Este item possui recorrência. O que deseja excluir?';
    document.getElementById('delete-scope').style.display = 'block';
  } else {
    document.getElementById('delete-scope-label').textContent =
      'Confirmar exclusão deste item?';
    document.getElementById('delete-scope').style.display = 'none';
  }
  bootstrap.Modal.getOrCreateInstance(document.getElementById('deleteModal')).show();
}

async function confirmDelete() {
  if (!_deleteId) return;
  const scope = document.getElementById('delete-scope').value || 'single';
  const resp = await fetch(`/api/appointments/${_deleteId}?scope=${scope}`, { method: 'DELETE' });
  if (resp.ok) {
    bootstrap.Modal.getInstance(document.getElementById('deleteModal')).hide();
    location.reload();
  }
}
