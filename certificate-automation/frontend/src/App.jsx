import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import "./App.css";
import { apiFetch, apiUrl, downloadBlob } from "./api.js";
import {
  buildCourseDisplay,
  EMPTY_CERTIFICATE_FIELDS,
  renderCertificatePreviewHTML,
} from "./certificateHtml.js";
import { CertificateFields } from "./components/CertificateFields.jsx";
import { CertificatePreviewFrame } from "./components/CertificatePreviewFrame.jsx";
import { ConfirmModal } from "./components/ConfirmModal.jsx";
import { EventManagerImportModal } from "./components/EventManagerImportModal.jsx";
import { FormatPreviewModal } from "./components/FormatPreviewModal.jsx";
import { Icon } from "./components/Icon.jsx";
import { StatusBadge } from "./components/StatusBadge.jsx";
import { StudentEditorModal } from "./components/StudentEditorModal.jsx";

const NAV_ITEMS = [
  { id: "Dashboard", label: "Dashboard", icon: "dashboard" },
  { id: "Uploads", label: "Upload & Batches", icon: "upload" },
  { id: "Students", label: "Students", icon: "users" },
  { id: "Certificates", label: "Certificates", icon: "certificate" },
  { id: "Distribution", label: "Email Distribution", icon: "mail" },
  { id: "Settings", label: "Settings", icon: "settings" },
];

const EMPTY_TEMPLATE_SETTINGS = {
  foundation_name: "",
  college_name: "",
  established_year: "",
  certificate_heading: "",
  certificate_subheading: "",
  certificate_description: "",
  organization_name: "",
  default_course: "",
  certificate_date: "",
};

const EMPTY_TOTALS = {
  batches: 0,
  students: 0,
  remaining: 0,
  sent: 0,
  pending: 0,
  failed: 0,
  skipped: 0,
  generated: 0,
};

const TERMINAL_JOB_STATUSES = ["completed", "completed_with_errors", "failed"];

function formatDateTime(value) {
  if (!value) return "—";
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? value : parsed.toLocaleString();
}

function getEmailErrorFallback() {
  return "Configure EMAIL_ADDRESS and EMAIL_APP_PASSWORD in the project-root .env file, then restart the backend.";
}

