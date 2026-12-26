/**
 * SmartDine AI - Staff, Attendance & Shift Management
 */
import { apiRequest } from '../../shared/api.js';
import { requireAuth, logout } from '../../shared/auth.js';
import { escapeHtml, formatDateTime, setLoading, setupModalHandlers, showToast } from '../../shared/utils.js';

const currentUser = requireAuth(['owner', 'manager']);

const userDisplayNameEl = document.getElementById('user-display-name');
const userRoleBadgeEl = document.getElementById('user-role-badge');
const btnLogout = document.getElementById('btn-logout');
const errorEl = document.getElementById('staff-error');

const statTotalEl = document.getElementById('stat-total-staff');
const statActiveEl = document.getElementById('stat-active-staff');
const statCheckedInEl = document.getElementById('stat-checked-in');
const statShiftsEl = document.getElementById('stat-shifts');

const tabButtons = document.querySelectorAll('.tab-btn[data-tab]');
const tabPanels = {
  employees: document.getElementById('tab-employees'),
  attendance: document.getElementById('tab-attendance'),
  shifts: document.getElementById('tab-shifts'),
};

const employeesBodyEl = document.getElementById('employees-body');
const attendanceBodyEl = document.getElementById('attendance-body');
const attSelectEl = document.getElementById('att-employee-select');
const shiftsEmptyEl = document.getElementById('shifts-empty');
const shiftsGridEl = document.getElementById('shifts-grid');

const empModalEl = document.getElementById('employee-modal');
const empModalTitleEl = document.getElementById('emp-modal-title');
const empForm = document.getElementById('employee-form');
const empFormErrorEl = document.getElementById('emp-form-error');
const empIdInput = document.getElementById('emp-id');
const empNameInput = document.getElementById('emp-name');
const empEmailInput = document.getElementById('emp-email');
const empPhoneInput = document.getElementById('emp-phone');
const empRoleInput = document.getElementById('emp-role');
const empShiftInput = document.getElementById('emp-shift');
const empJoinDateInput = document.getElementById('emp-join-date');
const empCodeInput = document.getElementById('emp-code');
const empStatusInput = document.getElementById('emp-status');
const empPasswordInput = document.getElementById('emp-password');
const pwdHintEl = document.getElementById('pwd-hint');
const btnSaveEmployee = document.getElementById('btn-save-employee');

let isSavingEmployee = false;

const shiftModalEl = document.getElementById('shift-modal');
const shiftModalTitleEl = document.getElementById('shift-modal-title');
const shiftForm = document.getElementById('shift-form');
const shiftIdInput = document.getElementById('shift-id');
const shiftNameInput = document.getElementById('shift-name');
const shiftStartInput = document.getElementById('shift-start');
const shiftEndInput = document.getElementById('shift-end');
const shiftChecklistEl = document.getElementById('shift-employees-checklist');

let allStaff = [];
let allAttendance = [];
let allShifts = [];

function updateSummaryCards() {
  statTotalEl.textContent = String(allStaff.length);
  statActiveEl.textContent = String(allStaff.filter((s) => s.is_active).length);
  statCheckedInEl.textContent = String(allAttendance.filter((a) => !a.check_out).length);
  statShiftsEl.textContent = String(allShifts.length);
}

