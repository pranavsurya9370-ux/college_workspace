import { apiUrl } from "./api.js";

export const EMPTY_CERTIFICATE_FIELDS = {
  course: "",
  event_name: "",
  certificate_heading: "",
  certificate_subheading: "",
  certificate_description: "",
  organization_name: "",
  college_name: "",
  issue_date: "",
};

export function escapeHTML(value) {
  return String(value ?? "").replace(/[&<>"']/g, (character) => {
    const entities = {
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#39;",
    };
    return entities[character];
  });
}

export function formatCertificateDate(value) {
  if (!value) return "";
  const parsed = new Date(`${value}T00:00:00`);
  if (Number.isNaN(parsed.getTime())) return value;
  return parsed.toLocaleDateString("en-IN", {
    day: "2-digit",
    month: "long",
    year: "numeric",
  });
}

export function buildCourseDisplay(student, defaultCourse = "") {
  const eventName = student?.certificate_details?.event_name || "";
  const courseName =
    student?.course || (eventName ? "" : defaultCourse || "");
  if (
    eventName &&
    eventName.toLocaleLowerCase() !== courseName.toLocaleLowerCase()
  ) {
    return courseName ? `${courseName} — ${eventName}` : eventName;
  }
  return courseName || eventName;
}

export function renderCertificatePreviewHTML({
  template,
  student,
  templateSettings,
  signatories,
}) {
  if (!template) return "";

  const details = student?.certificate_details || {};
  const merged = {
    ...templateSettings,
    foundation_name:
      details.foundation_name || templateSettings?.foundation_name || "",
    established_year:
      details.established_year || templateSettings?.established_year || "",
    college_name: details.college_name || templateSettings?.college_name || "",
    certificate_heading:
      details.certificate_heading ||
      templateSettings?.certificate_heading ||
      "CERTIFICATE OF COMPLETION",
    certificate_subheading:
      details.certificate_subheading ||
      templateSettings?.certificate_subheading ||
      "PROUDLY PRESENTED TO",
    certificate_description:
      details.certificate_description ||
      templateSettings?.certificate_description ||
      "",
    organization_name:
      details.organization_name || templateSettings?.organization_name || "",
    certificate_date:
      details.issue_date || templateSettings?.certificate_date || "",
  };

  const displayedCourse = buildCourseDisplay(
    student,
    templateSettings?.default_course
  );

  const values = {
    "{{CERTIFICATE_HEADING}}": merged.certificate_heading,
    "{{FOUNDATION_NAME}}": merged.foundation_name,
    "{{COLLEGE_NAME}}": merged.college_name,
    "{{ESTABLISHED_YEAR}}": merged.established_year,
    "{{CERTIFICATE_SUBHEADING}}": merged.certificate_subheading,
    "{{CERTIFICATE_DESCRIPTION}}": merged.certificate_description,
    "{{STUDENT_NAME}}": student?.name || "Student Name",
    "{{FROM_ORGANIZATION}}": merged.organization_name,
    "{{COURSE_NAME}}": displayedCourse,
    "{{DETAILS_PREFIX}}":
      "This certificate is awarded in recognition of successful completion of",
    "{{DETAILS_DATE_PREFIX}}": "on",
    "{{DATE}}": formatCertificateDate(merged.certificate_date),
    "{{CERTIFICATE_ID}}": student?.certificate_id || "CERT-PREVIEW",
    "{{SIGNATORY_1_NAME}}": signatories?.[0]?.name || "Signatory 1",
    "{{SIGNATORY_1_ROLE}}": signatories?.[0]?.role || "Designation",
    "{{SIGNATORY_2_NAME}}": signatories?.[1]?.name || "Signatory 2",
    "{{SIGNATORY_2_ROLE}}": signatories?.[1]?.role || "Designation",
    "{{SIGNATORY_3_NAME}}": signatories?.[2]?.name || "Signatory 3",
    "{{SIGNATORY_3_ROLE}}": signatories?.[2]?.role || "Designation",
  };

  let html = template;
  Object.entries(values).forEach(([placeholder, value]) => {
    html = html.split(placeholder).join(escapeHTML(value));
  });

  // Render optional signature images dynamically without double-escaping the img tag.
  for (let index = 0; index < 3; index += 1) {
    const person = signatories?.[index];
    const sigPath =
      typeof person?.signature === "string" ? person.signature.trim() : "";
    const sigMarkup = sigPath
      ? `<img class="signature-image" src="${escapeHTML(
          /^https?:|^data:/i.test(sigPath) ? sigPath : apiUrl(sigPath)
        )}" alt="${escapeHTML(person?.name || `Signatory ${index + 1}`)} signature" />`
      : "";
    html = html.split(`{{SIGNATORY_${index + 1}_SIGNATURE}}`).join(sigMarkup);
  }

  const logoSrc = apiUrl("/api/certificate-assets/college_logo.jpg");
  html = html.replace(
    /src=(["'])(?:\/api\/certificate-assets\/)?(?:assets\/)?college_logo\.jpg\1/gi,
    `src="${logoSrc}"`
  );

  return html;
}