function App() {
  const initialParams = typeof window !== "undefined" ? new URLSearchParams(window.location.search) : null;
  const initialPageParam = initialParams?.get("page") || "";
  const validInitialPage = NAV_ITEMS.some((item) => item.id === initialPageParam) ? initialPageParam : "Dashboard";
  const initialImportEventId = initialParams?.get("import_event") || "";
  const isEmbedded = typeof window !== "undefined" && (
    window.self !== window.top || initialParams?.get("embed") === "1"
  );

  const [page, setPage] = useState(initialImportEventId ? "Uploads" : validInitialPage);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [emImportModalOpen, setEmImportModalOpen] = useState(Boolean(initialImportEventId));
  const [emImportEventId, setEmImportEventId] = useState(initialImportEventId);

  // Core data state
  const [studentLists, setStudentLists] = useState([]);
  const [totals, setTotals] = useState(EMPTY_TOTALS);
  const [batchFilter, setBatchFilter] = useState("all");
  const [students, setStudents] = useState([]);
  const [selectedIds, setSelectedIds] = useState([]);
  const [activeStudentId, setActiveStudentId] = useState("");

  // Filters & search
  const [searchTerm, setSearchTerm] = useState("");
  const [statusFilter, setStatusFilter] = useState("All");
  const [previewZoom, setPreviewZoom] = useState("fit");

  // Settings & template
  const [templateHtml, setTemplateHtml] = useState("");
  const [templateSettings, setTemplateSettings] = useState(EMPTY_TEMPLATE_SETTINGS);
  const [signatories, setSignatories] = useState([]);
  const [settingsTab, setSettingsTab] = useState("template");
  const [savingSettings, setSavingSettings] = useState(false);
  const [uploadingSignatureFor, setUploadingSignatureFor] = useState(null);
  const [brokenSignatures, setBrokenSignatures] = useState({});

  // Upload state
  const [uploadingExcel, setUploadingExcel] = useState(false);
  const [isDragOverUpload, setIsDragOverUpload] = useState(false);
  const [lastUploadReport, setLastUploadReport] = useState(null);
  const fileInputRef = useRef(null);

  // Modals & editors
  const [editingStudent, setEditingStudent] = useState(null);
  const [studentEditDraft, setStudentEditDraft] = useState({
    name: "",
    email: "",
    ...EMPTY_CERTIFICATE_FIELDS,
  });
  const [savingStudentEdit, setSavingStudentEdit] = useState(false);
  const [groupFieldsOpen, setGroupFieldsOpen] = useState(false);
  const [groupFieldsDraft, setGroupFieldsDraft] = useState(EMPTY_CERTIFICATE_FIELDS);
  const [savingGroupFields, setSavingGroupFields] = useState(false);
  const [formatPreview, setFormatPreview] = useState(null);
  const [formatPreviewLoading, setFormatPreviewLoading] = useState(false);
  const [confirmAction, setConfirmAction] = useState(null);

  // Certificate generation state
  const [generatingPdf, setGeneratingPdf] = useState(false);

  // Email distribution state
  const [emailConfigured, setEmailConfigured] = useState(false);
  const [emailConfigMessage, setEmailConfigMessage] = useState("");
  const [emailTemplate, setEmailTemplate] = useState({ subject: "", body: "" });
  const [savingEmailTemplate, setSavingEmailTemplate] = useState(false);
  const [emailHistory, setEmailHistory] = useState([]);
  const [historyFilterBatch, setHistoryFilterBatch] = useState("all");
  const [historyFilterStatus, setHistoryFilterStatus] = useState("All");
  const [historySearch, setHistorySearch] = useState("");
  const [emailJob, setEmailJob] = useState(null);
  const completedJobRef = useRef("");

  // Notifications
  const [notice, setNotice] = useState(null);
  const notify = useCallback((text, type = "success") => {
    setNotice({ text, type });
  }, []);

  const loadStudents = useCallback(
    async (targetBatch = batchFilter) => {
      const listParam = targetBatch || "all";
      const data = await apiFetch(
        `/api/students?list_id=${encodeURIComponent(listParam)}`
      );
      const roster = data.students || [];
      setStudents(roster);
      setActiveStudentId((current) =>
        roster.some((item) => item.id === current) ? current : roster[0]?.id || ""
      );
      setSelectedIds((current) =>
        current.filter((id) => roster.some((item) => item.id === id))
      );
      return roster;
    },
    [batchFilter]
  );

  const loadStudentLists = useCallback(async () => {
    const data = await apiFetch("/api/student-lists");
    const lists = data.lists || [];
    setStudentLists(lists);
    setTotals(data.totals || EMPTY_TOTALS);
    return lists;
  }, []);

  const refreshWorkspace = useCallback(
    async (targetBatch = batchFilter) => {
      try {
        const lists = await loadStudentLists();
        const resolvedBatch =
          targetBatch !== "all" && !lists.some((item) => item.id === targetBatch)
            ? "all"
            : targetBatch;
        if (resolvedBatch !== batchFilter) {
          setBatchFilter(resolvedBatch);
        }
        await loadStudents(resolvedBatch);
      } catch (error) {
        notify(error.message, "error");
      }
    },
    [batchFilter, loadStudentLists, loadStudents, notify]
  );

  const loadEmailTemplate = useCallback(async () => {
    try {
      const data = await apiFetch("/api/email/template");
      setEmailTemplate(data.template || { subject: "", body: "" });
      const configured = Boolean(data.email_configured);
      setEmailConfigured(configured);
      setEmailConfigMessage(configured ? "" : getEmailErrorFallback());
    } catch (error) {
      notify(error.message, "error");
    }
  }, [notify]);

  const loadEmailHistory = useCallback(
    async (targetBatch = historyFilterBatch) => {
      try {
        const params = new URLSearchParams({ limit: "500" });
        if (targetBatch && targetBatch !== "all") {
          params.set("list_id", targetBatch);
        }
        const data = await apiFetch(`/api/email/history?${params.toString()}`);
        setEmailHistory(data.history || []);
      } catch (error) {
        notify(error.message, "error");
      }
    },
    [historyFilterBatch, notify]
  );

  const loadSettingsData = useCallback(async () => {
    try {
      const [tplSettings, sigData, rawTemplate] = await Promise.all([
        apiFetch("/api/settings/template"),
        apiFetch("/api/settings/signatories"),
        fetch(apiUrl("/api/certificate-template"), { credentials: "include" }).then((res) => {
          if (!res.ok) throw new Error("Certificate HTML template not found.");
          return res.text();
        }),
      ]);
      if (tplSettings.settings) {
        setTemplateSettings((current) => ({
          ...current,
          ...tplSettings.settings,
        }));
      }
      if (Array.isArray(sigData.signatories)) {
        setSignatories(sigData.signatories);
      }
      setTemplateHtml(rawTemplate);
    } catch (error) {
      notify(error.message, "error");
    }
  }, [notify]);

  useEffect(() => {
    refreshWorkspace("all");
    loadSettingsData();
    loadEmailTemplate();
  }, []);

  useEffect(() => {
    if (page === "Distribution") {
      loadEmailTemplate();
      loadEmailHistory(historyFilterBatch);
    }
  }, [page, historyFilterBatch, loadEmailHistory, loadEmailTemplate]);

  // Poll running email jobs
  const emailJobId = emailJob?.id;
  const emailJobStatus = emailJob?.status;
  useEffect(() => {
    if (!emailJobId || TERMINAL_JOB_STATUSES.includes(emailJobStatus)) {
      return undefined;
    }

    let cancelled = false;
    let timer;

    async function poll() {
      try {
        const data = await apiFetch(
          `/api/email/jobs/${encodeURIComponent(emailJobId)}`
        );
        if (cancelled) return;
        const job = data.job;
        setEmailJob(job);
        if (TERMINAL_JOB_STATUSES.includes(job.status)) {
          await Promise.all([
            refreshWorkspace(batchFilter),
            loadEmailHistory(historyFilterBatch),
          ]);
          if (completedJobRef.current !== job.id) {
            completedJobRef.current = job.id;
            notify(
              `Email job finished: ${job.sent} sent, ${job.failed} failed, ${job.skipped} skipped.`,
              job.failed || job.skipped ? "error" : "success"
            );
          }
          return;
        }
        timer = window.setTimeout(poll, 900);
      } catch (error) {
        if (!cancelled) notify(error.message, "error");
      }
    }

    timer = window.setTimeout(poll, 500);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [emailJobId, emailJobStatus, batchFilter, historyFilterBatch, refreshWorkspace, loadEmailHistory, notify]);

  const emailJobActive = Boolean(
    emailJob && ["queued", "processing"].includes(emailJob.status)
  );

  // Batch switching
  async function handleBatchFilterChange(nextBatch) {
    setBatchFilter(nextBatch);
    setSelectedIds([]);
    try {
      await loadStudents(nextBatch);
    } catch (error) {
      notify(error.message, "error");
    }
  }

  // Excel upload helper — shared by file input change and drag-and-drop
  async function uploadExcelFile(file) {
    if (!file) return;
    if (!String(file.name || "").toLowerCase().endsWith(".xlsx")) {
      notify("Please select a valid .xlsx Excel file.", "error");
      window.scrollTo({ top: 0, behavior: "smooth" });
      return;
    }

    setUploadingExcel(true);
    setNotice(null);

    const formData = new FormData();
    formData.append("file", file);

    try {
      const data = await apiFetch("/api/students/upload", {
        method: "POST",
        body: formData,
      });

      const validation = data.validation || {};
      const issueCount = validation.invalid_rows?.length || 0;
      const uploadedBatchId = data.list?.id || "";
      setLastUploadReport({
        filename: data.filename || file.name,
        listId: uploadedBatchId,
        totalStudents: data.total_students || 0,
        reusedExisting: Boolean(data.reused_existing),
        validation,
      });

      const nextBatch = uploadedBatchId || batchFilter;
      if (uploadedBatchId) setBatchFilter(uploadedBatchId);
      await loadStudentLists();
      await loadStudents(nextBatch);

      if (data.reused_existing) {
        notify(
          `"${data.filename || file.name}" was already uploaded. Switched to existing batch (${data.total_students} students) — no duplicates created.`
        );
      } else {
        notify(
          `Uploaded "${data.filename || file.name}" with ${data.total_students} student(s).${
            issueCount ? ` ${issueCount} row(s) flagged for review.` : ""
          }`,
          issueCount ? "error" : "success"
        );
      }
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (error) {
      notify(error.message || "Excel upload failed.", "error");
      window.scrollTo({ top: 0, behavior: "smooth" });
    } finally {
      setUploadingExcel(false);
      if (fileInputRef.current) {
        fileInputRef.current.value = "";
      }
    }
  }

  async function handleExcelUpload(event) {
    const file = event.target.files?.[0];
    if (!file) return;
    await uploadExcelFile(file);
  }

  async function handleExcelDrop(event) {
    event.preventDefault();
    event.stopPropagation();
    setIsDragOverUpload(false);
    if (uploadingExcel) return;
    const file = event.dataTransfer?.files?.[0];
    if (file) await uploadExcelFile(file);
  }

  // Filtered students
  const filteredStudents = useMemo(() => {
    const query = searchTerm.trim().toLocaleLowerCase();
    return students.filter((student) => {
      const matchesStatus =
        statusFilter === "All" || student.email_status === statusFilter;
      const matchesSearch =
        !query ||
        [
          student.name,
          student.email,
          student.course,
          student.certificate_id,
          student.list_filename,
        ].some((val) => String(val ?? "").toLocaleLowerCase().includes(query));
      return matchesStatus && matchesSearch;
    });
  }, [students, searchTerm, statusFilter]);

  const activeStudent = useMemo(
    () =>
      students.find((item) => item.id === activeStudentId) ||
      filteredStudents[0] ||
      students[0] ||
      null,
    [students, filteredStudents, activeStudentId]
  );

  const previewHTML = useMemo(
    () =>
      renderCertificatePreviewHTML({
        template: templateHtml,
        student: activeStudent,
        templateSettings,
        signatories,
      }),
    [templateHtml, activeStudent, templateSettings, signatories]
  );

  const filteredHistory = useMemo(() => {
    const query = historySearch.trim().toLocaleLowerCase();
    return emailHistory.filter((entry) => {
      const matchesStatus =
        historyFilterStatus === "All" || entry.status === historyFilterStatus;
      const matchesSearch =
        !query ||
        [
          entry.student_name,
          entry.student_email,
          entry.certificate_id,
          entry.course_name,
          entry.list_name,
        ].some((val) => String(val ?? "").toLocaleLowerCase().includes(query));
      return matchesStatus && matchesSearch;
    });
  }, [emailHistory, historySearch, historyFilterStatus]);

  // Selection helpers
  function toggleSelect(studentId) {
    setSelectedIds((current) =>
      current.includes(studentId)
        ? current.filter((id) => id !== studentId)
        : [...current, studentId]
    );
  }

  function toggleSelectVisible(checked) {
    const visibleIds = filteredStudents.map((item) => item.id);
    if (checked) {
      setSelectedIds((current) => Array.from(new Set([...current, ...visibleIds])));
    } else {
      const visibleSet = new Set(visibleIds);
      setSelectedIds((current) => current.filter((id) => !visibleSet.has(id)));
    }
  }

  // Student editing
  function openStudentEditor(student) {
    const details = student.certificate_details || {};
    setEditingStudent(student);
    setStudentEditDraft({
      name: student.name || "",
      email: student.email || "",
      ...EMPTY_CERTIFICATE_FIELDS,
      course: student.course || "",
      event_name: details.event_name || "",
      certificate_heading: details.certificate_heading || "",
      certificate_subheading: details.certificate_subheading || "",
      certificate_description: details.certificate_description || "",
      organization_name: details.organization_name || "",
      college_name: details.college_name || "",
      issue_date: details.issue_date || "",
    });
  }

  async function saveStudentEdit(event) {
    event.preventDefault();
    if (!editingStudent) return;
    setSavingStudentEdit(true);
    const {
      name,
      email,
      course,
      event_name,
      certificate_heading,
      certificate_subheading,
      certificate_description,
      organization_name,
      college_name,
      issue_date,
    } = studentEditDraft;
    try {
      const data = await apiFetch(
        `/api/student-lists/${encodeURIComponent(editingStudent.list_id)}/students/${encodeURIComponent(editingStudent.id)}`,
        {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            name,
            email,
            course,
            certificate_details: {
              event_name,
              certificate_heading,
              certificate_subheading,
              certificate_description,
              organization_name,
              college_name,
              issue_date,
            },
          }),
        }
      );
      setEditingStudent(null);
      setActiveStudentId(data.student.id);
      await refreshWorkspace(batchFilter);
      notify("Student and certificate details saved.");
    } catch (error) {
      notify(error.message, "error");
    } finally {
      setSavingStudentEdit(false);
    }
  }

  function previewDraftInCertificates() {
    if (!editingStudent) return;
    setActiveStudentId(editingStudent.id);
    setEditingStudent(null);
    setPage("Certificates");
  }

  // Group certificate detail edits (only when viewing a specific batch)
  async function applyGroupCertificateDetails(scope) {
    if (batchFilter === "all") {
      notify("Select a specific batch first to apply group certificate details.", "error");
      return;
    }
    const fields = Object.fromEntries(
      Object.entries(groupFieldsDraft).filter(
        ([, val]) => typeof val === "string" && val.trim()
      )
    );
    if (!Object.keys(fields).length) {
      notify("Enter at least one field to apply.", "error");
      return;
    }
    if (scope === "selected" && !selectedIds.length) {
      notify("Select at least one student first.", "error");
      return;
    }
    setSavingGroupFields(true);
    try {
      await apiFetch(`/api/student-lists/${encodeURIComponent(batchFilter)}/details`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          fields,
          apply_to_all: scope === "all",
          student_ids: scope === "selected" ? selectedIds : undefined,
        }),
      });
      setGroupFieldsDraft(EMPTY_CERTIFICATE_FIELDS);
      setGroupFieldsOpen(false);
      await refreshWorkspace(batchFilter);
      notify("Certificate details updated.");
    } catch (error) {
      notify(error.message, "error");
    } finally {
      setSavingGroupFields(false);
    }
  }

  // Certificate PDF downloads
  async function downloadSinglePdf(student) {
    setGeneratingPdf(true);
    try {
      await downloadBlob(
        `/api/student-lists/${encodeURIComponent(student.list_id)}/students/${encodeURIComponent(student.id)}/certificate.pdf`,
        {},
        `${student.certificate_id}.pdf`
      );
      await refreshWorkspace(batchFilter);
      notify(`Downloaded ${student.certificate_id}.pdf.`);
    } catch (error) {
      notify(error.message, "error");
    } finally {
      setGeneratingPdf(false);
    }
  }

  async function downloadBulkPdfs(scope) {
    if (scope === "selected" && !selectedIds.length) {
      notify("Select at least one student first.", "error");
      return;
    }
    setGeneratingPdf(true);
    try {
      const endpoint =
        batchFilter === "all"
          ? "/api/certificates/bulk"
          : `/api/student-lists/${encodeURIComponent(batchFilter)}/certificates`;
      const body =
        scope === "all" ? { all: true } : { student_ids: selectedIds };

      const result = await downloadBlob(
        endpoint,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        },
        "certificates.zip"
      );
      const generated = result.headers.get("X-Certificates-Generated") || "0";
      const skipped = result.headers.get("X-Certificates-Skipped") || "0";
      await refreshWorkspace(batchFilter);
      notify(
        `Generated ${generated} certificate PDF(s).${
          skipped !== "0" ? ` Skipped ${skipped} without a name.` : ""
        }`
      );
    } catch (error) {
      notify(error.message, "error");
    } finally {
      setGeneratingPdf(false);
    }
  }

  // Format preview modal
  async function openFormatPreview(list) {
    setFormatPreviewLoading(true);
    try {
      const data = await apiFetch(
        `/api/student-lists/${encodeURIComponent(list.id)}/format-preview`
      );
      setFormatPreview({ ...data, list });
    } catch (error) {
      notify(error.message, "error");
    } finally {
      setFormatPreviewLoading(false);
    }
  }

  async function downloadFormattedCopy() {
    if (!formatPreview?.list) return;
    try {
      await downloadBlob(
        `/api/student-lists/${encodeURIComponent(formatPreview.list.id)}/formatted-workbook`,
        {},
        `formatted-${formatPreview.list.filename}`
      );
      notify("Formatted workbook copy downloaded.");
    } catch (error) {
      notify(error.message, "error");
    }
  }

  // Batch deletion & student removal (always via ConfirmModal)
  function requestDeleteBatch(list) {
    setConfirmAction({
      kind: "delete-batch",
      list,
      title: "Remove Upload Batch?",
      description: `Remove batch "${list.filename}" (${list.student_count} students) from active lists? Its sending history and database audit records will be retained, and the uploaded workbook file will be removed.`,
      confirmLabel: "Remove Batch",
      danger: true,
    });
  }

  function requestRemoveStudents(studentList) {
    if (!studentList.length) return;
    setConfirmAction({
      kind: "remove-students",
      students: studentList,
      title: `Remove ${studentList.length} Student(s)?`,
      description:
        "Remove the selected student(s) from the active roster? Their records and email history are preserved in the database.",
      confirmLabel: "Remove Selected",
      danger: true,
    });
  }

  // Email sending confirmation flows
  function requestSingleSend(student) {
    if (!emailConfigured) {
      notify(emailConfigMessage || getEmailErrorFallback(), "error");
      return;
    }
    const isResend = student.email_status === "Sent";
    setConfirmAction({
      kind: "email-single",
      student,
      resend: isResend,
      title: isResend ? "Resend Certificate Email?" : "Send Certificate Email?",
      description: isResend
        ? `${student.name} already received this certificate. Confirm if you want to send a new email with the attached PDF.`
        : `Send the personalized certificate PDF to ${student.name}?`,
      recipients: [student],
      confirmLabel: isResend ? "Resend Email" : "Send Email",
    });
  }

  function requestHistoryResend(entry) {
    if (!emailConfigured) {
      notify(emailConfigMessage || getEmailErrorFallback(), "error");
      return;
    }
    const studentObj = {
      id: entry.student_id,
      list_id: entry.list_id,
      name: entry.student_name,
      email: entry.student_email,
      certificate_id: entry.certificate_id,
    };
    setConfirmAction({
      kind: "email-single",
      student: studentObj,
      resend: true,
      title: "Resend Certificate from History?",
      description:
        "A new delivery attempt will be created. The previous history entry and PDF remain preserved.",
      recipients: [studentObj],
      confirmLabel: "Resend Email",
    });
  }

  function requestBulkSend(mode) {
    if (!emailConfigured) {
      notify(emailConfigMessage || getEmailErrorFallback(), "error");
      return;
    }
    let recipients = [];
    if (mode === "selected") {
      recipients = students.filter((item) => selectedIds.includes(item.id));
    } else if (mode === "failed") {
      recipients = students.filter((item) => item.email_status === "Failed");
    } else {
      recipients = students.filter((item) =>
        ["Pending", "Failed"].includes(item.email_status)
      );
    }

    if (!recipients.length) {
      notify(
        mode === "failed"
          ? "There are no failed recipients to retry."
          : "There are no eligible recipients to send certificates to.",
        "error"
      );
      return;
    }

    const alreadySent = recipients.filter(
      (item) => item.email_status === "Sent"
    ).length;

    setConfirmAction({
      kind: "email-bulk",
      mode,
      listId: batchFilter,
      studentIds: recipients.map((item) => item.id),
      recipients,
      alreadySent,
      resendSent: false,
      title:
        mode === "failed"
          ? "Retry Failed Emails?"
          : "Confirm Certificate Email Distribution",
      description: `Review the recipients below before sending. Each student receives an individual email with their own certificate PDF attached.`,
      confirmLabel: `Send to ${recipients.length} Recipient(s)`,
    });
  }

  async function executeConfirmedAction() {
    if (!confirmAction) return;
    const action = confirmAction;
    setConfirmAction(null);

    try {
      if (action.kind === "delete-batch") {
        await apiFetch(`/api/student-lists/${encodeURIComponent(action.list.id)}`, {
          method: "DELETE",
        });
        const nextBatch = batchFilter === action.list.id ? "all" : batchFilter;
        await refreshWorkspace(nextBatch);
        await loadEmailHistory(historyFilterBatch);
        notify(`Batch "${action.list.filename}" removed. Sending history was preserved.`);
        return;
      }

      if (action.kind === "remove-students") {
        const byList = new Map();
        for (const student of action.students) {
          const list = byList.get(student.list_id) || [];
          list.push(student.id);
          byList.set(student.list_id, list);
        }
        for (const [listId, ids] of byList.entries()) {
          await apiFetch(
            `/api/student-lists/${encodeURIComponent(listId)}/students/remove`,
            {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ student_ids: ids }),
            }
          );
        }
        setSelectedIds([]);
        await refreshWorkspace(batchFilter);
        notify(`Removed ${action.students.length} student(s) from the active list.`);
        return;
      }

      if (action.kind === "email-single") {
        const data = await apiFetch("/api/email/send", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            student_id: action.student.id,
            list_id: action.student.list_id,
            resend: Boolean(action.resend),
          }),
        });
        setEmailJob(data.job);
        setPage("Distribution");
        notify("Certificate email job started.");
        return;
      }

      if (action.kind === "email-bulk") {
        const data = await apiFetch("/api/email/bulk", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            mode: action.mode,
            list_id: action.listId,
            student_ids:
              action.mode === "selected" ? action.studentIds : undefined,
            resend_sent: Boolean(action.resendSent),
          }),
        });
        setEmailJob(data.job);
        setSelectedIds([]);
        notify("Bulk email job started.");
      }
    } catch (error) {
      notify(error.message, "error");
    }
  }

  // Settings save handlers
  async function saveTemplateSettings(event) {
    event.preventDefault();
    setSavingSettings(true);
    try {
      const data = await apiFetch("/api/settings/template", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ settings: templateSettings }),
      });
      setTemplateSettings((current) => ({ ...current, ...data.settings }));
      notify("Template settings saved.");
    } catch (error) {
      notify(error.message, "error");
    } finally {
      setSavingSettings(false);
    }
  }

  async function saveSignatories(event) {
    event.preventDefault();
    setSavingSettings(true);
    try {
      const data = await apiFetch("/api/settings/signatories", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ signatories }),
      });
      setSignatories(data.signatories);
      notify("Signatory settings saved.");
    } catch (error) {
      notify(error.message, "error");
    } finally {
      setSavingSettings(false);
    }
  }

  async function uploadSignatureImage(index, file) {
    if (!file) return;
    setUploadingSignatureFor(index);
    const formData = new FormData();
    formData.append("signature", file);
    try {
      const data = await apiFetch(`/api/settings/signatories/${index + 1}/signature`, {
        method: "POST",
        body: formData,
      });
      if (!data?.signature || !Array.isArray(data?.signatories)) {
        throw new Error("Server did not return the saved signature image.");
      }
      setSignatories(data.signatories);
      setBrokenSignatures((current) => ({ ...current, [index]: false }));
      notify(`Signature image saved for Signatory ${index + 1}.`);
    } catch (error) {
      notify(error.message, "error");
    } finally {
      setUploadingSignatureFor(null);
    }
  }

  async function removeSignatureImage(index) {
    setUploadingSignatureFor(index);
    try {
      const data = await apiFetch(`/api/settings/signatories/${index + 1}/signature`, {
        method: "DELETE",
      });
      if (Array.isArray(data?.signatories)) {
        setSignatories(data.signatories);
      }
      setBrokenSignatures((current) => ({ ...current, [index]: false }));
      notify(`Signature removed for Signatory ${index + 1}.`);
    } catch (error) {
      notify(error.message, "error");
    } finally {
      setUploadingSignatureFor(null);
    }
  }

  async function saveEmailTemplate(event) {
    event.preventDefault();
    setSavingEmailTemplate(true);
    try {
      const data = await apiFetch("/api/email/template", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(emailTemplate),
      });
      setEmailTemplate(data.template);
      notify("Email template saved.");
    } catch (error) {
      notify(error.message, "error");
    } finally {
      setSavingEmailTemplate(false);
    }
  }

  // Email preview substitution
  const previewStudent = activeStudent;
  const emailPreviewCourse = previewStudent
    ? buildCourseDisplay(previewStudent, templateSettings.default_course)
    : "";
  const emailPreviewCollege =
    previewStudent?.certificate_details?.college_name ||
    templateSettings.college_name ||
    "";
  const emailPreviewSubject = previewStudent
    ? (emailTemplate.subject || "")
        .replaceAll("{{STUDENT_NAME}}", previewStudent.name || "")
        .replaceAll("{{COURSE_NAME}}", emailPreviewCourse)
        .replaceAll("{{COLLEGE_NAME}}", emailPreviewCollege)
    : "";
  const emailPreviewBody = previewStudent
    ? (emailTemplate.body || "")
        .replaceAll("{{STUDENT_NAME}}", previewStudent.name || "")
        .replaceAll("{{COURSE_NAME}}", emailPreviewCourse)
        .replaceAll("{{COLLEGE_NAME}}", emailPreviewCollege)
    : "";

  const currentNav = NAV_ITEMS.find((item) => item.id === page) || NAV_ITEMS[0];
  const allVisibleSelected =
    filteredStudents.length > 0 &&
    filteredStudents.every((student) => selectedIds.includes(student.id));

  // Reusable batch selector dropdown
  const renderBatchSelect = (id = "batch-filter", value = batchFilter, onChange = handleBatchFilterChange) => (
    <label className="inline-filter" htmlFor={id}>
      <span>Batch</span>
      <select
        id={id}
        value={value}
        onChange={(event) => onChange(event.target.value)}
      >
        <option value="all">All Batches ({totals.students})</option>
        {studentLists.map((list) => (
          <option key={list.id} value={list.id}>
            {list.filename} ({list.student_count})
          </option>
        ))}
      </select>
    </label>
  );

  return (
    <div className={`erp-shell ${isEmbedded ? "embed-mode" : ""}`}>
      {!isEmbedded && mobileNavOpen && (
        <div
          className="sidebar-backdrop"
          onClick={() => setMobileNavOpen(false)}
        />
      )}

      {!isEmbedded && (
      <aside className={`erp-sidebar ${mobileNavOpen ? "is-open" : ""}`}>
        <div className="sidebar-brand">
          <div className="brand-mark">CA</div>
          <div>
            <div className="brand-title">Certificate Portal</div>
            <div className="brand-subtitle">Administration ERP</div>
          </div>
          <button
            type="button"
            className="sidebar-close icon-button"
            onClick={() => setMobileNavOpen(false)}
            aria-label="Close menu"
          >
            <Icon name="close" size={18} />
          </button>
        </div>

        <nav className="sidebar-nav" aria-label="Main navigation">
          {NAV_ITEMS.map((item) => (
            <button
              key={item.id}
              type="button"
              className={`nav-link ${page === item.id ? "is-active" : ""}`}
              onClick={() => {
                setPage(item.id);
                setMobileNavOpen(false);
                setNotice(null);
              }}
            >
              <Icon name={item.icon} size={18} />
              <span>{item.label}</span>
            </button>
          ))}
        </nav>

        <div className="sidebar-footer">
          <div className="sidebar-stat">
            <span>Batches</span>
            <strong>{totals.batches}</strong>
          </div>
          <div className="sidebar-stat">
            <span>Students</span>
            <strong>{totals.students}</strong>
          </div>
        </div>
      </aside>
      )}

      <div className="erp-main">
        <header className="erp-header">
          <div className="header-left">
            <button
              type="button"
              className="mobile-menu-btn icon-button"
              onClick={() => setMobileNavOpen(true)}
              aria-label="Open menu"
            >
              <Icon name="menu" size={20} />
            </button>
            <div>
              <h1>{currentNav.label}</h1>
              <p className="header-subtitle">
                {templateSettings.organization_name || "College Certificate Automation"}
              </p>
            </div>
          </div>

          <div className="header-actions">
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => refreshWorkspace(batchFilter)}
            >
              <Icon name="retry" size={15} /> Refresh
            </button>
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => setPage("Uploads")}
            >
              <Icon name="upload" size={15} /> Upload Excel
            </button>
          </div>
        </header>

        <main className="erp-content">
          {notice && (
            <div
              className={`alert ${
                notice.type === "error" ? "alert-error" : "alert-success"
              }`}
              role={notice.type === "error" ? "alert" : "status"}
            >
              <span>{notice.text}</span>
              <button
                type="button"
                className="icon-button"
                aria-label="Dismiss notification"
                onClick={() => setNotice(null)}
              >
                <Icon name="close" size={16} />
              </button>
            </div>
          )}

          {/* =================== DASHBOARD =================== */}
          {page === "Dashboard" && (
            <div className="page-stack">
              <div className="kpi-grid">
                <div className="kpi-card">
                  <span className="kpi-label">Upload Batches</span>
                  <strong className="kpi-value">{totals.batches}</strong>
                  <span className="kpi-meta">Active Excel workbooks</span>
                </div>
                <div className="kpi-card kpi-navy">
                  <span className="kpi-label">Total Students</span>
                  <strong className="kpi-value">{totals.students}</strong>
                  <span className="kpi-meta">Across all batches</span>
                </div>
                <div className="kpi-card">
                  <span className="kpi-label">Certificates Generated</span>
                  <strong className="kpi-value">{totals.generated}</strong>
                  <span className="kpi-meta">PDFs ready for download</span>
                </div>
                <div className="kpi-card">
                  <span className="kpi-label">Emails Sent</span>
                  <strong className="kpi-value text-success">{totals.sent}</strong>
                  <span className="kpi-meta">Delivered successfully</span>
                </div>
                <div className="kpi-card">
                  <span className="kpi-label">Emails Pending</span>
                  <strong className="kpi-value">{totals.pending}</strong>
                  <span className="kpi-meta">Awaiting distribution</span>
                </div>
                <div className="kpi-card">
                  <span className="kpi-label">Emails Failed</span>
                  <strong className="kpi-value text-danger">{totals.failed}</strong>
                  <span className="kpi-meta">Ready for retry</span>
                </div>
              </div>

              <div className="card">
                <div className="card-header">
                  <div>
                    <h2>Quick Actions</h2>
                    <p className="muted-text">Manage batches, student records, certificates, and emails.</p>
                  </div>
                </div>
                <div className="quick-actions">
                  <button
                    type="button"
                    className="btn btn-primary"
                    onClick={() => setPage("Uploads")}
                  >
                    <Icon name="upload" size={16} /> Upload Student Excel
                  </button>
                  <button
                    type="button"
                    className="btn btn-secondary"
                    onClick={() => {
                      setBatchFilter("all");
                      loadStudents("all");
                      setPage("Students");
                    }}
                  >
                    <Icon name="users" size={16} /> View All Students ({totals.students})
                  </button>
                  <button
                    type="button"
                    className="btn btn-secondary"
                    onClick={() => setPage("Certificates")}
                  >
                    <Icon name="certificate" size={16} /> Preview &amp; Generate PDFs
                  </button>
                  <button
                    type="button"
                    className="btn btn-secondary"
                    onClick={() => setPage("Distribution")}
                  >
                    <Icon name="mail" size={16} /> Email Distribution
                  </button>
                </div>
              </div>

              <div className="card">
                <div className="card-header">
                  <div>
                    <h2>Uploaded Batches</h2>
                    <p className="muted-text">Each Excel upload is stored as a separate batch. None overwrite previous uploads.</p>
                  </div>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={() => setPage("Uploads")}
                  >
                    Manage Batches
                  </button>
                </div>
                <div className="table-wrap">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Batch Filename</th>
                        <th>Uploaded At</th>
                        <th>Students</th>
                        <th>Generated</th>
                        <th>Sent</th>
                        <th>Pending</th>
                        <th>Failed</th>
                        <th>Actions</th>
                      </tr>
                    </thead>
                    <tbody>
                      {studentLists.map((list) => (
                        <tr key={list.id}>
                          <td><strong>{list.filename}</strong></td>
                          <td>{formatDateTime(list.uploaded_at)}</td>
                          <td>{list.student_count}</td>
                          <td>{list.generated_count}</td>
                          <td>{list.sent_count}</td>
                          <td>{list.pending_count}</td>
                          <td>{list.failed_count}</td>
                          <td>
                            <div className="row-actions">
                              <button
                                type="button"
                                className="btn btn-secondary btn-sm"
                                onClick={() => {
                                  handleBatchFilterChange(list.id);
                                  setPage("Students");
                                }}
                              >
                                View Students
                              </button>
                            </div>
                          </td>
                        </tr>
                      ))}
                      {!studentLists.length && (
                        <tr>
                          <td colSpan={8} className="table-empty">
                            No Excel batches uploaded yet. Click <strong>Upload Excel</strong> to import students.
                          </td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          )}

          {/* =================== UPLOAD & BATCHES =================== */}
          {page === "Uploads" && (
            <div className="page-stack">
              <div className="card">
                <div className="card-header">
                  <div>
                    <h2>Upload Student Excel File (.xlsx)</h2>
                    <p className="muted-text">
                      You can upload multiple different Excel files sequentially. Each file creates its own batch and keeps all previously imported students intact.
                    </p>
                  </div>
                  <button
                    type="button"
                    className="btn btn-primary btn-sm"
                    onClick={() => {
                      setEmImportEventId("");
                      setEmImportModalOpen(true);
                    }}
                  >
                    <Icon name="users" size={16} />
                    <span>Import from Event Manager</span>
                  </button>
                </div>

                <label
                  className={`upload-zone ${uploadingExcel ? "is-busy" : ""} ${isDragOverUpload ? "is-dragover" : ""}`}
                  onDragOver={(e) => {
                    e.preventDefault();
                    e.stopPropagation();
                    if (!uploadingExcel) setIsDragOverUpload(true);
                  }}
                  onDragLeave={(e) => {
                    e.preventDefault();
                    e.stopPropagation();
                    setIsDragOverUpload(false);
                  }}
                  onDrop={handleExcelDrop}
                >
                  <Icon name="upload" size={28} />
                  <strong>
                    {uploadingExcel
                      ? "Processing Excel workbook..."
                      : "Click or drag & drop an Excel workbook (.xlsx)"}
                  </strong>
                  <span>
                    Supports Event Manager exports directly! Required: Student Name, Email / College Email. Optional: Course Name, Event Name, Event Date / Issue Date, Organizer / Organization Name, PRN, Department, Venue.
                  </span>
                  <input
                    ref={fileInputRef}
                    type="file"
                    accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                    onChange={handleExcelUpload}
                    disabled={uploadingExcel}
                    aria-label="Upload Excel file"
                  />
                </label>

                {lastUploadReport && (
                  <div className="upload-summary">
                    <div>
                      <strong>
                        {lastUploadReport.reusedExisting
                          ? `Duplicate file detected — reused batch: ${lastUploadReport.filename}`
                          : `Last uploaded batch: ${lastUploadReport.filename}`}
                      </strong>
                      <p className="muted-text">
                        {lastUploadReport.totalStudents} student(s) ·{" "}
                        {lastUploadReport.validation?.empty_rows || 0} empty row(s) skipped ·{" "}
                        {lastUploadReport.validation?.duplicate_emails || 0} duplicate email(s) flagged ·{" "}
                        {lastUploadReport.validation?.invalid_emails || 0} invalid email(s) flagged ·{" "}
                        {lastUploadReport.validation?.missing_emails || 0} missing email(s)
                      </p>
                    </div>
                    <div className="row-actions">
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        onClick={() => {
                          handleBatchFilterChange(lastUploadReport.listId);
                          setPage("Students");
                        }}
                      >
                        View This Batch
                      </button>
                      <button
                        type="button"
                        className="btn btn-primary btn-sm"
                        onClick={() => {
                          handleBatchFilterChange("all");
                          setPage("Students");
                        }}
                      >
                        View All Students
                      </button>
                    </div>
                  </div>
                )}
              </div>

              <div className="card">
                <div className="card-header">
                  <div>
                    <h2>Batch History ({studentLists.length})</h2>
                    <p className="muted-text">
                      Inspect, validate, or remove individual uploaded batches.
                    </p>
                  </div>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={() => {
                      handleBatchFilterChange("all");
                      setPage("Students");
                    }}
                    disabled={!studentLists.length}
                  >
                    View All Batches Combined ({totals.students})
                  </button>
                </div>

                <div className="table-wrap">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Filename</th>
                        <th>Uploaded</th>
                        <th>Total</th>
                        <th>Generated</th>
                        <th>Sent</th>
                        <th>Pending</th>
                        <th>Failed</th>
                        <th>Skipped</th>
                        <th>Actions</th>
                      </tr>
                    </thead>
                    <tbody>
                      {studentLists.map((list) => (
                        <tr key={list.id}>
                          <td>
                            <strong>{list.filename}</strong>
                            <div className="cell-sub">ID: <code>{list.id.slice(0, 8)}</code></div>
                          </td>
                          <td>{formatDateTime(list.uploaded_at)}</td>
                          <td>{list.student_count}</td>
                          <td>{list.generated_count}</td>
                          <td>{list.sent_count}</td>
                          <td>{list.pending_count}</td>
                          <td>{list.failed_count}</td>
                          <td>{list.skipped_count}</td>
                          <td>
                            <div className="row-actions">
                              <button
                                type="button"
                                className="btn btn-secondary btn-sm"
                                onClick={() => {
                                  handleBatchFilterChange(list.id);
                                  setPage("Students");
                                }}
                              >
                                View
                              </button>
                              <button
                                type="button"
                                className="btn btn-secondary btn-sm"
                                onClick={() => openFormatPreview(list)}
                                disabled={formatPreviewLoading}
                              >
                                Validate
                              </button>
                              <button
                                type="button"
                                className="btn btn-danger btn-sm"
                                onClick={() => requestDeleteBatch(list)}
                                disabled={emailJobActive}
                              >
                                Remove
                              </button>
                            </div>
                          </td>
                        </tr>
                      ))}
                      {!studentLists.length && (
                        <tr>
                          <td colSpan={9} className="table-empty">
                            No batches uploaded yet.
                          </td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          )}

          {/* =================== STUDENTS =================== */}
          {page === "Students" && (
            <div className="page-stack">
              <div className="card">
                <div className="toolbar">
                  <div className="toolbar-left">
                    {renderBatchSelect("students-batch-filter")}
                    <label className="search-box">
                      <Icon name="search" size={16} />
                      <input
                        type="search"
                        placeholder="Search name, email, course, ID"
                        value={searchTerm}
                        onChange={(event) => setSearchTerm(event.target.value)}
                      />
                    </label>
                    <label className="inline-filter">
                      <span>Status</span>
                      <select
                        value={statusFilter}
                        onChange={(event) => setStatusFilter(event.target.value)}
                      >
                        {["All", "Pending", "Sent", "Failed", "Skipped", "Processing"].map(
                          (status) => (
                            <option key={status} value={status}>{status}</option>
                          )
                        )}
                      </select>
                    </label>
                  </div>
                  <div className="toolbar-right">
                    <span className="muted-text">
                      Showing {filteredStudents.length} of {students.length}
                    </span>
                  </div>
                </div>

                <div className="action-bar">
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={() => downloadBulkPdfs("selected")}
                    disabled={!selectedIds.length || generatingPdf || emailJobActive}
                  >
                    <Icon name="download" size={14} /> Download Selected PDFs ({selectedIds.length})
                  </button>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={() => downloadBulkPdfs("all")}
                    disabled={!students.length || generatingPdf || emailJobActive}
                  >
                    <Icon name="certificate" size={14} />
                    {generatingPdf ? "Generating..." : "Download All PDFs"}
                  </button>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={() => setGroupFieldsOpen((v) => !v)}
                    disabled={batchFilter === "all" || !students.length}
                    title={
                      batchFilter === "all"
                        ? "Filter to a specific batch to edit details in bulk"
                        : "Apply certificate details to selected or all students in this batch"
                    }
                  >
                    <Icon name="edit" size={14} /> Bulk Edit Certificate Info
                  </button>
                  <button
                    type="button"
                    className="btn btn-primary btn-sm"
                    onClick={() => requestBulkSend("selected")}
                    disabled={!selectedIds.length || emailJobActive || !emailConfigured}
                  >
                    <Icon name="mail" size={14} /> Send Selected ({selectedIds.length})
                  </button>
                  <button
                    type="button"
                    className="btn btn-danger btn-sm"
                    onClick={() =>
                      requestRemoveStudents(
                        students.filter((item) => selectedIds.includes(item.id))
                      )
                    }
                    disabled={!selectedIds.length || emailJobActive}
                  >
                    <Icon name="trash" size={14} /> Remove Selected
                  </button>
                </div>

                {groupFieldsOpen && batchFilter !== "all" && (
                  <div className="inline-editor-panel">
                    <div className="card-header" style={{ padding: "0 0 12px" }}>
                      <div>
                        <h3>Bulk Edit Certificate Details</h3>
                        <p className="muted-text">Blank fields stay unchanged. Student names and emails are never modified.</p>
                      </div>
                      <button
                        type="button"
                        className="icon-button"
                        onClick={() => setGroupFieldsOpen(false)}
                      >
                        <Icon name="close" size={16} />
                      </button>
                    </div>
                    <CertificateFields
                      values={groupFieldsDraft}
                      idPrefix="group-fields"
                      onChange={(field, value) =>
                        setGroupFieldsDraft((current) => ({
                          ...current,
                          [field]: value,
                        }))
                      }
                    />
                    <div className="row-actions" style={{ marginTop: 12 }}>
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        onClick={() => applyGroupCertificateDetails("selected")}
                        disabled={savingGroupFields || !selectedIds.length}
                      >
                        Apply to Selected ({selectedIds.length})
                      </button>
                      <button
                        type="button"
                        className="btn btn-primary btn-sm"
                        onClick={() => applyGroupCertificateDetails("all")}
                        disabled={savingGroupFields}
                      >
                        Apply to All in Batch
                      </button>
                    </div>
                  </div>
                )}

                <div className="table-wrap">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th className="col-check">
                          <input
                            type="checkbox"
                            aria-label="Select all visible students"
                            checked={allVisibleSelected}
                            onChange={(event) =>
                              toggleSelectVisible(event.target.checked)
                            }
                            disabled={!filteredStudents.length || emailJobActive}
                          />
                        </th>
                        <th>Student Name</th>
                        <th>Email</th>
                        <th>Course / Event</th>
                        <th>Batch</th>
                        <th>Certificate ID</th>
                        <th>PDF</th>
                        <th>Email Status</th>
                        <th>Actions</th>
                      </tr>
                    </thead>
                    <tbody>
                      {filteredStudents.map((student) => (
                        <tr key={student.id}>
                          <td className="col-check">
                            <input
                              type="checkbox"
                              aria-label={`Select ${student.name || student.email}`}
                              checked={selectedIds.includes(student.id)}
                              onChange={() => toggleSelect(student.id)}
                              disabled={emailJobActive}
                            />
                          </td>
                          <td><strong>{student.name || "Unnamed student"}</strong></td>
                          <td>{student.email || <span className="text-danger">Missing</span>}</td>
                          <td>{buildCourseDisplay(student, templateSettings.default_course) || "—"}</td>
                          <td><span className="batch-pill">{student.list_filename || student.list_id.slice(0, 8)}</span></td>
                          <td><code>{student.certificate_id}</code></td>
                          <td>
                            <StatusBadge
                              status={student.certificate_status}
                              variant="certificate"
                            />
                          </td>
                          <td>
                            <StatusBadge status={student.email_status} variant="email" />
                            {student.last_error && ["Failed", "Skipped"].includes(student.email_status) && (
                              <div className="cell-error" title={student.last_error}>
                                {student.last_error}
                              </div>
                            )}
                          </td>
                          <td>
                            <div className="row-actions">
                              <button
                                type="button"
                                className="btn btn-secondary btn-sm"
                                onClick={() => openStudentEditor(student)}
                              >
                                Edit
                              </button>
                              <button
                                type="button"
                                className="btn btn-secondary btn-sm"
                                onClick={() => {
                                  setActiveStudentId(student.id);
                                  setPage("Certificates");
                                }}
                              >
                                Preview
                              </button>
                              <button
                                type="button"
                                className="btn btn-secondary btn-sm"
                                onClick={() => downloadSinglePdf(student)}
                                disabled={generatingPdf || !student.name?.trim()}
                              >
                                PDF
                              </button>
                              <button
                                type="button"
                                className="btn btn-primary btn-sm"
                                onClick={() => requestSingleSend(student)}
                                disabled={
                                  !emailConfigured ||
                                  emailJobActive ||
                                  student.email_status === "Processing" ||
                                  (student.email_status === "Skipped" && Boolean(student.last_error))
                                }
                              >
                                {student.email_status === "Sent" ? "Resend" : "Send"}
                              </button>
                            </div>
                          </td>
                        </tr>
                      ))}
                      {!filteredStudents.length && (
                        <tr>
                          <td colSpan={9} className="table-empty">
                            {students.length
                              ? "No students match your search or filter."
                              : "No student records yet. Upload an Excel workbook in Upload & Batches."}
                          </td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          )}

          {/* =================== CERTIFICATES =================== */}
          {page === "Certificates" && (
            <div className="certificates-layout">
              <div className="card certificates-list-card">
                <div className="certificates-list-controls">
                  {renderBatchSelect("cert-batch-filter")}
                  <label className="search-box">
                    <Icon name="search" size={15} />
                    <input
                      type="search"
                      placeholder="Filter students"
                      value={searchTerm}
                      onChange={(event) => setSearchTerm(event.target.value)}
                    />
                  </label>
                </div>

                <div className="student-picker-list">
                  {filteredStudents.map((student) => (
                    <button
                      key={student.id}
                      type="button"
                      className={`picker-row ${
                        activeStudent?.id === student.id ? "is-selected" : ""
                      }`}
                      onClick={() => setActiveStudentId(student.id)}
                    >
                      <div>
                        <strong>{student.name || "Unnamed student"}</strong>
                        <small>{student.email || "No email"}</small>
                        <small className="muted-text">
                          {student.certificate_id} · {student.list_filename || ""}
                        </small>
                      </div>
                      <StatusBadge
                        status={student.certificate_status}
                        variant="certificate"
                      />
                    </button>
                  ))}
                  {!filteredStudents.length && (
                    <div className="empty-block">
                      <p>No students available. Upload an Excel batch first.</p>
                    </div>
                  )}
                </div>
              </div>

              <div className="card certificates-preview-card">
                <div className="card-header">
                  <div>
                    <h2>{activeStudent ? activeStudent.name : "Certificate Template Preview"}</h2>
                    <p className="muted-text">
                      {activeStudent
                        ? `${activeStudent.certificate_id} · ${buildCourseDisplay(activeStudent, templateSettings.default_course) || "Default course"}`
                        : "Select a student on the left to preview their personalized certificate."}
                    </p>
                  </div>
                  <div className="row-actions">
                    <div className="zoom-group" role="group" aria-label="Zoom">
                      <button
                        type="button"
                        className={previewZoom === "fit" ? "is-active" : ""}
                        onClick={() => setPreviewZoom("fit")}
                      >
                        Fit
                      </button>
                      <button
                        type="button"
                        className={previewZoom === "actual" ? "is-active" : ""}
                        onClick={() => setPreviewZoom("actual")}
                      >
                        100%
                      </button>
                    </div>
                    {activeStudent && (
                      <>
                        <button
                          type="button"
                          className="btn btn-secondary btn-sm"
                          onClick={() => openStudentEditor(activeStudent)}
                        >
                          <Icon name="edit" size={14} /> Edit
                        </button>
                        <button
                          type="button"
                          className="btn btn-primary btn-sm"
                          onClick={() => downloadSinglePdf(activeStudent)}
                          disabled={generatingPdf || !activeStudent.name?.trim()}
                        >
                          <Icon name="download" size={14} />
                          {generatingPdf ? "Generating..." : "Download PDF"}
                        </button>
                      </>
                    )}
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      onClick={() => downloadBulkPdfs("all")}
                      disabled={!students.length || generatingPdf}
                    >
                      Download All ZIP
                    </button>
                  </div>
                </div>

                <CertificatePreviewFrame html={previewHTML} zoom={previewZoom} />
              </div>
            </div>
          )}

          {/* =================== EMAIL DISTRIBUTION =================== */}
          {page === "Distribution" && (
            <div className="page-stack">
              {!emailConfigured && (
                <div className="alert alert-warning" role="alert">
                  <Icon name="alert" size={18} />
                  <span>
                    <strong>Email credentials not configured.</strong>{" "}
                    {emailConfigMessage || getEmailErrorFallback()}
                  </span>
                </div>
              )}

              <div className="kpi-grid kpi-grid-4">
                <div className="kpi-card">
                  <span className="kpi-label">Pending</span>
                  <strong className="kpi-value">
                    {students.filter((s) => s.email_status === "Pending").length}
                  </strong>
                </div>
                <div className="kpi-card">
                  <span className="kpi-label">Processing</span>
                  <strong className="kpi-value">
                    {students.filter((s) => s.email_status === "Processing").length}
                  </strong>
                </div>
                <div className="kpi-card">
                  <span className="kpi-label">Sent</span>
                  <strong className="kpi-value text-success">
                    {students.filter((s) => s.email_status === "Sent").length}
                  </strong>
                </div>
                <div className="kpi-card">
                  <span className="kpi-label">Failed</span>
                  <strong className="kpi-value text-danger">
                    {students.filter((s) => s.email_status === "Failed").length}
                  </strong>
                </div>
              </div>

              {emailJob && (
                <div className="card">
                  <div className="card-header">
                    <div>
                      <h3>
                        {emailJobActive ? "Sending Certificates..." : "Email Delivery Summary"}
                      </h3>
                      <p className="muted-text">
                        Status: {emailJob.status.replaceAll("_", " ")} · {emailJob.sent} sent · {emailJob.failed} failed · {emailJob.skipped} skipped · {emailJob.remaining} remaining
                      </p>
                    </div>
                    <strong>{emailJob.progress}%</strong>
                  </div>
                  <div className="progress-track">
                    <div
                      className="progress-fill"
                      style={{ width: `${emailJob.progress}%` }}
                    />
                  </div>
                  {emailJob.error && <p className="text-danger" style={{ marginTop: 8 }}>{emailJob.error}</p>}
                </div>
              )}

              <div className="card">
                <div className="toolbar">
                  <div className="toolbar-left">
                    {renderBatchSelect("dist-batch-filter")}
                    <label className="search-box">
                      <Icon name="search" size={16} />
                      <input
                        type="search"
                        placeholder="Search recipient name or email"
                        value={searchTerm}
                        onChange={(event) => setSearchTerm(event.target.value)}
                      />
                    </label>
                    <label className="inline-filter">
                      <span>Status</span>
                      <select
                        value={statusFilter}
                        onChange={(event) => setStatusFilter(event.target.value)}
                      >
                        {["All", "Pending", "Sent", "Failed", "Skipped", "Processing"].map(
                          (status) => (
                            <option key={status} value={status}>{status}</option>
                          )
                        )}
                      </select>
                    </label>
                  </div>
                </div>

                <div className="action-bar">
                  <button
                    type="button"
                    className="btn btn-primary btn-sm"
                    onClick={() => requestBulkSend("selected")}
                    disabled={!emailConfigured || !selectedIds.length || emailJobActive}
                  >
                    <Icon name="mail" size={14} /> Send Selected ({selectedIds.length})
                  </button>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={() => requestBulkSend("pending")}
                    disabled={
                      !emailConfigured ||
                      emailJobActive ||
                      !students.some((s) => ["Pending", "Failed"].includes(s.email_status))
                    }
                  >
                    Send Pending &amp; Failed
                  </button>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={() => requestBulkSend("failed")}
                    disabled={
                      !emailConfigured ||
                      emailJobActive ||
                      !students.some((s) => s.email_status === "Failed")
                    }
                  >
                    <Icon name="retry" size={14} /> Retry Failed Only
                  </button>
                </div>

                <div className="table-wrap">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th className="col-check">
                          <input
                            type="checkbox"
                            aria-label="Select all visible recipients"
                            checked={allVisibleSelected}
                            onChange={(event) =>
                              toggleSelectVisible(event.target.checked)
                            }
                            disabled={!filteredStudents.length || emailJobActive}
                          />
                        </th>
                        <th>Student</th>
                        <th>Recipient Email</th>
                        <th>Batch</th>
                        <th>Certificate ID</th>
                        <th>Status</th>
                        <th>Action</th>
                      </tr>
                    </thead>
                    <tbody>
                      {filteredStudents.map((student) => (
                        <tr key={student.id}>
                          <td className="col-check">
                            <input
                              type="checkbox"
                              checked={selectedIds.includes(student.id)}
                              onChange={() => toggleSelect(student.id)}
                              disabled={emailJobActive}
                            />
                          </td>
                          <td>
                            <strong>{student.name || "Unnamed student"}</strong>
                            <div className="cell-sub">{student.course || "—"}</div>
                          </td>
                          <td>{student.email || <span className="text-danger">Missing</span>}</td>
                          <td><span className="batch-pill">{student.list_filename || student.list_id.slice(0, 8)}</span></td>
                          <td><code>{student.certificate_id}</code></td>
                          <td>
                            <StatusBadge status={student.email_status} variant="email" />
                            {student.last_error && ["Failed", "Skipped"].includes(student.email_status) && (
                              <div className="cell-error" title={student.last_error}>
                                {student.last_error}
                              </div>
                            )}
                          </td>
                          <td>
                            <button
                              type="button"
                              className="btn btn-primary btn-sm"
                              onClick={() => requestSingleSend(student)}
                              disabled={
                                !emailConfigured ||
                                emailJobActive ||
                                student.email_status === "Processing" ||
                                (student.email_status === "Skipped" && Boolean(student.last_error))
                              }
                            >
                              {student.email_status === "Sent"
                                ? "Resend"
                                : student.email_status === "Failed"
                                  ? "Retry"
                                  : "Send"}
                            </button>
                          </td>
                        </tr>
                      ))}
                      {!filteredStudents.length && (
                        <tr>
                          <td colSpan={7} className="table-empty">
                            No recipients match the current filters.
                          </td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </div>
              </div>

              <div className="two-col-grid">
                <form className="card" onSubmit={saveEmailTemplate}>
                  <div className="card-header">
                    <div>
                      <h3>Email Message Template</h3>
                      <p className="muted-text">
                        Placeholders: <code>{"{{STUDENT_NAME}}"}</code>, <code>{"{{COURSE_NAME}}"}</code>, <code>{"{{COLLEGE_NAME}}"}</code>
                      </p>
                    </div>
                  </div>
                  <label className="form-field" style={{ marginBottom: 12 }}>
                    <span>Subject</span>
                    <input
                      value={emailTemplate.subject}
                      onChange={(event) =>
                        setEmailTemplate((current) => ({
                          ...current,
                          subject: event.target.value,
                        }))
                      }
                      maxLength={200}
                      required
                    />
                  </label>
                  <label className="form-field" style={{ marginBottom: 12 }}>
                    <span>Body</span>
                    <textarea
                      rows={7}
                      value={emailTemplate.body}
                      onChange={(event) =>
                        setEmailTemplate((current) => ({
                          ...current,
                          body: event.target.value,
                        }))
                      }
                      maxLength={10000}
                      required
                    />
                  </label>
                  <button
                    type="submit"
                    className="btn btn-primary"
                    disabled={savingEmailTemplate}
                  >
                    <Icon name="save" size={15} />
                    {savingEmailTemplate ? "Saving..." : "Save Email Template"}
                  </button>
                </form>

                <div className="card">
                  <div className="card-header">
                    <div>
                      <h3>Message Preview</h3>
                      <p className="muted-text">Each recipient receives an individual email with their own PDF.</p>
                    </div>
                  </div>
                  {previewStudent ? (
                    <>
                      <label className="form-field" style={{ marginBottom: 12 }}>
                        <span>Preview Recipient</span>
                        <select
                          value={previewStudent.id}
                          onChange={(event) => setActiveStudentId(event.target.value)}
                        >
                          {students.map((student) => (
                            <option key={student.id} value={student.id}>
                              {student.name} ({student.email || "No email"})
                            </option>
                          ))}
                        </select>
                      </label>
                      <div className="email-preview-box">
                        <div><strong>To:</strong> {previewStudent.name} &lt;{previewStudent.email}&gt;</div>
                        <div><strong>Subject:</strong> {emailPreviewSubject}</div>
                        <pre>{emailPreviewBody}</pre>
                        <div className="attachment-chip">
                          <Icon name="file" size={14} /> {previewStudent.certificate_id}.pdf
                        </div>
                      </div>
                    </>
                  ) : (
                    <div className="empty-block">
                      <p>Upload a student batch to preview messages.</p>
                    </div>
                  )}
                </div>
              </div>

              <div className="card">
                <div className="card-header">
                  <div>
                    <h3>Email Sending History ({filteredHistory.length})</h3>
                    <p className="muted-text">Audit log of all sent, failed, and skipped delivery attempts.</p>
                  </div>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={() => loadEmailHistory(historyFilterBatch)}
                  >
                    <Icon name="retry" size={14} /> Refresh History
                  </button>
                </div>

                <div className="toolbar">
                  <div className="toolbar-left">
                    {renderBatchSelect(
                      "history-batch-filter",
                      historyFilterBatch,
                      (val) => setHistoryFilterBatch(val)
                    )}
                    <label className="search-box">
                      <Icon name="search" size={15} />
                      <input
                        type="search"
                        placeholder="Search history"
                        value={historySearch}
                        onChange={(event) => setHistorySearch(event.target.value)}
                      />
                    </label>
                    <label className="inline-filter">
                      <span>Status</span>
                      <select
                        value={historyFilterStatus}
                        onChange={(event) => setHistoryFilterStatus(event.target.value)}
                      >
                        {["All", "Sent", "Failed", "Skipped", "Processing"].map(
                          (status) => (
                            <option key={status} value={status}>{status}</option>
                          )
                        )}
                      </select>
                    </label>
                  </div>
                </div>

                <div className="table-wrap">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Student / Email</th>
                        <th>Batch</th>
                        <th>Certificate ID</th>
                        <th>Status</th>
                        <th>Timestamp</th>
                        <th>Error / Note</th>
                        <th>PDF</th>
                        <th>Action</th>
                      </tr>
                    </thead>
                    <tbody>
                      {filteredHistory.map((entry) => (
                        <tr key={entry.id}>
                          <td>
                            <strong>{entry.student_name || "Unnamed student"}</strong>
                            <div className="cell-sub">{entry.student_email}</div>
                          </td>
                          <td><span className="batch-pill">{entry.list_name || "—"}</span></td>
                          <td><code>{entry.certificate_id}</code></td>
                          <td><StatusBadge status={entry.status} variant="email" /></td>
                          <td>{formatDateTime(entry.attempted_at)}</td>
                          <td className="cell-error">{entry.error || "—"}</td>
                          <td>
                            {entry.pdf_filename ? (
                              <a
                                className="link"
                                href={apiUrl(`/api/email/history/${entry.id}/certificate`)}
                                target="_blank"
                                rel="noreferrer"
                              >
                                PDF
                              </a>
                            ) : (
                              "—"
                            )}
                          </td>
                          <td>
                            <button
                              type="button"
                              className="btn btn-secondary btn-sm"
                              onClick={() => requestHistoryResend(entry)}
                              disabled={
                                !emailConfigured ||
                                emailJobActive ||
                                entry.status === "Processing" ||
                                !entry.current_student_id ||
                                entry.current_email_status === "Skipped"
                              }
                            >
                              Resend
                            </button>
                          </td>
                        </tr>
                      ))}
                      {!filteredHistory.length && (
                        <tr>
                          <td colSpan={8} className="table-empty">
                            No email delivery attempts recorded yet.
                          </td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          )}

          {/* =================== SETTINGS =================== */}
          {page === "Settings" && (
            <div className="page-stack">
              <div className="tabs">
                <button
                  type="button"
                  className={settingsTab === "template" ? "is-active" : ""}
                  onClick={() => setSettingsTab("template")}
                >
                  Certificate Template Settings
                </button>
                <button
                  type="button"
                  className={settingsTab === "signatories" ? "is-active" : ""}
                  onClick={() => setSettingsTab("signatories")}
                >
                  Authorized Signatories
                </button>
              </div>

              {settingsTab === "template" ? (
                <form className="card" onSubmit={saveTemplateSettings}>
                  <div className="card-header">
                    <div>
                      <h2>Certificate Template Settings</h2>
                      <p className="muted-text">
                        These defaults are saved on the server and applied to previews and generated PDFs.
                      </p>
                    </div>
                  </div>

                  <div className="form-grid">
                    <label className="form-field">
                      <span>Foundation Name</span>
                      <input
                        value={templateSettings.foundation_name}
                        onChange={(event) =>
                          setTemplateSettings((c) => ({
                            ...c,
                            foundation_name: event.target.value,
                          }))
                        }
                        maxLength={500}
                        required
                      />
                    </label>
                    <label className="form-field">
                      <span>Established Year</span>
                      <input
                        value={templateSettings.established_year}
                        onChange={(event) =>
                          setTemplateSettings((c) => ({
                            ...c,
                            established_year: event.target.value,
                          }))
                        }
                        maxLength={20}
                        required
                      />
                    </label>
                    <label className="form-field form-field-full">
                      <span>College Name</span>
                      <input
                        value={templateSettings.college_name}
                        onChange={(event) =>
                          setTemplateSettings((c) => ({
                            ...c,
                            college_name: event.target.value,
                          }))
                        }
                        maxLength={500}
                        required
                      />
                    </label>
                    <label className="form-field">
                      <span>Organization Short Name</span>
                      <input
                        value={templateSettings.organization_name}
                        onChange={(event) =>
                          setTemplateSettings((c) => ({
                            ...c,
                            organization_name: event.target.value,
                          }))
                        }
                        maxLength={500}
                        required
                      />
                    </label>
                    <label className="form-field">
                      <span>Default Course Name</span>
                      <input
                        value={templateSettings.default_course}
                        onChange={(event) =>
                          setTemplateSettings((c) => ({
                            ...c,
                            default_course: event.target.value,
                          }))
                        }
                        maxLength={500}
                        required
                      />
                    </label>
                    <label className="form-field">
                      <span>Certificate Heading</span>
                      <input
                        value={templateSettings.certificate_heading}
                        onChange={(event) =>
                          setTemplateSettings((c) => ({
                            ...c,
                            certificate_heading: event.target.value,
                          }))
                        }
                        maxLength={500}
                        required
                      />
                    </label>
                    <label className="form-field">
                      <span>Certificate Subheading</span>
                      <input
                        value={templateSettings.certificate_subheading}
                        onChange={(event) =>
                          setTemplateSettings((c) => ({
                            ...c,
                            certificate_subheading: event.target.value,
                          }))
                        }
                        maxLength={500}
                        required
                      />
                    </label>
                    <label className="form-field">
                      <span>Default Certificate Date</span>
                      <input
                        type="date"
                        value={templateSettings.certificate_date}
                        onChange={(event) =>
                          setTemplateSettings((c) => ({
                            ...c,
                            certificate_date: event.target.value,
                          }))
                        }
                        required
                      />
                    </label>
                    <label className="form-field form-field-full">
                      <span>Certificate Description</span>
                      <textarea
                        rows={3}
                        value={templateSettings.certificate_description}
                        onChange={(event) =>
                          setTemplateSettings((c) => ({
                            ...c,
                            certificate_description: event.target.value,
                          }))
                        }
                        maxLength={500}
                        required
                      />
                    </label>
                  </div>

                  <div className="row-actions" style={{ marginTop: 18 }}>
                    <button
                      type="button"
                      className="btn btn-secondary"
                      onClick={loadSettingsData}
                      disabled={savingSettings}
                    >
                      Reset to Saved
                    </button>
                    <button
                      type="submit"
                      className="btn btn-primary"
                      disabled={savingSettings}
                    >
                      <Icon name="save" size={15} />
                      {savingSettings ? "Saving..." : "Save Template Settings"}
                    </button>
                  </div>
                </form>
              ) : (
                <form className="card" onSubmit={saveSignatories}>
                  <div className="card-header">
                    <div>
                      <h2>Authorized Signatories</h2>
                      <p className="muted-text">
                        Configure the three signatories printed at the bottom of certificates.
                      </p>
                    </div>
                  </div>

                  <div className="signatory-list">
                    {signatories.map((person, index) => (
                      <div className="signatory-card" key={index}>
                        <div className="signatory-card-title">
                          Signatory {index + 1}
                        </div>
                        <div className="form-grid">
                          <label className="form-field">
                            <span>Full Name</span>
                            <input
                              value={person.name}
                              onChange={(event) =>
                                setSignatories((current) =>
                                  current.map((item, i) =>
                                    i === index
                                      ? { ...item, name: event.target.value }
                                      : item
                                  )
                                )
                              }
                              maxLength={120}
                              required
                            />
                          </label>
                          <label className="form-field">
                            <span>Designation / Role</span>
                            <input
                              value={person.role}
                              onChange={(event) =>
                                setSignatories((current) =>
                                  current.map((item, i) =>
                                    i === index
                                      ? { ...item, role: event.target.value }
                                      : item
                                  )
                                )
                              }
                              maxLength={120}
                              required
                            />
                          </label>
                        </div>
                        <div className="signature-upload-row">
                          <div className="signature-preview-box">
                            {person.signature && !brokenSignatures[index] ? (
                              <img
                                src={apiUrl(person.signature)}
                                alt={`${person.name || `Signatory ${index + 1}`} signature`}
                                className="signature-preview-img"
                                onError={() => {
                                  setBrokenSignatures((current) => ({
                                    ...current,
                                    [index]: true,
                                  }));
                                  notify(
                                    `Could not load the signature image for Signatory ${index + 1}. Please re-upload it.`,
                                    "error"
                                  );
                                }}
                              />
                            ) : person.signature && brokenSignatures[index] ? (
                              <span className="text-danger">Image failed to load</span>
                            ) : (
                              <span className="muted-text">No signature</span>
                            )}
                          </div>
                          <div className="row-actions">
                            <label className="btn btn-secondary btn-sm">
                              <Icon name="upload" size={14} />
                              {uploadingSignatureFor === index
                                ? "Uploading..."
                                : person.signature
                                  ? "Replace Signature"
                                  : "Upload Signature Image"}
                              <input
                                type="file"
                                accept=".png,.jpg,.jpeg"
                                hidden
                                disabled={uploadingSignatureFor !== null}
                                onChange={(event) => {
                                  const file = event.target.files?.[0];
                                  if (file) uploadSignatureImage(index, file);
                                  event.target.value = "";
                                }}
                              />
                            </label>
                            {person.signature && (
                              <button
                                type="button"
                                className="btn btn-secondary btn-sm"
                                disabled={uploadingSignatureFor !== null}
                                onClick={() => removeSignatureImage(index)}
                              >
                                <Icon name="trash" size={14} /> Remove
                              </button>
                            )}
                          </div>
                        </div>
                      </div>
                    ))}
                  </div>

                  <div className="row-actions" style={{ marginTop: 18 }}>
                    <button
                      type="button"
                      className="btn btn-secondary"
                      onClick={loadSettingsData}
                      disabled={savingSettings}
                    >
                      Reset to Saved
                    </button>
                    <button
                      type="submit"
                      className="btn btn-primary"
                      disabled={savingSettings}
                    >
                      <Icon name="save" size={15} />
                      {savingSettings ? "Saving..." : "Save Signatories"}
                    </button>
                  </div>
                </form>
              )}
            </div>
          )}
        </main>
      </div>

      {/* Modals */}
      {editingStudent && (
        <StudentEditorModal
          student={editingStudent}
          draft={studentEditDraft}
          saving={savingStudentEdit}
          onChange={(field, value) =>
            setStudentEditDraft((current) => ({ ...current, [field]: value }))
          }
          onClose={() => setEditingStudent(null)}
          onPreview={previewDraftInCertificates}
          onSave={saveStudentEdit}
        />
      )}

      {formatPreview && (
        <FormatPreviewModal
          preview={formatPreview}
          onClose={() => setFormatPreview(null)}
          onDownload={downloadFormattedCopy}
        />
      )}

      {confirmAction && (
        <ConfirmModal
          title={confirmAction.title}
          description={confirmAction.description}
          confirmLabel={confirmAction.confirmLabel}
          danger={Boolean(confirmAction.danger)}
          recipients={confirmAction.recipients || null}
          checkbox={
            confirmAction.kind === "email-bulk" && confirmAction.alreadySent > 0
              ? {
                  label: `Explicitly resend to ${confirmAction.alreadySent} already-sent student(s)`,
                  checked: Boolean(confirmAction.resendSent),
                  onChange: (checked) =>
                    setConfirmAction((current) => ({
                      ...current,
                      resendSent: checked,
                    })),
                }
              : null
          }
          onCancel={() => setConfirmAction(null)}
          onConfirm={executeConfirmedAction}
        />
      )}

      {emImportModalOpen && (
        <EventManagerImportModal
          initialEventId={emImportEventId}
          onClose={() => {
            setEmImportModalOpen(false);
            setEmImportEventId("");
          }}
          onImported={async (result) => {
            setEmImportModalOpen(false);
            setEmImportEventId("");
            const targetListId = result?.list?.id || "all";
            setBatchFilter(targetListId);
            await refreshWorkspace(targetListId);
            notify(result?.message || "Eligible participants imported from Event Manager.", "success");
            setPage("Students");
          }}
        />
      )}
    </div>
  );
}

export default App;
