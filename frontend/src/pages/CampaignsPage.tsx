import React, { useCallback, useEffect, useState } from "react";
import {
  CheckCircle2,
  Eye,
  Lock,
  Pause,
  Play,
  Plus,
  RotateCcw,
  Send,
  XCircle,
} from "lucide-react";
import { apiClient, extractApiErrorMessage } from "@/lib/api";
import type {
  CampaignOut,
  CampaignPreviewResponse,
  CompanyListResponse,
  EmailTemplateDocument,
  ResumeListResponse,
} from "@/types/api";
import { PageHeader } from "@/components/common/PageHeader";
import { EmptyState } from "@/components/common/EmptyState";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

export function CampaignsPage() {
  const [template, setTemplate] = useState<EmailTemplateDocument | null>(null);
  const [campaigns, setCampaigns] = useState<CampaignOut[]>([]);
  const [companiesData, setCompaniesData] = useState<CompanyListResponse | null>(null);
  const [resumesData, setResumesData] = useState<ResumeListResponse | null>(null);
  const [preview, setPreview] = useState<CampaignPreviewResponse | null>(null);

  const [campaignName, setCampaignName] = useState("Hyderabad IT Internship Batch 1");
  const [selectedContactIds, setSelectedContactIds] = useState<string[]>([]);
  const [selectedResumeId, setSelectedResumeId] = useState<string>("");
  const [creating, setCreating] = useState(false);
  const [busyAction, setBusyAction] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    try {
      const [tplRes, campRes, compRes, resRes] = await Promise.all([
        apiClient.get<EmailTemplateDocument>("/settings/email-template"),
        apiClient.get<CampaignOut[]>("/campaigns"),
        apiClient.get<CompanyListResponse>("/companies"),
        apiClient.get<ResumeListResponse>("/resumes"),
      ]);
      setTemplate(tplRes.data);
      setCampaigns(campRes.data);
      setCompaniesData(compRes.data);
      setResumesData(resRes.data);
      if (resRes.data.default_resume_id && !selectedResumeId) {
        setSelectedResumeId(resRes.data.default_resume_id);
      }
    } catch (err) {
      setError(extractApiErrorMessage(err));
    }
  }, [selectedResumeId]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  // Poll live progress while any campaign is actively sending
  useEffect(() => {
    const hasSending = campaigns.some((c) => c.status === "sending");
    if (!hasSending) return;
    const interval = setInterval(() => {
      void loadAll();
      if (preview?.campaign.id) {
        void apiClient
          .get<CampaignPreviewResponse>(`/campaigns/${preview.campaign.id}/preview`)
          .then((res) => setPreview(res.data))
          .catch(() => {});
      }
    }, 3000);
    return () => clearInterval(interval);
  }, [campaigns, loadAll, preview?.campaign.id]);

  const allContacts =
    companiesData?.items.flatMap((comp) =>
      comp.contacts.map((c) => ({ ...c, companyName: comp.name }))
    ) ?? [];

  const toggleContact = (id: string) => {
    setSelectedContactIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]
    );
  };

  const handleCreateDraft = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setCreating(true);
    try {
      const res = await apiClient.post<CampaignOut>("/campaigns", {
        name: campaignName,
        contact_ids: selectedContactIds,
        resume_id: selectedResumeId || null,
      });
      await loadAll();
      const prevRes = await apiClient.get<CampaignPreviewResponse>(`/campaigns/${res.data.id}/preview`);
      setPreview(prevRes.data);
    } catch (err) {
      setError(extractApiErrorMessage(err));
    } finally {
      setCreating(false);
    }
  };

  const handleOpenPreview = async (campaignId: string) => {
    setError(null);
    try {
      const res = await apiClient.get<CampaignPreviewResponse>(`/campaigns/${campaignId}/preview`);
      setPreview(res.data);
    } catch (err) {
      setError(extractApiErrorMessage(err));
    }
  };

  const runCampaignAction = async (fn: () => Promise<void>, campaignId: string) => {
    setError(null);
    setBusyAction(true);
    try {
      await fn();
      await loadAll();
      await handleOpenPreview(campaignId);
    } catch (err) {
      setError(extractApiErrorMessage(err));
    } finally {
      setBusyAction(false);
    }
  };

  const handleApprove = (campaignId: string) =>
    runCampaignAction(async () => {
      await apiClient.post(`/campaigns/${campaignId}/approve`);
    }, campaignId);

  const handleStart = (camp: CampaignOut) => {
    if (
      !window.confirm(
        `Start sending '${camp.name}' (${camp.total_recipients} recipients) sequentially via your connected Gmail account?`
      )
    ) {
      return;
    }
    void runCampaignAction(async () => {
      await apiClient.post(`/campaigns/${camp.id}/start`, { confirmed: true });
    }, camp.id);
  };

  const handlePause = (campaignId: string) =>
    runCampaignAction(async () => {
      await apiClient.post(`/campaigns/${campaignId}/pause`);
    }, campaignId);

  const handleResume = (campaignId: string) =>
    runCampaignAction(async () => {
      await apiClient.post(`/campaigns/${campaignId}/resume`);
    }, campaignId);

  const handleCancel = (camp: CampaignOut) => {
    if (!window.confirm(`Cancel all remaining unsent recipients in '${camp.name}'?`)) return;
    void runCampaignAction(async () => {
      await apiClient.post(`/campaigns/${camp.id}/cancel`);
    }, camp.id);
  };

  const handleRetryFailed = (camp: CampaignOut) => {
    const includePermanent = window.confirm(
      "Click OK to retry all failed recipients (including permanent/ambiguous failures after checking Gmail Sent), or Cancel to retry only confirmed transient failures."
    );
    void runCampaignAction(async () => {
      await apiClient.post(`/campaigns/${camp.id}/retry`, {
        confirmed: true,
        include_permanent_or_ambiguous: includePermanent,
      });
    }, camp.id);
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Email Campaigns"
        description="Prepare campaigns, preview exact immutable emails, and control sequential Gmail sending with pause, resume, cancel, and retry."
      />

      {error && (
        <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          {error}
        </div>
      )}

      {/* Campaign Preparation Form */}
      <Card>
        <CardHeader>
          <CardTitle>Prepare New Campaign Draft</CardTitle>
          <CardDescription>
            Select imported contacts and your uploaded resume PDF. The immutable template will be used verbatim.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {allContacts.length === 0 || !resumesData || resumesData.items.length === 0 ? (
            <EmptyState
              icon={Send}
              title="Import contacts and upload a resume first"
              description="Campaigns require at least one imported contact on the Companies page and one uploaded PDF on the Resumes page."
            />
          ) : (
            <form onSubmit={handleCreateDraft} className="space-y-4">
              <div className="grid gap-4 sm:grid-cols-2">
                <div>
                  <label className="mb-1.5 block text-xs font-medium text-slate-700">
                    Campaign Name
                  </label>
                  <Input
                    value={campaignName}
                    onChange={(e) => setCampaignName(e.target.value)}
                    required
                  />
                </div>
                <div>
                  <label className="mb-1.5 block text-xs font-medium text-slate-700">
                    Resume Attachment
                  </label>
                  <select
                    value={selectedResumeId}
                    onChange={(e) => setSelectedResumeId(e.target.value)}
                    className="h-9 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900"
                  >
                    {resumesData.items.map((r) => (
                      <option key={r.id} value={r.id}>
                        {r.filename} {r.is_default ? "(Default)" : ""}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div>
                <div className="mb-2 flex items-center justify-between">
                  <label className="text-xs font-medium text-slate-700">
                    Select Recipients ({selectedContactIds.length} of {allContacts.length} selected)
                  </label>
                  <div className="flex gap-2">
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      onClick={() => setSelectedContactIds(allContacts.map((c) => c.id))}
                    >
                      Select All
                    </Button>
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      onClick={() => setSelectedContactIds([])}
                    >
                      Clear
                    </Button>
                  </div>
                </div>
                <div className="max-h-48 overflow-y-auto divide-y divide-slate-100 rounded-lg border border-slate-200">
                  {allContacts.map((c) => (
                    <label
                      key={c.id}
                      className="flex cursor-pointer items-center justify-between px-3 py-2 hover:bg-slate-50"
                    >
                      <div className="flex items-center gap-2.5 text-xs">
                        <input
                          type="checkbox"
                          checked={selectedContactIds.includes(c.id)}
                          onChange={() => toggleContact(c.id)}
                        />
                        <span className="font-medium text-slate-900">{c.companyName}</span>
                        <span className="text-slate-500">{c.email}</span>
                      </div>
                    </label>
                  ))}
                </div>
              </div>

              <Button type="submit" disabled={selectedContactIds.length === 0 || creating}>
                <Plus className="h-4 w-4" />
                {creating ? "Preparing Draft..." : "Create Campaign Draft & Preview"}
              </Button>
            </form>
          )}
        </CardContent>
      </Card>

      {/* Campaign Dashboard List */}
      {campaigns.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle>Campaign Dashboard</CardTitle>
            <CardDescription>
              Approve, start, pause, resume, cancel, or retry campaigns with live per-recipient progress.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            {campaigns.map((camp) => {
              const p = camp.progress;
              return (
                <div key={camp.id} className="rounded-xl border border-slate-200 p-4 space-y-3">
                  <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-sm font-semibold text-slate-900">{camp.name}</span>
                        <Badge
                          variant={
                            camp.status === "completed" || camp.status === "approved"
                              ? "success"
                              : camp.status === "cancelled"
                              ? "danger"
                              : "warning"
                          }
                        >
                          {camp.status}
                        </Badge>
                      </div>
                      <p className="mt-1 text-xs text-slate-500">
                        Attachment: {camp.resume_filename} • Progress: {p?.progress_percentage ?? 0}%
                      </p>
                    </div>

                    <div className="flex flex-wrap items-center gap-2">
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() => void handleOpenPreview(camp.id)}
                      >
                        <Eye className="h-3.5 w-3.5" />
                        Details
                      </Button>

                      {camp.status === "pending_approval" && (
                        <Button
                          size="sm"
                          disabled={busyAction}
                          onClick={() => void handleApprove(camp.id)}
                        >
                          <CheckCircle2 className="h-3.5 w-3.5" />
                          Approve
                        </Button>
                      )}

                      {camp.status === "approved" && (
                        <Button
                          size="sm"
                          disabled={busyAction}
                          onClick={() => handleStart(camp)}
                        >
                          <Play className="h-3.5 w-3.5" />
                          Start Sending
                        </Button>
                      )}

                      {camp.status === "sending" && (
                        <Button
                          variant="outline"
                          size="sm"
                          disabled={busyAction}
                          onClick={() => void handlePause(camp.id)}
                        >
                          <Pause className="h-3.5 w-3.5" />
                          Pause
                        </Button>
                      )}

                      {camp.status === "paused" && (
                        <Button
                          size="sm"
                          disabled={busyAction}
                          onClick={() => void handleResume(camp.id)}
                        >
                          <Play className="h-3.5 w-3.5" />
                          Resume
                        </Button>
                      )}

                      {(camp.status === "approved" ||
                        camp.status === "sending" ||
                        camp.status === "paused") && (
                        <Button
                          variant="destructive"
                          size="sm"
                          disabled={busyAction}
                          onClick={() => handleCancel(camp)}
                        >
                          <XCircle className="h-3.5 w-3.5" />
                          Cancel
                        </Button>
                      )}

                      {(p?.failed ?? 0) > 0 && camp.status !== "sending" && (
                        <Button
                          variant="outline"
                          size="sm"
                          disabled={busyAction}
                          onClick={() => handleRetryFailed(camp)}
                        >
                          <RotateCcw className="h-3.5 w-3.5" />
                          Retry Failed ({p?.failed})
                        </Button>
                      )}
                    </div>
                  </div>

                  {p && (
                    <div className="space-y-2">
                      <div className="h-2 w-full overflow-hidden rounded-full bg-slate-100">
                        <div
                          className="h-full bg-indigo-600 transition-all"
                          style={{ width: `${p.progress_percentage}%` }}
                        />
                      </div>
                      <div className="flex flex-wrap gap-2 text-xs">
                        <Badge variant="outline">Total: {p.total_recipients}</Badge>
                        <Badge variant="outline">Pending: {p.pending}</Badge>
                        <Badge variant="outline">Processing: {p.processing}</Badge>
                        <Badge variant="success">Sent: {p.sent}</Badge>
                        <Badge variant={p.failed > 0 ? "danger" : "outline"}>Failed: {p.failed}</Badge>
                        <Badge variant="outline">Skipped: {p.skipped}</Badge>
                        <Badge variant="outline">Cancelled: {p.cancelled}</Badge>
                      </div>
                    </div>
                  )}
                </div>
              );
            })}
          </CardContent>
        </Card>
      )}

      {/* Campaign Preview & Per-Recipient Results */}
      {preview && (
        <Card className="border-indigo-200">
          <CardHeader>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <CardTitle>Campaign Results & Preview: {preview.campaign.name}</CardTitle>
                <CardDescription>
                  Per-recipient delivery status, Gmail IDs, failure reasons, and immutable message preview.
                </CardDescription>
              </div>
              <Badge variant="outline">{preview.campaign.status}</Badge>
            </div>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="max-h-72 overflow-auto rounded-lg border border-slate-200">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 text-slate-600">
                  <tr>
                    <th className="px-3 py-2">Company</th>
                    <th className="px-3 py-2">Recipient Email</th>
                    <th className="px-3 py-2">Status</th>
                    <th className="px-3 py-2">Gmail Message ID / Error</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {preview.recipients.map((r) => (
                    <tr key={r.contact_id}>
                      <td className="px-3 py-2 font-medium text-slate-900">{r.company_name}</td>
                      <td className="px-3 py-2 text-slate-700">{r.recipient_email}</td>
                      <td className="px-3 py-2">
                        <Badge
                          variant={
                            r.delivery_status === "sent"
                              ? "success"
                              : r.delivery_status === "failed"
                              ? "danger"
                              : "outline"
                          }
                        >
                          {r.delivery_status}
                        </Badge>
                      </td>
                      <td className="px-3 py-2 text-slate-500">
                        {r.gmail_message_id ? (
                          <code>{r.gmail_message_id}</code>
                        ) : r.error_message ? (
                          <span className="text-red-600">
                            {r.failure_kind ? `[${r.failure_kind}] ` : ""}
                            {r.error_message}
                          </span>
                        ) : (
                          "—"
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
              <p className="text-xs font-medium text-slate-500">Subject (Immutable)</p>
              <p className="mt-0.5 text-sm font-semibold text-slate-900">{preview.subject}</p>
            </div>
            <div className="rounded-lg border border-slate-200 bg-slate-50 p-4">
              <p className="mb-1.5 text-xs font-medium text-slate-500">Message Body (Immutable)</p>
              <pre className="whitespace-pre-wrap font-sans text-sm leading-relaxed text-slate-800">
                {preview.body}
              </pre>
            </div>
          </CardContent>
        </Card>
      )}

      {/* Immutable Template Card */}
      <Card>
        <CardHeader>
          <div className="flex items-center justify-between gap-2">
            <div>
              <CardTitle>Immutable Application Email Template</CardTitle>
              <CardDescription>
                Version-controlled and locked. AI and campaign tools cannot modify this subject or body.
              </CardDescription>
            </div>
            <Badge variant="success">
              <Lock className="mr-1 h-3 w-3" />
              Immutable v{template?.version ?? "1.0.0"}
            </Badge>
          </div>
        </CardHeader>
        <CardContent className="space-y-3">
          {template && (
            <>
              <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                <p className="text-xs font-medium text-slate-500">Subject</p>
                <p className="mt-0.5 text-sm font-semibold text-slate-900">{template.subject}</p>
              </div>
              <div className="rounded-lg border border-slate-200 bg-slate-50 p-4">
                <p className="mb-1.5 text-xs font-medium text-slate-500">Message Body</p>
                <pre className="whitespace-pre-wrap font-sans text-sm leading-relaxed text-slate-800">
                  {template.body}
                </pre>
              </div>
            </>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
