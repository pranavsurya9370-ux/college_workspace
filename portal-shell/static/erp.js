const state = {
  user: null,
  needsAdminSetup: false,
  authView: 'login', // login | register | setup
  config: {
    app_name: 'College Workspace ERP',
    institution_name: 'College Administration Portal',
  },
  activeRoute: 'dashboard',
  moduleSrc: '',
  sidebarOpen: false,
  dashEM: null,
  dashCA: null,
  myRegs: [],
  myCerts: [],
  dashError: '',
  authError: '',
  authBusy: false,
};

const ICONS = {
  dashboard: '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/></svg>',
  calendar: '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="4" width="18" height="18" rx="2"/><line x1="16" y1="2" x2="16" y2="6"/><line x1="8" y1="2" x2="8" y2="6"/><line x1="3" y1="10" x2="21" y2="10"/></svg>',
  clipboard: '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2"/><rect x="8" y="2" width="8" height="4" rx="1"/></svg>',
  users: '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M23 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/></svg>',
  check: '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="9 11 12 14 22 4"/><path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"/></svg>',
  usercheck: '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M16 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="8.5" cy="7" r="4"/><polyline points="17 11 19 13 23 9"/></svg>',
  chart: '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="18" y1="20" x2="18" y2="10"/><line x1="12" y1="20" x2="12" y2="4"/><line x1="6" y1="20" x2="6" y2="14"/></svg>',
  award: '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="8" r="7"/><polyline points="8.21 13.89 7 23 12 20 17 23 15.79 13.88"/></svg>',
  upload: '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" y1="3" x2="12" y2="15"/></svg>',
  mail: '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M4 4h16c1.1 0 2 .9 2 2v12c0 1.1-.9 2-2 2H4c-1.1 0-2-.9-2-2V6c0-1.1.9-2 2-2z"/><polyline points="22,6 12,13 2,6"/></svg>',
  settings: '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/></svg>',
  logout: '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><polyline points="16 17 21 12 16 7"/><line x1="21" y1="12" x2="9" y2="12"/></svg>',
  download: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>',
  menu: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="3" y1="12" x2="21" y2="12"/><line x1="3" y1="6" x2="21" y2="6"/><line x1="3" y1="18" x2="21" y2="18"/></svg>',
};

const STAFF_NAV = [
  { section: 'Overview' },
  { id: 'dashboard', label: 'Unified Dashboard', icon: 'dashboard', module: 'Portal' },
  { section: 'Event Manager' },
  { id: 'em-events', label: 'Events', icon: 'calendar', module: 'Event Manager', src: '/modules/events/admin/events?embed=1' },
  { id: 'em-registrations', label: 'Registrations', icon: 'clipboard', module: 'Event Manager', src: '/modules/events/admin/registrations?embed=1' },
  { id: 'em-participants', label: 'Participants', icon: 'users', module: 'Event Manager', src: '/modules/events/admin/participants?embed=1' },
  { id: 'em-attendance', label: 'Attendance', icon: 'check', module: 'Event Manager', src: '/modules/events/admin/attendance?embed=1' },
  { id: 'em-coordinators', label: 'Coordinators', icon: 'usercheck', module: 'Event Manager', src: '/modules/events/admin/coordinators?embed=1' },
  { id: 'em-reports', label: 'Reports & History', icon: 'chart', module: 'Event Manager', src: '/modules/events/admin/reports?embed=1' },
  { id: 'em-settings', label: 'Portal Settings', icon: 'settings', module: 'Event Manager', src: '/modules/events/admin/settings?embed=1' },
  { section: 'Certificate Automation' },
  { id: 'ca-dashboard', label: 'Certificate Overview', icon: 'award', module: 'Certificates', src: '/modules/certificates/?embed=1&page=Dashboard' },
  { id: 'ca-uploads', label: 'Import & Batches', icon: 'upload', module: 'Certificates', src: '/modules/certificates/?embed=1&page=Uploads' },
  { id: 'ca-students', label: 'Certificate Roster', icon: 'users', module: 'Certificates', src: '/modules/certificates/?embed=1&page=Students' },
  { id: 'ca-certificates', label: 'Generate Certificates', icon: 'award', module: 'Certificates', src: '/modules/certificates/?embed=1&page=Certificates' },
  { id: 'ca-distribution', label: 'Email Distribution', icon: 'mail', module: 'Certificates', src: '/modules/certificates/?embed=1&page=Distribution' },
  { id: 'ca-settings', label: 'Template & Signatories', icon: 'settings', module: 'Certificates', src: '/modules/certificates/?embed=1&page=Settings' },
];

