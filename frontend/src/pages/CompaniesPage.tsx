import React, { useCallback, useEffect, useState } from "react";
import {
  Building2,
  CheckCircle2,
  Download,
  Mail,
  Plus,
  Search,
  Trash2,
  Upload,
  X,
  AlertTriangle,
} from "lucide-react";
import { apiClient, extractApiErrorMessage } from "@/lib/api";
import type {
  CompanyListResponse,
  CompanyWithContacts,
  CsvConfirmResponse,
  CsvPreviewResponse,
} from "@/types/api";
import { PageHeader } from "@/components/common/PageHeader";
import { EmptyState } from "@/components/common/EmptyState";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";

export function CompaniesPage() {
  const [data, setData] = useState<CompanyListResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [industryFilter, setIndustryFilter] = useState("");

  // CSV Upload & Preview state
  const [showUploadModal, setShowUploadModal] = useState(false);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<CsvPreviewResponse | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [confirmLoading, setConfirmLoading] = useState(false);
  const [importResult, setImportResult] = useState<CsvConfirmResponse | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);

  // Add Contact inline modal state
  const [addContactFor, setAddContactFor] = useState<CompanyWithContacts | null>(null);
  const [newContactEmail, setNewContactEmail] = useState("");
  const [newContactName, setNewContactName] = useState("");
  const [newContactRole, setNewContactRole] = useState("");
  const [contactSaving, setContactSaving] = useState(false);

  const loadCompanies = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await apiClient.get<CompanyListResponse>("/companies", {
        params: {
          q: search || undefined,
          industry: industryFilter || undefined,
        },
      });
      setData(res.data);
    } catch (err) {
      setError(extractApiErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [search, industryFilter]);

  useEffect(() => {
    const timer = setTimeout(() => {
      void loadCompanies();
    }, 200);
    return () => clearTimeout(timer);
  }, [loadCompanies]);

  const handlePreviewCsv = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedFile) return;
    setPreviewLoading(true);
    setUploadError(null);
    setImportResult(null);

    try {
      const formData = new FormData();
      formData.append("file", selectedFile);
      const res = await apiClient.post<CsvPreviewResponse>("/companies/csv/preview", formData, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      setPreview(res.data);
    } catch (err) {
      setUploadError(extractApiErrorMessage(err));
    } finally {
      setPreviewLoading(false);
    }
  };

  const handleConfirmImport = async () => {
    if (!preview || preview.valid_contacts.length === 0) return;
    setConfirmLoading(true);
    setUploadError(null);
    try {
      const res = await apiClient.post<CsvConfirmResponse>("/companies/csv/confirm", {
        filename: preview.filename,
        contacts: preview.valid_contacts,
      });
      setImportResult(res.data);
      setPreview(null);
      setSelectedFile(null);
      await loadCompanies();
    } catch (err) {
      setUploadError(extractApiErrorMessage(err));
    } finally {
      setConfirmLoading(false);
    }
  };

  const handleDownloadPreviewReport = () => {
    if (!preview) return;
    const blob = new Blob([JSON.stringify(preview, null, 2)], {
      type: "application/json",
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `csv-preview-summary-${preview.filename}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleDeleteCompany = async (company: CompanyWithContacts) => {
    if (!window.confirm(`Delete '${company.name}' and all of its contacts?`)) return;
    try {
      await apiClient.delete(`/companies/${company.id}`);
      await loadCompanies();
    } catch (err) {
      setError(extractApiErrorMessage(err));
    }
  };

  const handleDeleteContact = async (contactId: string, email: string) => {
    if (!window.confirm(`Remove contact '${email}'?`)) return;
    try {
      await apiClient.delete(`/companies/contacts/${contactId}`);
      await loadCompanies();
    } catch (err) {
      setError(extractApiErrorMessage(err));
    }
  };

  const handleAddContactSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!addContactFor || !newContactEmail.trim()) return;
    setContactSaving(true);
    try {
      await apiClient.post(`/companies/${addContactFor.id}/contacts`, {
        email: newContactEmail.trim(),
        name: newContactName.trim() || null,
        role: newContactRole.trim() || null,
      });
      setAddContactFor(null);
      setNewContactEmail("");
      setNewContactName("");
      setNewContactRole("");
      await loadCompanies();
    } catch (err) {
      setError(extractApiErrorMessage(err));
    } finally {
      setContactSaving(false);
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Companies & Contacts"
        description="Upload your HR/Careers CSV from your computer, review duplicates & invalid emails, and manage company contacts."
        actions={
          <Button
            onClick={() => {
              setShowUploadModal(true);
              setUploadError(null);
              setImportResult(null);
            }}
          >
            <Upload className="h-4 w-4" />
            Upload CSV
          </Button>
        }
      />

      {error && (
        <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          {error}
        </div>
      )}

      {importResult && (
        <Card className="border-emerald-200 bg-emerald-50/60">
          <CardContent className="flex items-center justify-between gap-4 p-4">
            <div className="flex items-center gap-3 text-sm text-emerald-900">
              <CheckCircle2 className="h-5 w-5 shrink-0 text-emerald-600" />
              <span>
                Import complete: <strong>{importResult.companies_created}</strong> new companies,{" "}
                <strong>{importResult.contacts_created}</strong> contacts added,{" "}
                <strong>{importResult.duplicates_skipped}</strong> duplicates skipped.
              </span>
            </div>
            <Button variant="ghost" size="sm" onClick={() => setImportResult(null)}>
              Dismiss
            </Button>
          </CardContent>
        </Card>
      )}

      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex flex-1 flex-col gap-2 sm:flex-row">
          <div className="relative flex-1 max-w-sm">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
            <Input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search company, location, or email..."
              className="pl-9"
            />
          </div>
          <Input
            value={industryFilter}
            onChange={(e) => setIndustryFilter(e.target.value)}
            placeholder="Filter by industry..."
            className="max-w-xs"
          />
        </div>
        <div className="flex items-center gap-2 text-xs text-slate-500">
          <Badge variant="outline">{data?.total_companies ?? 0} Companies</Badge>
          <Badge variant="outline">{data?.total_contacts ?? 0} Contacts</Badge>
        </div>
      </div>

      {loading ? (
        <Card>
          <CardContent className="py-12 text-center text-sm text-slate-500">
            Loading companies and contacts...
          </CardContent>
        </Card>
      ) : !data || data.items.length === 0 ? (
        <EmptyState
          icon={Building2}
          title="No companies imported yet"
          description="Click 'Upload CSV' to select your Hyderabad HR & Careers CSV file from your computer, preview the parsed contacts, and confirm the import."
          action={
            <Button onClick={() => setShowUploadModal(true)}>
              <Upload className="h-4 w-4" />
              Upload CSV
            </Button>
          }
        />
      ) : (
        <div className="space-y-3">
          {data.items.map((company) => (
            <Card key={company.id}>
              <CardHeader className="pb-3">
                <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
                  <div>
                    <div className="flex items-center gap-2">
                      <CardTitle>{company.name}</CardTitle>
                      <Badge variant="outline">{company.location}</Badge>
                    </div>
                    {company.industry && (
                      <CardDescription className="mt-1">{company.industry}</CardDescription>
                    )}
                    <div className="mt-1 flex flex-wrap gap-3 text-xs text-slate-500">
                      {company.website && (
                        <a
                          href={company.website}
                          target="_blank"
                          rel="noreferrer"
                          className="text-indigo-600 hover:underline"
                        >
                          Website
                        </a>
                      )}
                      {company.careers_url && (
                        <a
                          href={company.careers_url}
                          target="_blank"
                          rel="noreferrer"
                          className="text-indigo-600 hover:underline"
                        >
                          Careers Page
                        </a>
                      )}
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => setAddContactFor(company)}
                    >
                      <Plus className="h-3.5 w-3.5" />
                      Add Contact
                    </Button>
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => void handleDeleteCompany(company)}
                      title="Delete company"
                    >
                      <Trash2 className="h-4 w-4 text-red-500" />
                    </Button>
                  </div>
                </div>
              </CardHeader>
              <CardContent className="pt-0">
                {company.contacts.length === 0 ? (
                  <p className="text-xs text-slate-400">No contacts recorded for this company.</p>
                ) : (
                  <div className="divide-y divide-slate-100 rounded-lg border border-slate-200">
                    {company.contacts.map((contact) => (
                      <div
                        key={contact.id}
                        className="flex flex-col gap-2 p-3 sm:flex-row sm:items-center sm:justify-between"
                      >
                        <div className="min-w-0">
                          <div className="flex flex-wrap items-center gap-2">
                            <Mail className="h-3.5 w-3.5 text-slate-400" />
                            <span className="text-sm font-medium text-slate-900">
                              {contact.email}
                            </span>
                            {contact.contact_type && (
                              <Badge variant="default">{contact.contact_type}</Badge>
                            )}
                            {contact.contact_category && (
                              <Badge variant="outline">{contact.contact_category}</Badge>
                            )}
                          </div>
                          {contact.verification_evidence && (
                            <p className="mt-1 text-xs text-slate-500">
                              {contact.verification_evidence}
                            </p>
                          )}
                        </div>
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => void handleDeleteContact(contact.id, contact.email)}
                        >
                          <Trash2 className="h-3.5 w-3.5 text-slate-400 hover:text-red-600" />
                        </Button>
                      </div>
                    ))}
                  </div>
                )}
              </CardContent>
            </Card>
          ))}
        </div>
      )}

      {/* Browser CSV Upload & Preview Modal */}
      {showUploadModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
          <div className="max-h-[90vh] w-full max-w-4xl overflow-y-auto rounded-xl bg-white p-6 shadow-xl">
            <div className="mb-4 flex items-center justify-between">
              <div>
                <h2 className="text-lg font-semibold text-slate-900">Upload Companies CSV</h2>
                <p className="text-xs text-slate-500">
                  Select a CSV file from your computer to preview valid, invalid, and duplicate contacts before importing.
                </p>
              </div>
              <button
                onClick={() => setShowUploadModal(false)}
                className="rounded-lg p-1 text-slate-400 hover:bg-slate-100"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <form onSubmit={handlePreviewCsv} className="mb-5 flex flex-col gap-3 sm:flex-row sm:items-center">
              <input
                type="file"
                accept=".csv,text/csv"
                onChange={(e) => {
                  setSelectedFile(e.target.files?.[0] ?? null);
                  setPreview(null);
                  setUploadError(null);
                }}
                className="block w-full text-sm text-slate-600 file:mr-4 file:rounded-lg file:border-0 file:bg-indigo-50 file:px-4 file:py-2 file:text-xs file:font-semibold file:text-indigo-700 hover:file:bg-indigo-100"
              />
              <Button type="submit" disabled={!selectedFile || previewLoading}>
                {previewLoading ? "Analyzing..." : "Preview CSV"}
              </Button>
            </form>

            {uploadError && (
              <div className="mb-4 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">
                {uploadError}
              </div>
            )}

            {preview && (
              <div className="space-y-4">
                <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
                  <div className="rounded-lg border border-slate-200 p-3">
                    <p className="text-xs text-slate-500">Total Rows</p>
                    <p className="text-lg font-bold">{preview.total_rows}</p>
                  </div>
                  <div className="rounded-lg border border-emerald-200 bg-emerald-50/50 p-3">
                    <p className="text-xs text-emerald-700">Valid Contacts</p>
                    <p className="text-lg font-bold text-emerald-800">{preview.valid_count}</p>
                  </div>
                  <div className="rounded-lg border border-amber-200 bg-amber-50/50 p-3">
                    <p className="text-xs text-amber-700">Duplicates</p>
                    <p className="text-lg font-bold text-amber-800">{preview.duplicate_count}</p>
                  </div>
                  <div className="rounded-lg border border-red-200 bg-red-50/50 p-3">
                    <p className="text-xs text-red-700">Invalid</p>
                    <p className="text-lg font-bold text-red-800">{preview.invalid_count}</p>
                  </div>
                  <div className="rounded-lg border border-slate-200 p-3">
                    <p className="text-xs text-slate-500">Encoding</p>
                    <p className="text-sm font-semibold">{preview.detected_encoding}</p>
                  </div>
                </div>

                {preview.invalid_records.length > 0 && (
                  <div className="rounded-lg border border-red-200 bg-red-50/40 p-3">
                    <p className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-red-800">
                      <AlertTriangle className="h-4 w-4" />
                      Invalid Records ({preview.invalid_records.length})
                    </p>
                    <div className="max-h-32 overflow-y-auto text-xs text-red-700 space-y-1">
                      {preview.invalid_records.map((item, idx) => (
                        <div key={idx}>
                          Row {item.row_number} ({item.company_name || "Unknown"}): {item.raw_email} — {item.reason}
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {preview.duplicate_records.length > 0 && (
                  <div className="rounded-lg border border-amber-200 bg-amber-50/40 p-3">
                    <p className="mb-2 text-xs font-semibold text-amber-800">
                      Duplicate Records ({preview.duplicate_records.length})
                    </p>
                    <div className="max-h-32 overflow-y-auto text-xs text-amber-700 space-y-1">
                      {preview.duplicate_records.map((item, idx) => (
                        <div key={idx}>
                          Row {item.row_number} ({item.company_name}): {item.raw_email} — {item.reason}
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {preview.valid_contacts.length > 0 && (
                  <div className="max-h-60 overflow-auto rounded-lg border border-slate-200">
                    <table className="w-full text-left text-xs">
                      <thead className="bg-slate-50 text-slate-600">
                        <tr>
                          <th className="px-3 py-2">Company</th>
                          <th className="px-3 py-2">Email</th>
                          <th className="px-3 py-2">Type</th>
                          <th className="px-3 py-2">Location</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100">
                        {preview.valid_contacts.map((c, idx) => (
                          <tr key={idx}>
                            <td className="px-3 py-2 font-medium text-slate-900">{c.company_name}</td>
                            <td className="px-3 py-2 text-slate-700">{c.email}</td>
                            <td className="px-3 py-2 text-slate-500">{c.contact_type || "—"}</td>
                            <td className="px-3 py-2 text-slate-500">{c.location}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}

                <div className="flex flex-wrap items-center justify-between gap-3 pt-2">
                  <Button type="button" variant="outline" size="sm" onClick={handleDownloadPreviewReport}>
                    <Download className="h-4 w-4" />
                    Download Preview Summary
                  </Button>
                  <div className="flex items-center gap-2">
                    <Button type="button" variant="outline" onClick={() => setShowUploadModal(false)}>
                      Cancel
                    </Button>
                    <Button
                      type="button"
                      disabled={preview.valid_contacts.length === 0 || confirmLoading}
                      onClick={() => void handleConfirmImport()}
                    >
                      {confirmLoading
                        ? "Importing..."
                        : `Confirm Import (${preview.valid_contacts.length} contacts)`}
                    </Button>
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Add Contact Modal */}
      {addContactFor && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
          <div className="w-full max-w-md rounded-xl bg-white p-6 shadow-xl">
            <h3 className="text-base font-semibold text-slate-900">
              Add Contact for {addContactFor.name}
            </h3>
            <form onSubmit={handleAddContactSubmit} className="mt-4 space-y-3">
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">Email *</label>
                <Input
                  type="email"
                  required
                  value={newContactEmail}
                  onChange={(e) => setNewContactEmail(e.target.value)}
                  placeholder="hr@company.com"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">Contact Name</label>
                <Input
                  value={newContactName}
                  onChange={(e) => setNewContactName(e.target.value)}
                  placeholder="Optional"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">Role</label>
                <Input
                  value={newContactRole}
                  onChange={(e) => setNewContactRole(e.target.value)}
                  placeholder="HR / Talent Acquisition"
                />
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <Button type="button" variant="outline" onClick={() => setAddContactFor(null)}>
                  Cancel
                </Button>
                <Button type="submit" disabled={contactSaving}>
                  {contactSaving ? "Saving..." : "Save Contact"}
                </Button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