function renderEmployees() {
  if (allStaff.length === 0) {
    employeesBodyEl.innerHTML = '<tr><td colspan="9" class="empty-note">No employees found.</td></tr>';
    return;
  }

  employeesBodyEl.innerHTML = allStaff
    .map((emp) => {
      const badgeCls = emp.is_active ? 'badge-success' : 'badge-error';
      const statusTxt = emp.is_active ? 'Active' : 'Inactive';
      const lastLogin = emp.last_login ? formatDateTime(emp.last_login) : 'Never';
      const roleLabel = emp.role === 'chef' ? 'Kitchen' : emp.role;
      return `
        <tr>
          <td>${escapeHtml(emp.employee_id)}</td>
          <td><strong>${escapeHtml(emp.full_name)}</strong></td>
          <td>${escapeHtml(emp.email)}</td>
          <td>${escapeHtml(emp.phone || '-')}</td>
          <td>${escapeHtml(roleLabel)}</td>
          <td><span class="badge ${badgeCls}">${statusTxt}</span></td>
          <td>${escapeHtml(emp.join_date || '-')}</td>
          <td>${escapeHtml(lastLogin)}</td>
          <td>
            <button type="button" class="btn btn-outline btn-sm" data-edit-emp="${emp.id}">Edit</button>
            <button type="button" class="btn btn-danger btn-sm" data-del-emp="${emp.id}">Deactivate</button>
          </td>
        </tr>
      `;
    })
    .join('');

  attSelectEl.innerHTML = allStaff
    .filter((s) => s.is_active)
    .map(
      (s) =>
        `<option value="${s.id}">${escapeHtml(s.full_name)} (${escapeHtml(s.employee_id)})</option>`
    )
    .join('');
}

function renderAttendance() {
  if (allAttendance.length === 0) {
    attendanceBodyEl.innerHTML = '<tr><td colspan="6" class="empty-note">No attendance logs yet.</td></tr>';
    return;
  }

  attendanceBodyEl.innerHTML = allAttendance
    .map((a) => {
      const checkOut = a.check_out ? formatDateTime(a.check_out) : '<span class="badge badge-pending">Active</span>';
      const hrs = a.working_hours !== null && a.working_hours !== undefined ? `${a.working_hours} hrs` : '-';
      return `
        <tr>
          <td>${escapeHtml(a.employee_id)}</td>
          <td><strong>${escapeHtml(a.employee_name)}</strong></td>
          <td>${escapeHtml(a.role)}</td>
          <td>${escapeHtml(formatDateTime(a.check_in))}</td>
          <td>${checkOut}</td>
          <td class="num">${escapeHtml(hrs)}</td>
        </tr>
      `;
    })
    .join('');
}

function renderShifts() {
  if (allShifts.length === 0) {
    shiftsGridEl.innerHTML = '';
    shiftsEmptyEl.hidden = false;
    return;
  }
  shiftsEmptyEl.hidden = true;

  shiftsGridEl.innerHTML = allShifts
    .map((s) => {
      const membersHtml =
        s.assigned_employees && s.assigned_employees.length > 0
          ? s.assigned_employees
              .map((m) => `<span class="member-pill">${escapeHtml(m.full_name)}</span>`)
              .join('')
          : '<span class="muted-hint">No employees assigned</span>';

      return `
        <article class="shift-card">
          <div class="shift-card-top">
            <span class="shift-title">${escapeHtml(s.name)}</span>
            <span class="shift-time">${escapeHtml(String(s.start_time).slice(0, 5))} – ${escapeHtml(String(s.end_time).slice(0, 5))}</span>
          </div>
          <div class="shift-members">${membersHtml}</div>
          <div class="shift-actions">
            <button type="button" class="btn btn-outline btn-sm" data-edit-shift="${s.id}">Edit</button>
            <button type="button" class="btn btn-danger btn-sm" data-del-shift="${s.id}">Delete</button>
          </div>
        </article>
      `;
    })
    .join('');
}

async function loadAll() {
  errorEl.hidden = true;
  try {
    const [staff, attendance, shifts] = await Promise.all([
      apiRequest('/staff'),
      apiRequest('/attendance'),
      apiRequest('/shifts'),
    ]);
    allStaff = Array.isArray(staff) ? staff : [];
    allAttendance = Array.isArray(attendance) ? attendance : [];
    allShifts = Array.isArray(shifts) ? shifts : [];

    renderEmployees();
    renderAttendance();
    renderShifts();
    updateSummaryCards();
  } catch (err) {
    errorEl.textContent = err.message || 'Failed to load staff data.';
    errorEl.hidden = false;
  }
}