const STUDENT_NAV = [
  { section: 'Student Portal' },
  { id: 'dashboard', label: 'My Dashboard', icon: 'dashboard', module: 'Student Portal' },
  { id: 'st-events', label: 'Browse Events', icon: 'calendar', module: 'Event Manager', src: '/modules/events/events?embed=1' },
  { id: 'st-registrations', label: 'My Registrations', icon: 'clipboard', module: 'Event Manager', src: '/modules/events/my-registrations?embed=1' },
  { id: 'st-certificates', label: 'My Certificates', icon: 'award', module: 'Certificates' },
];

function esc(value) {
  return String(value ?? '').replace(/[&<>"']/g, (ch) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[ch]));
}

function initials(name) {
  const parts = String(name || 'U').trim().split(/\s+/);
  return ((parts[0]?.[0] || '') + (parts[1]?.[0] || parts[0]?.[1] || '')).toUpperCase() || 'U';
}

function roleLabel(role) {
  if (role === 'admin') return 'Administrator';
  if (role === 'coordinator') return 'Event Coordinator';
  return 'Student';
}

function statusBadge(status) {
  const s = String(status || '').toLowerCase();
  if (['approved', 'present', 'sent', 'completed', 'generated', 'eligible'].includes(s)) return 'badge-success';
  if (['pending', 'upcoming', 'ongoing', 'not marked', 'not generated'].includes(s)) return 'badge-warning';
  if (['rejected', 'absent', 'failed', 'cancelled'].includes(s)) return 'badge-danger';
  return 'badge-neutral';
}

async function api(url, options = {}) {
  const resp = await fetch(url, {
    credentials: 'include',
    headers: options.body ? { 'Content-Type': 'application/json', ...(options.headers || {}) } : (options.headers || {}),
    ...options,
    body: options.body && typeof options.body !== 'string' ? JSON.stringify(options.body) : options.body,
  });
  const ct = resp.headers.get('content-type') || '';
  const data = ct.includes('application/json') ? await resp.json() : null;
  if (!resp.ok) {
    const err = new Error(data?.error || `Request failed (${resp.status})`);
    err.status = resp.status;
    throw err;
  }
  return data;
}

function getNavList() {
  if (!state.user) return [];
  return state.user.role === 'student' ? STUDENT_NAV : STAFF_NAV;
}

function navigate(routeId, customSrc = null) {
  state.activeRoute = routeId;
  state.sidebarOpen = false;
  const item = getNavList().find((n) => n.id === routeId);
  state.moduleSrc = customSrc || item?.src || '';
  if (routeId === 'dashboard' || routeId === 'st-certificates') {
    loadDashboardData();
  } else {
    render();
  }
}

async function bootstrap() {
  try {
    const [cfg, setup] = await Promise.all([
      api('/api/settings/public').catch(() => null),
      api('/api/auth/setup-status').catch(() => ({ needs_admin_setup: false })),
    ]);
    if (cfg) {
      state.config = {
        app_name: cfg.app_name || state.config.app_name,
        institution_name: cfg.institution_name || state.config.institution_name,
      };
    }
    state.needsAdminSetup = Boolean(setup?.needs_admin_setup);
    if (state.needsAdminSetup) state.authView = 'setup';
  } catch {
    // keep defaults
  }

  try {
    const me = await api('/api/auth/me');
    state.user = me.user;
    await loadDashboardData();
  } catch {
    state.user = null;
    render();
  }
}

async function loadDashboardData() {
  if (!state.user) return render();
  state.dashError = '';
  try {
    if (state.user.role === 'student') {
      const [regsRes, certsRes] = await Promise.all([
        api('/api/registrations/my').catch(() => ({ registrations: [] })),
        api('/api/ca/my-certificates').catch(() => ({ certificates: [] })),
      ]);
      state.myRegs = regsRes.registrations || [];
      state.myCerts = certsRes.certificates || [];
    } else {
      const [emRes, caRes] = await Promise.allSettled([
        api('/api/dashboard'),
        api('/api/ca/stats'),
      ]);
      state.dashEM = emRes.status === 'fulfilled' ? emRes.value : null;
      state.dashCA = caRes.status === 'fulfilled' ? caRes.value : null;
      if (emRes.status === 'rejected' && caRes.status === 'rejected') {
        state.dashError = 'Could not load dashboard metrics. Verify both backend services are running.';
      }
    }
  } catch (err) {
    state.dashError = err.message;
  }
  render();
}

async function handleLogout() {
  try { await api('/api/auth/logout', { method: 'POST' }); } catch { /* ignore */ }
  state.user = null;
  state.activeRoute = 'dashboard';
  state.moduleSrc = '';
  state.dashEM = null;
  state.dashCA = null;
  state.myRegs = [];
  state.myCerts = [];
  state.authView = 'login';
  state.authError = '';
  render();
}

async function downloadStudentCert(studentId, certId) {
  try {
    const resp = await fetch(`/api/ca/my-certificates/${encodeURIComponent(studentId)}/pdf`, {
      credentials: 'include',
    });
    if (!resp.ok) {
      const ct = resp.headers.get('content-type') || '';
      const err = ct.includes('application/json') ? (await resp.json())?.error : 'Download failed';
      throw new Error(err || 'Download failed');
    }
    const blob = await resp.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${certId || 'certificate'}.pdf`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (err) {
    alert(err.message);
  }
}

window.addEventListener('message', (event) => {
  if (event.origin !== window.location.origin) return;
  if (event.data?.type === 'erp:open-certificates' && event.data?.eventId) {
    const id = encodeURIComponent(String(event.data.eventId));
    navigate('ca-uploads', `/modules/certificates/?embed=1&import_event=${id}`);
  }
});

function renderAuth() {
  const isSetup = state.authView === 'setup';
  const isRegister = state.authView === 'register';
  const title = isSetup ? 'Initial Administrator Setup' : isRegister ? 'Student Registration' : 'Sign in to College Workspace';
  const subtitle = isSetup
    ? 'Create the first administrator account for the unified portal.'
    : isRegister
      ? 'Register once to browse events, track attendance, and access issued certificates.'
      : 'One unified account for Event Manager & Certificate Automation.';

  return `
    <div class="auth-page">
      <section class="auth-hero">
        <div class="brand-row">
          <div class="brand-badge gold">CW</div>
          <div>
            <div style="font-weight:800;font-size:17px;">College Workspace ERP</div>
            <div style="font-size:12px;color:rgba(255,255,255,.7);">${esc(state.config.institution_name)}</div>
          </div>
        </div>
        <div>
          <h1>Centralized Academic Event &amp; Certificate Portal</h1>
          <p>Manage college events, student registrations, attendance verification, certificate generation, and email delivery from one secure role-based workspace.</p>
          <div class="hero-features">
            <div class="hero-feature">
              <div>${ICONS.shield || ICONS.check}</div>
              <div><strong>Single Sign-On &amp; RBAC</strong><span>Unified HttpOnly cookie session across Admin, Coordinator &amp; Student roles.</span></div>
            </div>
            <div class="hero-feature">
              <div>${ICONS.calendar}</div>
              <div><strong>Integrated Event Lifecycle</strong><span>Create events, approve registrations, mark attendance &amp; export reports.</span></div>
            </div>
            <div class="hero-feature">
              <div>${ICONS.award}</div>
              <div><strong>Automated Certificate Delivery</strong><span>Securely sync eligible participants, generate A4 PDFs &amp; email them automatically.</span></div>
            </div>
          </div>
        </div>
        <div style="font-size:12px;color:rgba(255,255,255,.55);">Isolated databases · Server-to-server API security</div>
      </section>

      <section class="auth-panel">
        <div class="auth-card">
          <h2>${title}</h2>
          <p class="subtitle">${subtitle}</p>
          ${state.authError ? `<div class="alert alert-error">${esc(state.authError)}</div>` : ''}

          <form id="auth-form" class="form-grid">
            ${(isSetup || isRegister) ? `
              <div class="field">
                <label>Full Name</label>
                <input name="full_name" required placeholder="Enter full name" />
              </div>
            ` : ''}
            <div class="field">
              <label>College Email</label>
              <input name="email" type="email" required placeholder="name@college.edu" />
            </div>
            ${isRegister ? `
              <div class="form-row-2">
                <div class="field">
                  <label>PRN / Student ID</label>
                  <input name="prn" required placeholder="e.g. PRN2026001" />
                </div>
                <div class="field">
                  <label>Contact Number</label>
                  <input name="contact_number" required placeholder="9876543210" />
                </div>
              </div>
              <div class="form-row-2">
                <div class="field">
                  <label>Department</label>
                  <input name="department" required placeholder="Computer Engineering" />
                </div>
                <div class="field">
                  <label>Academic Year</label>
                  <input name="academic_year" required placeholder="Third Year (TE)" />
                </div>
              </div>
            ` : ''}
            <div class="field">
              <label>Password</label>
              <input name="password" type="password" required minlength="${isSetup ? 8 : 6}" placeholder="${isSetup ? 'Min 8 characters' : 'Enter password'}" />
            </div>
            <button class="btn btn-primary btn-block" type="submit" ${state.authBusy ? 'disabled' : ''}>
              ${state.authBusy ? 'Please wait…' : isSetup ? 'Create Admin Account' : isRegister ? 'Create Student Account' : 'Sign In'}
            </button>
          </form>

          ${!isSetup ? `
            <div class="auth-switch">
              ${isRegister
                ? 'Already have an account? <button class="link-btn" data-auth-switch="login">Sign in</button>'
                : 'New student? <button class="link-btn" data-auth-switch="register">Create a student account</button>'}
            </div>
          ` : ''}
        </div>
      </section>
    </div>
  `;
}

function renderStaffDashboard() {
  const emStats = state.dashEM?.stats || {};
  const caStats = state.dashCA || {};
  const upcoming = state.dashEM?.upcoming_events || [];
  const history = caStats.recent_history || [];

  return `
    <div class="welcome-banner">
      <div>
        <h2>Welcome back, ${esc(state.user.full_name)}</h2>
        <p>${esc(roleLabel(state.user.role))} · ${esc(state.config.institution_name)}</p>
      </div>
      <div class="quick-actions">
        <button class="btn btn-white btn-sm" data-nav="em-events" data-src="/modules/events/admin/events/new?embed=1">+ Create Event</button>
        <button class="btn btn-outline-light btn-sm" data-nav="ca-uploads">Import Eligible to Certificates</button>
        <button class="btn btn-outline-light btn-sm" data-nav="em-attendance">Mark Attendance</button>
      </div>
    </div>

    ${state.dashError ? `<div class="alert alert-error">${esc(state.dashError)}</div>` : ''}

    <div class="section-heading">Event Manager Overview</div>
    <div class="kpi-grid">
      <div class="kpi-card accent-blue"><div class="kpi-label">Total Events</div><div class="kpi-value">${emStats.total_events ?? '—'}</div><div class="kpi-sub">${emStats.open_for_registration ?? 0} open for registration</div></div>
      <div class="kpi-card accent-blue"><div class="kpi-label">Upcoming / Ongoing</div><div class="kpi-value">${(emStats.upcoming_events ?? 0) + (emStats.ongoing_events ?? 0)}</div><div class="kpi-sub">${emStats.completed_events ?? 0} completed</div></div>
      <div class="kpi-card accent-teal"><div class="kpi-label">Active Registrations</div><div class="kpi-value">${emStats.total_registrations ?? '—'}</div><div class="kpi-sub">${emStats.pending_registrations ?? 0} pending approval</div></div>
      <div class="kpi-card accent-gold"><div class="kpi-label">Unique Students</div><div class="kpi-value">${emStats.total_students ?? '—'}</div><div class="kpi-sub">Registered &amp; accounts</div></div>
    </div>

    <div class="section-heading">Certificate Automation Overview</div>
    <div class="kpi-grid">
      <div class="kpi-card accent-gold"><div class="kpi-label">Certificate Batches</div><div class="kpi-value">${caStats.batches ?? '—'}</div><div class="kpi-sub">${caStats.students ?? 0} total roster records</div></div>
      <div class="kpi-card accent-blue"><div class="kpi-label">Certificates Generated</div><div class="kpi-value">${caStats.generated ?? '—'}</div><div class="kpi-sub">A4 Landscape PDFs</div></div>
      <div class="kpi-card accent-teal"><div class="kpi-label">Emails Sent</div><div class="kpi-value">${caStats.sent ?? '—'}</div><div class="kpi-sub">${caStats.pending ?? 0} pending delivery</div></div>
      <div class="kpi-card accent-red"><div class="kpi-label">Failed / Skipped</div><div class="kpi-value">${(caStats.failed ?? 0) + (caStats.skipped ?? 0)}</div><div class="kpi-sub">${caStats.failed ?? 0} failed · ${caStats.skipped ?? 0} skipped</div></div>
    </div>

    <div class="grid-2">
      <div class="card">
        <div class="card-header">
          <h3 class="card-title">Upcoming Events</h3>
          <button class="btn btn-secondary btn-sm" data-nav="em-events">View All</button>
        </div>
        <div class="table-wrap">
          ${upcoming.length === 0 ? '<div class="empty-state">No upcoming events scheduled yet.</div>' : `
            <table class="data-table">
              <thead><tr><th>Event</th><th>Date</th><th>Seats</th><th>Eligible</th></tr></thead>
              <tbody>
                ${upcoming.map((ev) => `
                  <tr>
                    <td><strong>${esc(ev.title)}</strong><div style="font-size:11.5px;color:#64748b">${esc(ev.venue)}</div></td>
                    <td>${esc(ev.event_date)}</td>
                    <td>${ev.registered_count}/${ev.max_capacity}</td>
                    <td><span class="badge badge-info">${ev.eligible_for_certificate_count ?? 0}</span></td>
                  </tr>
                `).join('')}
              </tbody>
            </table>
          `}
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <h3 class="card-title">Recent Certificate Deliveries</h3>
          <button class="btn btn-secondary btn-sm" data-nav="ca-distribution">Open Distribution</button>
        </div>
        <div class="table-wrap">
          ${history.length === 0 ? '<div class="empty-state">No certificate emails dispatched yet.</div>' : `
            <table class="data-table">
              <thead><tr><th>Student</th><th>Cert ID</th><th>Status</th></tr></thead>
              <tbody>
                ${history.map((h) => `
                  <tr>
                    <td><strong>${esc(h.student_name)}</strong><div style="font-size:11.5px;color:#64748b">${esc(h.event_name || h.course_name || h.list_name)}</div></td>
                    <td style="font-family:monospace;font-size:12px">${esc(h.certificate_id)}</td>
                    <td><span class="badge ${statusBadge(h.status)}">${esc(h.status)}</span></td>
                  </tr>
                `).join('')}
              </tbody>
            </table>
          `}
        </div>
      </div>
    </div>

    <div class="health-strip">
      <div class="health-chip"><span class="dot ${state.dashEM ? 'ok' : 'err'}"></span> Event Manager API: ${state.dashEM ? 'Connected' : 'Unavailable'}</div>
      <div class="health-chip"><span class="dot ${state.dashCA ? 'ok' : 'err'}"></span> Certificate Engine: ${state.dashCA ? 'Connected' : 'Unavailable'}</div>
      <div class="health-chip"><span class="dot ${caStats.email_configured ? 'ok' : 'warn'}"></span> SMTP Delivery: ${caStats.email_configured ? 'Configured' : 'Not Configured'}</div>
      <div class="health-chip"><span class="dot ${caStats.event_manager_configured ? 'ok' : 'warn'}"></span> EM → CA Sync Bridge: ${caStats.event_manager_configured ? 'Ready' : 'Not Configured'}</div>
    </div>
  `;
}

function renderCertificatesList(certs) {
  if (certs.length === 0) {
    return '<div class="empty-state">No issued certificates found matching your email address yet. Once you attend an eligible event and certificates are generated, they will appear here.</div>';
  }
  return `
    <div class="table-wrap">
      <table class="data-table">
        <thead><tr><th>Event / Course</th><th>Certificate ID</th><th>Issue Date</th><th>Status</th><th>Action</th></tr></thead>
        <tbody>
          ${certs.map((c) => `
            <tr>
              <td><strong>${esc(c.event_name || c.course)}</strong>${c.organization_name ? `<div style="font-size:11.5px;color:#64748b">${esc(c.organization_name)}</div>` : ''}</td>
              <td style="font-family:monospace;font-size:12px">${esc(c.certificate_id)}</td>
              <td>${esc(c.issue_date || '—')}</td>
              <td><span class="badge ${statusBadge(c.email_status === 'Sent' ? 'Sent' : c.generation_status)}">${esc(c.email_status === 'Sent' ? 'Issued' : c.generation_status)}</span></td>
              <td>
                ${c.has_pdf
                  ? `<button class="btn btn-primary btn-sm" data-download-cert="${esc(c.id)}" data-cert-id="${esc(c.certificate_id)}">${ICONS.download} PDF</button>`
                  : '<span style="font-size:12px;color:#94a3b8">Pending PDF</span>'}
              </td>
            </tr>
          `).join('')}
        </tbody>
      </table>
    </div>
  `;
}

function renderStudentDashboard() {
  const present = state.myRegs.filter((r) => r.attendance_status === 'Present').length;
  const eligible = state.myRegs.filter((r) => r.certificate_eligible).length;

  return `
    <div class="welcome-banner">
      <div>
        <h2>Hello, ${esc(state.user.full_name)}</h2>
        <p>${esc(state.user.prn || 'Student')} · ${esc(state.user.department || 'College Member')} · ${esc(state.user.academic_year || '')}</p>
      </div>
      <div class="quick-actions">
        <button class="btn btn-white btn-sm" data-nav="st-events">Browse Events</button>
        <button class="btn btn-outline-light btn-sm" data-nav="st-certificates">My Certificates</button>
      </div>
    </div>

    <div class="kpi-grid">
      <div class="kpi-card accent-blue"><div class="kpi-label">Registered Events</div><div class="kpi-value">${state.myRegs.length}</div><div class="kpi-sub">All time</div></div>
      <div class="kpi-card accent-teal"><div class="kpi-label">Events Attended</div><div class="kpi-value">${present}</div><div class="kpi-sub">Marked Present</div></div>
      <div class="kpi-card accent-gold"><div class="kpi-label">Certificate Eligible</div><div class="kpi-value">${eligible}</div><div class="kpi-sub">Qualified for issue</div></div>
      <div class="kpi-card accent-teal"><div class="kpi-label">Issued Certificates</div><div class="kpi-value">${state.myCerts.length}</div><div class="kpi-sub">Ready to view/download</div></div>
    </div>

    <div class="grid-2">
      <div class="card">
        <div class="card-header">
          <h3 class="card-title">My Registrations</h3>
          <button class="btn btn-secondary btn-sm" data-nav="st-registrations">Manage</button>
        </div>
        <div class="table-wrap">
          ${state.myRegs.length === 0 ? '<div class="empty-state">You have not registered for any events yet.</div>' : `
            <table class="data-table">
              <thead><tr><th>Event</th><th>Status</th><th>Attendance</th></tr></thead>
              <tbody>
                ${state.myRegs.slice(0, 6).map((r) => `
                  <tr>
                    <td><strong>${esc(r.event?.title)}</strong><div style="font-size:11.5px;color:#64748b">${esc(r.event?.event_date || '')}</div></td>
                    <td><span class="badge ${statusBadge(r.status)}">${esc(r.status)}</span></td>
                    <td><span class="badge ${statusBadge(r.attendance_status)}">${esc(r.attendance_status)}</span></td>
                  </tr>
                `).join('')}
              </tbody>
            </table>
          `}
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <h3 class="card-title">My Issued Certificates</h3>
          <button class="btn btn-secondary btn-sm" data-nav="st-certificates">View All</button>
        </div>
        ${renderCertificatesList(state.myCerts.slice(0, 6))}
      </div>
    </div>
  `;
}

function renderShell() {
  const nav = getNavList();
  const current = nav.find((n) => n.id === state.activeRoute) || nav.find((n) => n.id === 'dashboard');
  const isIframe = Boolean(state.moduleSrc);

  return `
    <div class="erp-shell">
      <div class="backdrop ${state.sidebarOpen ? 'open' : ''}" id="sidebar-backdrop"></div>
      <aside class="erp-sidebar ${state.sidebarOpen ? 'open' : ''}">
        <div class="sidebar-brand">
          <div class="brand-badge gold" style="width:36px;height:36px;font-size:13px">CW</div>
          <div style="min-width:0">
            <div class="sidebar-brand-title">College ERP</div>
            <div class="sidebar-brand-sub">${esc(state.config.institution_name)}</div>
          </div>
        </div>
        <nav class="sidebar-nav">
          ${nav.map((item) => item.section
            ? `<div class="nav-section">${esc(item.section)}</div>`
            : `<button class="nav-item ${state.activeRoute === item.id ? 'active' : ''}" data-nav="${esc(item.id)}">${ICONS[item.icon] || ''}<span>${esc(item.label)}</span></button>`
          ).join('')}
        </nav>
        <div class="sidebar-footer">
          <button class="nav-item" id="logout-btn">${ICONS.logout}<span>Sign Out</span></button>
        </div>
      </aside>

      <div class="erp-main">
        <header class="erp-topbar">
          <div class="topbar-left">
            <button class="menu-toggle" id="menu-btn" aria-label="Open menu">${ICONS.menu}</button>
            <h1 class="topbar-title">${esc(current?.label || 'Dashboard')}</h1>
            <span class="module-pill">${esc(current?.module || 'Portal')}</span>
          </div>
          <div class="user-chip">
            <div class="avatar">${esc(initials(state.user.full_name))}</div>
            <div>
              <div class="user-name">${esc(state.user.full_name)}</div>
              <div class="user-role">${esc(roleLabel(state.user.role))}</div>
            </div>
          </div>
        </header>

        <main class="erp-content ${isIframe ? 'is-iframe' : ''}">
          ${isIframe
            ? `<iframe class="module-frame" src="${esc(state.moduleSrc)}" title="${esc(current?.label || 'Module')}"></iframe>`
            : state.activeRoute === 'st-certificates'
              ? `<div class="card"><div class="card-header"><h3 class="card-title">My Issued Certificates</h3></div>${renderCertificatesList(state.myCerts)}</div>`
              : state.user.role === 'student'
                ? renderStudentDashboard()
                : renderStaffDashboard()}
        </main>
      </div>
    </div>
  `;
}

function render() {
  const root = document.getElementById('app');
  root.innerHTML = state.user ? renderShell() : renderAuth();

  // Bind auth listeners
  const authForm = document.getElementById('auth-form');
  if (authForm) {
    authForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      state.authError = '';
      state.authBusy = true;
      const fd = new FormData(authForm);
      const body = Object.fromEntries(fd.entries());
      const endpoint = state.authView === 'setup'
        ? '/api/auth/setup-admin'
        : state.authView === 'register'
          ? '/api/auth/register'
          : '/api/auth/login';
      try {
        const res = await api(endpoint, { method: 'POST', body });
        state.user = res.user;
        state.needsAdminSetup = false;
        state.activeRoute = 'dashboard';
        state.moduleSrc = '';
        await loadDashboardData();
      } catch (err) {
        state.authError = err.message;
      } finally {
        state.authBusy = false;
        render();
      }
    });
  }

  root.querySelectorAll('[data-auth-switch]').forEach((btn) => {
    btn.addEventListener('click', () => {
      state.authView = btn.getAttribute('data-auth-switch');
      state.authError = '';
      render();
    });
  });

  // Bind shell listeners
  root.querySelectorAll('[data-nav]').forEach((el) => {
    el.addEventListener('click', () => {
      navigate(el.getAttribute('data-nav'), el.getAttribute('data-src') || null);
    });
  });

  root.querySelectorAll('[data-download-cert]').forEach((btn) => {
    btn.addEventListener('click', () => {
      downloadStudentCert(btn.getAttribute('data-download-cert'), btn.getAttribute('data-cert-id'));
    });
  });

  const logoutBtn = document.getElementById('logout-btn');
  if (logoutBtn) logoutBtn.addEventListener('click', handleLogout);

  const menuBtn = document.getElementById('menu-btn');
  if (menuBtn) {
    menuBtn.addEventListener('click', () => {
      state.sidebarOpen = !state.sidebarOpen;
      render();
    });
  }
  const backdrop = document.getElementById('sidebar-backdrop');
  if (backdrop) {
    backdrop.addEventListener('click', () => {
      state.sidebarOpen = false;
      render();
    });
  }
}

bootstrap();
