import { Icon } from "./Icon.jsx";

export function FormatPreviewModal({ preview, onClose, onDownload }) {
  const { list, total_rows: totalRows, validation, rows } = preview;

  return (
    <div className="modal-backdrop" role="presentation">
      <div
        className="modal-card modal-wide"
        role="dialog"
        aria-modal="true"
        aria-labelledby="format-preview-title"
      >
        <div className="modal-header">
          <div>
            <h3 id="format-preview-title">Workbook Validation Preview</h3>
            <p className="muted-text">
              {list.filename} · {totalRows} non-empty row(s)
            </p>
          </div>
          <button
            type="button"
            className="icon-button"
            aria-label="Close preview"
            onClick={onClose}
          >
            <Icon name="close" size={18} />
          </button>
        </div>

        <div className="modal-body">
          <div className="summary-pills">
            <span><strong>{validation.empty_rows}</strong> empty rows removed</span>
            <span><strong>{validation.duplicate_emails}</strong> duplicate emails</span>
            <span><strong>{validation.invalid_emails}</strong> invalid emails</span>
            <span><strong>{validation.missing_names}</strong> missing names</span>
            <span><strong>{validation.missing_emails}</strong> missing emails</span>
          </div>

          <div className="table-wrap modal-table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Row</th>
                  <th>Student Name</th>
                  <th>Student Email</th>
                  <th>Validation</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={row.row}>
                    <td>{row.row}</td>
                    <td>{row.name || "—"}</td>
                    <td>{row.email || "—"}</td>
                    <td>
                      {row.issues.length ? (
                        <span className="text-danger">{row.issues.join(" ")}</span>
                      ) : (
                        <span className="text-success">Ready</span>
                      )}
                    </td>
                  </tr>
                ))}
                {!rows.length && (
                  <tr>
                    <td colSpan={4} className="table-empty">
                      No student rows found in this workbook.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>

        <div className="modal-footer">
          <span className="muted-text">
            Original uploaded file is never modified.
          </span>
          <div className="modal-footer-right">
            <button type="button" className="btn btn-secondary" onClick={onClose}>
              Close
            </button>
            <button type="button" className="btn btn-primary" onClick={onDownload}>
              <Icon name="download" size={15} /> Download Formatted Copy
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
