export function CertificateFields({ values, onChange, idPrefix }) {
  const fields = [
    ["course", "Course Name", "text"],
    ["event_name", "Event Name", "text"],
    ["certificate_heading", "Certificate Heading", "text"],
    ["certificate_subheading", "Certificate Subheading", "text"],
    ["organization_name", "Organization Name", "text"],
    ["college_name", "College Name", "text"],
    ["issue_date", "Issue Date", "date"],
  ];

  return (
    <div className="form-grid">
      {fields.map(([field, label, type]) => (
        <label className="form-field" htmlFor={`${idPrefix}-${field}`} key={field}>
          <span>{label}</span>
          <input
            id={`${idPrefix}-${field}`}
            type={type}
            value={values[field] || ""}
            maxLength={500}
            onChange={(event) => onChange(field, event.target.value)}
          />
        </label>
      ))}
      <label
        className="form-field form-field-full"
        htmlFor={`${idPrefix}-certificate_description`}
      >
        <span>Certificate Description</span>
        <textarea
          id={`${idPrefix}-certificate_description`}
          rows={3}
          maxLength={500}
          value={values.certificate_description || ""}
          onChange={(event) =>
            onChange("certificate_description", event.target.value)
          }
        />
      </label>
    </div>
  );
}
