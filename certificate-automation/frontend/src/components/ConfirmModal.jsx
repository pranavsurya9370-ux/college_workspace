import { Icon } from "./Icon.jsx";

export function ConfirmModal({
  title,
  description,
  confirmLabel = "Confirm",
  danger = false,
  disabled = false,
  recipients = null,
  checkbox = null,
  onCancel,
  onConfirm,
}) {
  return (
    <div className="modal-backdrop" role="presentation">
      <div
        className="modal-card modal-confirm"
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="confirm-modal-title"
      >
        <div className="modal-header">
          <h3 id="confirm-modal-title">{title}</h3>
          <button
            type="button"
            className="icon-button"
            aria-label="Close dialog"
            onClick={onCancel}
            disabled={disabled}
          >
            <Icon name="close" size={18} />
          </button>
        </div>
        <div className="modal-body">
          <p className="modal-description">{description}</p>
          {Array.isArray(recipients) && recipients.length > 0 && (
            <div className="recipient-review-box">
              <div className="recipient-review-title">
                Recipient review ({recipients.length})
              </div>
              <ul className="recipient-review-list">
                {recipients.slice(0, 50).map((student) => (
                  <li key={student.id}>
                    <strong>{student.name || "Unnamed student"}</strong>
                    <span>{student.email || "No email"}</span>
                  </li>
                ))}
              </ul>
              {recipients.length > 50 && (
                <p className="muted-text">
                  And {recipients.length - 50} more recipient(s).
                </p>
              )}
            </div>
          )}
          {checkbox && (
            <label className="checkbox-row">
              <input
                type="checkbox"
                checked={checkbox.checked}
                onChange={(event) => checkbox.onChange(event.target.checked)}
              />
              <span>{checkbox.label}</span>
            </label>
          )}
        </div>
        <div className="modal-footer">
          <button
            type="button"
            className="btn btn-secondary"
            onClick={onCancel}
            disabled={disabled}
          >
            Cancel
          </button>
          <button
            type="button"
            className={`btn ${danger ? "btn-danger" : "btn-primary"}`}
            onClick={onConfirm}
            disabled={disabled}
          >
            {confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}