function clearEmployeeFieldErrors() {
  empFormErrorEl.hidden = true;
  empFormErrorEl.textContent = '';
  [
    [empNameInput, 'err-emp-name'],
    [empEmailInput, 'err-emp-email'],
    [empPhoneInput, 'err-emp-phone'],
    [empRoleInput, 'err-emp-role'],
    [empStatusInput, 'err-emp-status'],
    [empShiftInput, 'err-emp-shift'],
    [empPasswordInput, 'err-emp-password'],
  ].forEach(([inputEl, errId]) => {
    inputEl.classList.remove('is-invalid');
    const errEl = document.getElementById(errId);
    if (errEl) {
      errEl.hidden = true;
      errEl.textContent = '';
    }
  });
}

function setFieldError(inputEl, errId, message) {
  inputEl.classList.add('is-invalid');
  const errEl = document.getElementById(errId);
  if (errEl) {
    errEl.textContent = message;
    errEl.hidden = false;
  }
}

function validateEmployeeForm(isEdit) {
  clearEmployeeFieldErrors();
  let firstInvalid = null;

  const markInvalid = (inputEl, errId, msg) => {
    setFieldError(inputEl, errId, msg);
    if (!firstInvalid) firstInvalid = inputEl;
  };

  const name = empNameInput.value.trim().replace(/\s+/g, ' ');
  empNameInput.value = name;
  if (!name) {
    markInvalid(empNameInput, 'err-emp-name', 'Employee name is required.');
  } else if (name.length < 3 || name.length > 100) {
    markInvalid(empNameInput, 'err-emp-name', 'Employee name must be 3–100 characters.');
  } else if (!/^[A-Za-z ]+$/.test(name)) {
    markInvalid(empNameInput, 'err-emp-name', 'Employee name may contain letters and spaces only.');
  }

  const email = empEmailInput.value.trim();
  empEmailInput.value = email;
  if (!email) {
    markInvalid(empEmailInput, 'err-emp-email', 'Email is required.');
  } else if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
    markInvalid(empEmailInput, 'err-emp-email', 'Enter a valid email address.');
  }

  const phone = empPhoneInput.value.trim();
  empPhoneInput.value = phone;
  if (!phone) {
    markInvalid(empPhoneInput, 'err-emp-phone', 'Phone number is required.');
  } else if (!/^\d{10}$/.test(phone)) {
    markInvalid(empPhoneInput, 'err-emp-phone', 'Phone number must be exactly 10 numeric digits.');
  }

  if (!empRoleInput.value) {
    markInvalid(empRoleInput, 'err-emp-role', 'Role is required.');
  }

  if (empStatusInput.value !== 'true' && empStatusInput.value !== 'false') {
    markInvalid(empStatusInput, 'err-emp-status', 'Status is required.');
  }

  const password = empPasswordInput.value;
  if (!isEdit && !password) {
    markInvalid(empPasswordInput, 'err-emp-password', 'Password is required for a new employee.');
  } else if (password && password.length < 6) {
    markInvalid(empPasswordInput, 'err-emp-password', 'Password must be at least 6 characters.');
  }

  if (firstInvalid) {
    firstInvalid.focus();
    return false;
  }
  return true;
}

function populateShiftSelect(selectedShiftId = '') {
  const opts = ['<option value="">No Shift Assigned</option>'].concat(
    allShifts.map(
      (s) =>
        `<option value="${s.id}" ${String(s.id) === String(selectedShiftId) ? 'selected' : ''}>${escapeHtml(
          s.name
        )} (${escapeHtml(String(s.start_time).slice(0, 5))}–${escapeHtml(String(s.end_time).slice(0, 5))})</option>`
    )
  );
  empShiftInput.innerHTML = opts.join('');
}

