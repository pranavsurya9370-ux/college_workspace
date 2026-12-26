import { useEffect, useState } from "react";
import { apiFetch } from "../api.js";
import { Icon } from "./Icon.jsx";

export function EventManagerImportModal({ initialEventId = "", onClose, onImported }) {
  const [events, setEvents] = useState([]);
  const [selectedEventId, setSelectedEventId] = useState(initialEventId ? String(initialEventId) : "");
  const [loading, setLoading] = useState(true);
  const [importing, setImporting] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError("");
    apiFetch("/api/integrations/event-manager/events")
      .then((data) => {
        if (!active) return;
        const list = data?.events || [];
        setEvents(list);
        if (!initialEventId && list.length > 0) {
          setSelectedEventId(String(list[0].event_id));
        }
      })
      .catch((err) => {
        if (active) setError(err.message || "Could not load events from Event Manager.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [initialEventId]);

  const selectedEvent = events.find((ev) => String(ev.event_id) === String(selectedEventId));

  const handleImport = async () => {
    if (!selectedEventId) return;
    setImporting(true);
    setError("");
    try {
      const result = await apiFetch("/api/integrations/event-manager/import", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ event_id: Number(selectedEventId) }),
      });
      onImported(result);
    } catch (err) {
      setError(err.message || "Failed to import eligible participants.");
    } finally {
      setImporting(false);
    }
  };

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Import from Event Manager">
      <div className="modal-card" style={{ maxWidth: 560, width: "92%" }}>
        <div className="modal-header">
          <div>
            <h3>Import Eligible Participants from Event Manager</h3>
            <p className="muted-text" style={{ marginTop: 4 }}>
              Pulls approved (and present, if required) participants securely via server-to-server API. Re-importing updates the same batch without duplicating already-sent certificates.
            </p>
          </div>
          <button type="button" className="icon-button" onClick={onClose} aria-label="Close" disabled={importing}>
            <Icon name="close" size={18} />
          </button>
        </div>

        <div className="modal-body" style={{ display: "grid", gap: 14 }}>
          {error && (
            <div className="alert alert-error" role="alert" style={{ marginBottom: 0 }}>
              <span>{error}</span>
            </div>
          )}

          {loading ? (
            <p className="muted-text">Loading events from Event Manager...</p>
          ) : events.length === 0 ? (
            <p className="muted-text">No events were returned from Event Manager.</p>
          ) : (
            <>
              <label className="form-field">
                <span>Select Event</span>
                <select
                  value={selectedEventId}
                  onChange={(e) => setSelectedEventId(e.target.value)}
                  disabled={importing}
                >
                  {events.map((ev) => (
                    <option key={ev.event_id} value={ev.event_id}>
                      {ev.event_name} ({ev.eligible_participants_count} eligible · {ev.event_date || "No date"})
                    </option>
                  ))}
                </select>
              </label>

              {selectedEvent && (
                <div
                  style={{
                    background: "#f8fafc",
                    border: "1px solid #e2e8f0",
                    borderRadius: 10,
                    padding: "12px 14px",
                    fontSize: 13,
                    display: "grid",
                    gap: 6,
                  }}
                >
                  <div><strong>Organizer:</strong> {selectedEvent.organizer || "—"}</div>
                  <div><strong>Venue:</strong> {selectedEvent.venue || "—"}</div>
                  <div><strong>Status:</strong> {selectedEvent.event_status}</div>
                  <div>
                    <strong>Eligibility Rule:</strong>{" "}
                    {selectedEvent.certificate_requires_attendance
                      ? "Approved registration AND Present attendance"
                      : "Approved registration only"}
                  </div>
                  <div>
                    <strong>Eligible Participants:</strong> {selectedEvent.eligible_participants_count}
                  </div>
                </div>
              )}
            </>
          )}
        </div>

        <div className="modal-footer">
          <button type="button" className="btn btn-secondary" onClick={onClose} disabled={importing}>
            Cancel
          </button>
          <button
            type="button"
            className="btn btn-primary"
            onClick={handleImport}
            disabled={importing || loading || !selectedEventId || (selectedEvent?.eligible_participants_count === 0)}
          >
            {importing ? "Syncing..." : "Import / Sync Eligible Students"}
          </button>
        </div>
      </div>
    </div>
  );
}
