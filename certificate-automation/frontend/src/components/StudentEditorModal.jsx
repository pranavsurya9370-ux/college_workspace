import { CertificateFields } from "./CertificateFields.jsx";
import { Icon } from "./Icon.jsx";

export function StudentEditorModal({
  student,
  draft,
  saving,
  onChange,
  onClose,
  onPreview,
  onSave,
}) {
  return (
    <div className="modal-backdrop" role="presentation">
      <div
        className="modal-card modal-wide"
        role="dialog"
        aria-modal="true"
        aria-labelledby="student-editor-title"
      >
        <div className="modal-header">
          <div>
            <h3 id="student-editor-title">Edit Student &amp; Certificate</h3>
            <p className="muted-text">
              Batch: {student.list_filename || student.list_id} · ID: <code>{student.certificate_id}</code>
            </p>
          </div>
          <button
            type="button"
            className="icon-button"
            aria-label="Close editor"
            onClick={onClose}
            disabled={saving}
          >
            <Icon name="close" size={18} />
          </button>
        </div>

        <form onSubmit={onSave}>
          <div className="modal-body">
            <div className="info-strip">
              <span>Original Excel Name (preserved):</span>
              <strong>{student.original_name || "Not provided"}</strong>
            </div>

            <div className="form-grid" style={{ marginBottom: 16 }}>
              <label className="form-field">
                <span>Student Name (printed on certificate)</span>
                <input
                  value={draft.name}
                  onChange={(event) => onChange("name", event.target.value)}
                  maxLength={500}
                  required
                />
              </label>
              <label className="form-field">
                <span>Student Email</span>
                <input
                  type="email"
                  value={draft.email}
                  onChange={(event) => onChange("email", event.target.value)}
                  maxLength={500}
                  required
                />
              </label>
            </div>

            <h4 className="subheading">Certificate Overrides (optional)</h4>
            <p className="muted-text" style={{ marginBottom: 12 }}>
              Leave blank to inherit the default template settings. Editing does not delete the student record.
            </p>
            <CertificateFields
              values={draft}
              idPrefix="student-edit"
              onChange={onChange}
            />
          </div>

          <div className="modal-footer">
            <button
              type="button"
              className="btn btn-secondary"
              onClick={onPreview}
              disabled={saving}
            >
              <Icon name="eye" size={15} /> Preview Certificate
            </button>
            <div className="modal-footer-right">
              <button
                type="button"
                className="btn btn-secondary"
                onClick={onClose}
                disabled={saving}
              >
                Cancel
              </button>
              <button
                type="submit"
                className="btn btn-primary"
                disabled={saving}
              >
                <Icon name="save" size={15} />
                {saving ? "Saving..." : "Save Changes"}
              </button>
            </div>
          </div>
        </form>
      </div>
    </div>
  );
}