function openEmployeeModal(emp = null) {
  empForm.reset();
  clearEmployeeFieldErrors();
  populateShiftSelect(emp && emp.shift_id ? emp.shift_id : '');
  if (emp) {
    empModalTitleEl.textContent = 'Edit Employee';
    empIdInput.value = String(emp.id);
    empNameInput.value = emp.full_name;
    empEmailInput.value = emp.email;
    empPhoneInput.value = emp.phone || '';
    empRoleInput.value = emp.role;
    empJoinDateInput.value = emp.join_date || '';
    empCodeInput.value = emp.employee_id || '';
    empStatusInput.value = emp.is_active ? 'true' : 'false';
    empPasswordInput.required = false;
    pwdHintEl.textContent = '(Leave blank to keep current)';
  } else {
    empModalTitleEl.textContent = 'Add Employee';
    empIdInput.value = '';
    empStatusInput.value = 'true';
    empPasswordInput.required = true;
    pwdHintEl.textContent = '(Required for new employee)';
  }
  empModalEl.hidden = false;
}

function openShiftModal(shift = null) {
  shiftForm.reset();
  const assignedIds = new Set(
    shift && shift.assigned_employees ? shift.assigned_employees.map((e) => e.id) : []
  );

  shiftChecklistEl.innerHTML = allStaff
    .filter((s) => s.is_active)
    .map(
      (s) => `
      <label class="checklist-item">
        <input type="checkbox" value="${s.id}" ${assignedIds.has(s.id) ? 'checked' : ''}>
        <span>${escapeHtml(s.full_name)} (${escapeHtml(s.role)})</span>
      </label>
    `
    )
    .join('');

  if (shift) {
    shiftModalTitleEl.textContent = 'Edit Shift';
    shiftIdInput.value = String(shift.id);
    shiftNameInput.value = shift.name;
    shiftStartInput.value = String(shift.start_time).slice(0, 5);
    shiftEndInput.value = String(shift.end_time).slice(0, 5);
  } else {
    shiftModalTitleEl.textContent = 'Add Shift';
    shiftIdInput.value = '';
  }
  shiftModalEl.hidden = false;
}

