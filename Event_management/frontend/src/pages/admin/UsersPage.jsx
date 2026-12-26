import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Plus, Search, UserCheck } from 'lucide-react'
import AdminLayout from '../../layouts/AdminLayout'
import StatusBadge from '../../components/StatusBadge'
import { EmptyState, ErrorAlert, LoadingState } from '../../components/States'
import { useAuth } from '../../context/AuthContext'
import { useToast } from '../../context/ToastContext'
import { apiRequest } from '../../services/api'
import { formatDate } from '../../utils/formatters'

export default function UsersPage() {
  const { user: currentUser, isAdmin } = useAuth()
  const { showToast } = useToast()

  const [users, setUsers] = useState([])
  const [counts, setCounts] = useState({})
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [roleFilter, setRoleFilter] = useState('')
  const [search, setSearch] = useState('')
  const [busyId, setBusyId] = useState(null)

  const [showCreate, setShowCreate] = useState(false)
  const [form, setForm] = useState({
    full_name: '',
    email: '',
    password: '',
    role: 'coordinator',
    department: '',
    prn: '',
    contact_number: '',
  })
  const [creating, setCreating] = useState(false)

  const loadUsers = useCallback(async () => {
    if (!isAdmin) {
      setLoading(false)
      return
    }
    setLoading(true)
    setError('')
    try {
      const params = new URLSearchParams()
      if (roleFilter) params.set('role', roleFilter)
      if (search.trim()) params.set('search', search.trim())
      const res = await apiRequest(`/users?${params.toString()}`)
      setUsers(res.users || [])
      setCounts(res.counts || {})
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }, [isAdmin, roleFilter, search])

  useEffect(() => {
    const t = setTimeout(loadUsers, 150)
    return () => clearTimeout(t)
  }, [loadUsers])

  const changeRole = async (userId, role) => {
    setBusyId(userId)
    try {
      const res = await apiRequest(`/users/${userId}/role`, { method: 'PATCH', body: { role } })
      showToast(res.message, 'success')
      loadUsers()
    } catch (err) {
      showToast(err.message, 'error')
    } finally {
      setBusyId(null)
    }
  }

  const toggleActive = async (targetUser) => {
    setBusyId(targetUser.id)
    try {
      const res = await apiRequest(`/users/${targetUser.id}/status`, {
        method: 'PATCH',
        body: { is_active: !targetUser.is_active },
      })
      showToast(res.message, 'success')
      loadUsers()
    } catch (err) {
      showToast(err.message, 'error')
    } finally {
      setBusyId(null)
    }
  }

  const handleCreate = async (e) => {
    e.preventDefault()
    setCreating(true)
    try {
      const res = await apiRequest('/users', { method: 'POST', body: form })
      showToast(res.message || 'User created.', 'success')
      setShowCreate(false)
      setForm({ full_name: '', email: '', password: '', role: 'coordinator', department: '', prn: '', contact_number: '' })
      loadUsers()
    } catch (err) {
      showToast(err.message, 'error')
    } finally {
      setCreating(false)
    }
  }

  return (
    <AdminLayout titleOverride="User Management">
      <div className="page-header">
        <div>
          <h2>User Management</h2>
          <p className="page-subtitle">Manage system accounts, role-based access permissions, and event coordinators.</p>
        </div>
        <div className="header-actions">
          <Link to="/admin/coordinators" className="btn btn-secondary btn-sm">
            <UserCheck size={14} /> Coordinator Directory
          </Link>
          {isAdmin && (
            <button type="button" className="btn btn-primary btn-sm" onClick={() => setShowCreate(true)}>
              <Plus size={14} /> Add User
            </button>
          )}
        </div>
      </div>

      {!isAdmin ? (
        <div className="card">
          <EmptyState
            title="Administrator access required"
            description="Only Administrators can manage system user accounts and roles. Use Coordinator Directory to view or assign event coordinators."
            action={<Link to="/admin/coordinators" className="btn btn-primary btn-sm">Open Coordinator Directory</Link>}
          />
        </div>
      ) : (
        <div className="stack-20">
          <div className="stats-grid">
            <div className="stat-card"><div className="stat-label">Administrators</div><div className="stat-value">{counts.admin ?? 0}</div></div>
            <div className="stat-card stat-info"><div className="stat-label">Coordinators</div><div className="stat-value">{counts.coordinator ?? 0}</div></div>
            <div className="stat-card"><div className="stat-label">Students</div><div className="stat-value">{counts.student ?? 0}</div></div>
            <div className="stat-card stat-success"><div className="stat-label">Active Accounts</div><div className="stat-value">{counts.active ?? 0}</div></div>
          </div>

          {error && <ErrorAlert message={error} onRetry={loadUsers} />}

          <div className="card">
            <div className="toolbar" style={{ flexWrap: 'wrap', gap: 10 }}>
              <div className="toolbar-search">
                <Search size={15} />
                <input className="form-input" placeholder="Search name, email, PRN, department..." value={search} onChange={(e) => setSearch(e.target.value)} />
              </div>
              <select className="form-select" value={roleFilter} onChange={(e) => setRoleFilter(e.target.value)}>
                <option value="">All Roles</option>
                <option value="admin">Admin</option>
                <option value="coordinator">Coordinator</option>
                <option value="student">Student</option>
              </select>
            </div>

            {loading ? (
              <LoadingState message="Loading users..." />
            ) : users.length === 0 ? (
              <EmptyState title="No users found" description="No accounts match your filter." />
            ) : (
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>User</th>
                      <th>PRN</th>
                      <th>Department</th>
                      <th>Role</th>
                      <th>Status</th>
                      <th>Created</th>
                      <th>Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {users.map((u) => (
                      <tr key={u.id}>
                        <td>
                          <div className="cell-primary">{u.full_name}</div>
                          <div className="cell-sub">{u.email}</div>
                        </td>
                        <td>{u.prn || '—'}</td>
                        <td>{u.department || '—'}</td>
                        <td>
                          <select
                            className="form-select"
                            style={{ padding: '4px 6px', fontSize: 12, width: 125 }}
                            value={u.role}
                            disabled={busyId === u.id || u.id === currentUser?.id}
                            onChange={(e) => changeRole(u.id, e.target.value)}
                          >
                            <option value="admin">Admin</option>
                            <option value="coordinator">Coordinator</option>
                            <option value="student">Student</option>
                          </select>
                        </td>
                        <td><StatusBadge status={u.is_active ? 'Approved' : 'Cancelled'} label={u.is_active ? 'Active' : 'Inactive'} /></td>
                        <td style={{ whiteSpace: 'nowrap' }}>{formatDate(u.created_at)}</td>
                        <td>
                          <button
                            type="button"
                            className={`btn btn-sm ${u.is_active ? 'btn-danger-outline' : 'btn-success'}`}
                            disabled={busyId === u.id || u.id === currentUser?.id}
                            onClick={() => toggleActive(u)}
                          >
                            {u.is_active ? 'Deactivate' : 'Activate'}
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}

      {showCreate && (
        <div className="modal-backdrop" role="dialog" aria-modal="true">
          <div className="modal" style={{ maxWidth: 500 }}>
            <div className="modal-header"><h3 className="modal-title">Create User Account</h3></div>
            <form onSubmit={handleCreate}>
              <div className="modal-body stack-16">
                <div className="form-group">
                  <label className="form-label">Full Name</label>
                  <input className="form-input" required value={form.full_name} onChange={(e) => setForm((p) => ({ ...p, full_name: e.target.value }))} />
                </div>
                <div className="form-group">
                  <label className="form-label">Email</label>
                  <input type="email" className="form-input" required value={form.email} onChange={(e) => setForm((p) => ({ ...p, email: e.target.value }))} />
                </div>
                <div className="form-grid">
                  <div className="form-group">
                    <label className="form-label">Role</label>
                    <select className="form-select" value={form.role} onChange={(e) => setForm((p) => ({ ...p, role: e.target.value }))}>
                      <option value="coordinator">Coordinator</option>
                      <option value="student">Student</option>
                      <option value="admin">Admin</option>
                    </select>
                  </div>
                  <div className="form-group">
                    <label className="form-label">Password</label>
                    <input type="password" className="form-input" required minLength={form.role === 'admin' ? 8 : 6} value={form.password} onChange={(e) => setForm((p) => ({ ...p, password: e.target.value }))} />
                  </div>
                </div>
                <div className="form-grid">
                  <div className="form-group">
                    <label className="form-label">Department</label>
                    <input className="form-input" value={form.department} onChange={(e) => setForm((p) => ({ ...p, department: e.target.value }))} />
                  </div>
                  <div className="form-group">
                    <label className="form-label">PRN / ID (optional)</label>
                    <input className="form-input" value={form.prn} onChange={(e) => setForm((p) => ({ ...p, prn: e.target.value }))} />
                  </div>
                </div>
              </div>
              <div className="modal-footer">
                <button type="button" className="btn btn-secondary" onClick={() => setShowCreate(false)}>Cancel</button>
                <button type="submit" className="btn btn-primary" disabled={creating}>{creating ? 'Creating...' : 'Create User'}</button>
              </div>
            </form>
          </div>
        </div>
      )}
    </AdminLayout>
  )
}