if (currentUser) {
  userDisplayNameEl.textContent = currentUser.full_name || currentUser.email;
  userRoleBadgeEl.textContent = (currentUser.role || 'owner').toUpperCase();
  btnLogout.addEventListener('click', logout);
  setupModalHandlers();

  tabButtons.forEach((btn) => {
    btn.addEventListener('click', () => {
      const target = btn.getAttribute('data-tab');
      tabButtons.forEach((b) => b.classList.toggle('active', b === btn));
      Object.entries(tabPanels).forEach(([key, panel]) => {
        panel.hidden = key !== target;
      });
    });
  });

  document.getElementById('btn-add-employee').addEventListener('click', () => openEmployeeModal(null));
  document.getElementById('btn-add-shift').addEventListener('click', () => openShiftModal(null));

  employeesBodyEl.addEventListener('click', async (e) => {
    const editBtn = e.target.closest('[data-edit-emp]');
    if (editBtn) {
      const emp = allStaff.find((s) => s.id === Number(editBtn.getAttribute('data-edit-emp')));
      if (emp) openEmployeeModal(emp);
      return;
    }

    const delBtn = e.target.closest('[data-del-emp]');
    if (delBtn) {
      const id = Number(delBtn.getAttribute('data-del-emp'));
      try {
        await apiRequest(`/staff/${id}`, { method: 'DELETE' });
        showToast('Employee deactivated', 'info');
        await loadAll();
      } catch (err) {
        showToast(err.message || 'Could not deactivate employee', 'error');
      }
    }
  });

  empForm.addEventListener('submit', async (e) => {
    e.preventDefault();
    if (isSavingEmployee) return;

    const id = empIdInput.value;
    if (!validateEmployeeForm(Boolean(id))) {
      return;
    }

    isSavingEmployee = true;
    setLoading(btnSaveEmployee, true, 'Save Employee');

    const payload = {
      full_name: empNameInput.value.trim(),
      email: empEmailInput.value.trim(),
      phone: empPhoneInput.value.trim(),
      role: empRoleInput.value,
      join_date: empJoinDateInput.value || null,
      employee_code: empCodeInput.value.trim() || null,
      is_active: empStatusInput.value === 'true',
      shift_id: empShiftInput.value ? Number(empShiftInput.value) : null,
    };
    if (empPasswordInput.value) {
      payload.password = empPasswordInput.value;
    }

    try {
      if (id) {
        await apiRequest(`/staff/${id}`, { method: 'PUT', body: JSON.stringify(payload) });
        showToast('Employee updated successfully', 'success');
      } else {
        await apiRequest('/staff', { method: 'POST', body: JSON.stringify(payload) });
        showToast('Employee added successfully', 'success');
      }
      empModalEl.hidden = true;
      await loadAll();
    } catch (err) {
      const msg = err.message || 'Could not save employee';
      empFormErrorEl.textContent = msg;
      empFormErrorEl.hidden = false;
      showToast(msg, 'error');
    } finally {
      isSavingEmployee = false;
      setLoading(btnSaveEmployee, false, 'Save Employee');
    }
  });

  document.getElementById('btn-check-in').addEventListener('click', async () => {
    const uid = Number(attSelectEl.value);
    if (!uid) return;
    try {
      await apiRequest('/attendance/check-in', {
        method: 'POST',
        body: JSON.stringify({ user_id: uid }),
      });
      showToast('Checked in', 'success');
      await loadAll();
    } catch (err) {
      showToast(err.message || 'Check-in failed', 'error');
    }
  });

  document.getElementById('btn-check-out').addEventListener('click', async () => {
    const uid = Number(attSelectEl.value);
    if (!uid) return;
    try {
      await apiRequest('/attendance/check-out', {
        method: 'POST',
        body: JSON.stringify({ user_id: uid }),
      });
      showToast('Checked out', 'success');
      await loadAll();
    } catch (err) {
      showToast(err.message || 'Check-out failed', 'error');
    }
  });

  shiftsGridEl.addEventListener('click', async (e) => {
    const editBtn = e.target.closest('[data-edit-shift]');
    if (editBtn) {
      const shift = allShifts.find((s) => s.id === Number(editBtn.getAttribute('data-edit-shift')));
      if (shift) openShiftModal(shift);
      return;
    }

    const delBtn = e.target.closest('[data-del-shift]');
    if (delBtn) {
      const id = Number(delBtn.getAttribute('data-del-shift'));
      try {
        await apiRequest(`/shifts/${id}`, { method: 'DELETE' });
        showToast('Shift deleted', 'info');
        await loadAll();
      } catch (err) {
        showToast(err.message || 'Could not delete shift', 'error');
      }
    }
  });

  shiftForm.addEventListener('submit', async (e) => {
    e.preventDefault();
    const id = shiftIdInput.value;
    const assigned = Array.from(shiftChecklistEl.querySelectorAll('input[type="checkbox"]:checked')).map(
      (cb) => Number(cb.value)
    );
    const payload = {
      name: shiftNameInput.value.trim(),
      start_time: shiftStartInput.value,
      end_time: shiftEndInput.value,
      assigned_employee_ids: assigned,
    };

    try {
      if (id) {
        await apiRequest(`/shifts/${id}`, { method: 'PUT', body: JSON.stringify(payload) });
        showToast('Shift updated', 'success');
      } else {
        await apiRequest('/shifts', { method: 'POST', body: JSON.stringify(payload) });
        showToast('Shift created', 'success');
      }
      shiftModalEl.hidden = true;
      await loadAll();
    } catch (err) {
      showToast(err.message || 'Could not save shift', 'error');
    }
  });

  loadAll();
}
