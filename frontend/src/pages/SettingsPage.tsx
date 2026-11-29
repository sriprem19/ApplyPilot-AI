import React, { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  BellRing,
  CheckCircle2,
  CircleDashed,
  ExternalLink,
  Mail,
  MessageCircle,
  RotateCcw,
  Send,
  ShieldCheck,
  Sparkles,
  Unplug,
} from "lucide-react";
import { apiClient, extractApiErrorMessage } from "@/lib/api";
import type {
  AIStatusResponse,
  EmailTemplateDocument,
  GmailConnectionStatus,
  IntegrationsStatusResponse,
  ResumeListResponse,
  TestEmailResponse,
  WhatsAppNotificationOut,
  WhatsAppStatusResponse,
} from "@/types/api";
import { PageHeader } from "@/components/common/PageHeader";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

export function SettingsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const [data, setData] = useState<IntegrationsStatusResponse | null>(null);
  const [gmailStatus, setGmailStatus] = useState<GmailConnectionStatus | null>(null);
  const [resumes, setResumes] = useState<ResumeListResponse | null>(null);
  const [template, setTemplate] = useState<EmailTemplateDocument | null>(null);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [oauthNotice, setOauthNotice] = useState<string | null>(null);

  // Test email state
  const [testRecipient, setTestRecipient] = useState("");
  const [selectedResumeId, setSelectedResumeId] = useState("");
  const [testApproved, setTestApproved] = useState(false);
  const [sendingTest, setSendingTest] = useState(false);
  const [testResult, setTestResult] = useState<TestEmailResponse | null>(null);
  const [testError, setTestError] = useState<string | null>(null);

  // WhatsApp state
  const [waStatus, setWaStatus] = useState<WhatsAppStatusResponse | null>(null);
  const [waNotifications, setWaNotifications] = useState<WhatsAppNotificationOut[]>([]);
  const [waRecipient, setWaRecipient] = useState("");
  const [waEnabled, setWaEnabled] = useState(true);
  const [waNotifyUnmatched, setWaNotifyUnmatched] = useState(false);
  const [waSaving, setWaSaving] = useState(false);
  const [waTesting, setWaTesting] = useState(false);
  const [waNotice, setWaNotice] = useState<string | null>(null);
  const [waError, setWaError] = useState<string | null>(null);

  // AI provider state
  const [aiStatus, setAiStatus] = useState<AIStatusResponse | null>(null);
  const [aiProvider, setAiProvider] = useState<AIStatusResponse["provider"]>("none");
  const [aiModel, setAiModel] = useState("");
  const [aiSaving, setAiSaving] = useState(false);
  const [aiNotice, setAiNotice] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [intRes, gmailRes, resRes, tplRes, waRes, waListRes, aiRes] = await Promise.all([
        apiClient.get<IntegrationsStatusResponse>("/settings/integrations"),
        apiClient.get<GmailConnectionStatus>("/integrations/gmail/status"),
        apiClient.get<ResumeListResponse>("/resumes"),
        apiClient.get<EmailTemplateDocument>("/settings/email-template"),
        apiClient.get<WhatsAppStatusResponse>("/integrations/whatsapp/status"),
        apiClient.get<WhatsAppNotificationOut[]>("/integrations/whatsapp/notifications"),
        apiClient.get<AIStatusResponse>("/integrations/ai/status"),
      ]);
      setData(intRes.data);
      setGmailStatus(gmailRes.data);
      setResumes(resRes.data);
      setTemplate(tplRes.data);
      setWaStatus(waRes.data);
      setWaNotifications(waListRes.data);
      setAiStatus(aiRes.data);
      setAiProvider(aiRes.data.provider);
      setAiModel(aiRes.data.model);
      if (waRes.data.recipient_number) {
        setWaRecipient(waRes.data.recipient_number);
      }
      setWaEnabled(waRes.data.enabled);
      setWaNotifyUnmatched(waRes.data.notify_unmatched);
      if (resRes.data.default_resume_id) {
        setSelectedResumeId(resRes.data.default_resume_id);
      } else if (resRes.data.items.length > 0) {
        setSelectedResumeId(resRes.data.items[0].id);
      }
    } catch (err) {
      setError(extractApiErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  useEffect(() => {
    const gmailParam = searchParams.get("gmail");
    const reasonParam = searchParams.get("reason");
    if (gmailParam === "connected") {
      setOauthNotice("Gmail account connected successfully via Google OAuth 2.0.");
      setSearchParams({}, { replace: true });
    } else if (gmailParam === "error") {
      setError(`Gmail OAuth failed: ${reasonParam || "unknown error"}`);
      setSearchParams({}, { replace: true });
    }
  }, [searchParams, setSearchParams]);

  const handleConnectGmail = async () => {
    setError(null);
    try {
      const res = await apiClient.get<{ authorization_url: string }>("/integrations/gmail/auth-url");
      window.location.href = res.data.authorization_url;
    } catch (err) {
      setError(extractApiErrorMessage(err));
    }
  };

  const handleDisconnectGmail = async () => {
    if (!window.confirm("Disconnect your Gmail account and revoke OAuth access?")) return;
    setError(null);
    try {
      await apiClient.post("/integrations/gmail/disconnect");
      setOauthNotice("Gmail account disconnected.");
      await loadAll();
    } catch (err) {
      setError(extractApiErrorMessage(err));
    }
  };

  const handleSendTestEmail = async (e: React.FormEvent) => {
    e.preventDefault();
    setTestError(null);
    setTestResult(null);
    setSendingTest(true);
    try {
      const res = await apiClient.post<TestEmailResponse>("/integrations/gmail/test-email", {
        recipient_email: testRecipient.trim(),
        resume_id: selectedResumeId || null,
        approved: testApproved,
      });
      setTestResult(res.data);
      setTestApproved(false);
      await loadAll();
    } catch (err) {
      setTestError(extractApiErrorMessage(err));
    } finally {
      setSendingTest(false);
    }
  };

  const handleSaveWhatsApp = async (e: React.FormEvent) => {
    e.preventDefault();
    setWaError(null);
    setWaNotice(null);
    setWaSaving(true);
    try {
      await apiClient.put("/integrations/whatsapp/config", {
        recipient_number: waRecipient,
        enabled: waEnabled,
        notify_unmatched: waNotifyUnmatched,
      });
      setWaNotice("WhatsApp notification settings saved.");
      await loadAll();
    } catch (err) {
      setWaError(extractApiErrorMessage(err));
    } finally {
      setWaSaving(false);
    }
  };

  const handleDisconnectWhatsApp = async () => {
    if (!window.confirm("Disable WhatsApp reply notifications?")) return;
    setWaError(null);
    setWaNotice(null);
    try {
      await apiClient.post("/integrations/whatsapp/disconnect");
      setWaNotice("WhatsApp notifications disabled.");
      await loadAll();
    } catch (err) {
      setWaError(extractApiErrorMessage(err));
    }
  };

  const handleTestWhatsApp = async () => {
    setWaError(null);
    setWaNotice(null);
    setWaTesting(true);
    try {
      const res = await apiClient.post<WhatsAppNotificationOut>("/integrations/whatsapp/test");
      setWaNotice(
        `Test WhatsApp notification sent to ${res.data.recipient_number} (ID: ${res.data.whatsapp_message_id}).`
      );
      await loadAll();
    } catch (err) {
      setWaError(extractApiErrorMessage(err));
      await loadAll();
    } finally {
      setWaTesting(false);
    }
  };

  const handleRetryWhatsApp = async (n: WhatsAppNotificationOut) => {
    const needsConfirm = n.failure_kind === "permanent" || n.failure_kind === "ambiguous";
    if (
      needsConfirm &&
      !window.confirm(
        `This notification had a ${n.failure_kind} failure (${n.error_message}). Confirm retry?`
      )
    ) {
      return;
    }
    setWaError(null);
    try {
      await apiClient.post(`/integrations/whatsapp/notifications/${n.id}/retry`, {
        confirmed: true,
      });
      await loadAll();
    } catch (err) {
      setWaError(extractApiErrorMessage(err));
      await loadAll();
    }
  };

  const handleSaveAI = async (e: React.FormEvent) => {
    e.preventDefault();
    setAiSaving(true);
    setAiNotice(null);
    setError(null);
    try {
      await apiClient.put("/integrations/ai/config", {
        provider: aiProvider,
        model: aiModel,
      });
      setAiNotice("AI provider settings updated.");
      await loadAll();
    } catch (err) {
      setError(extractApiErrorMessage(err));
    } finally {
      setAiSaving(false);
    }
  };

  const selectedResume = resumes?.items.find((r) => r.id === selectedResumeId);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Integrations & Settings"
        description="Manage Gmail OAuth 2.0 connection, send a real test email, and monitor integration health."
      />

      <Card className="border-indigo-100 bg-indigo-50/40">
        <CardContent className="flex items-center gap-3 p-4 text-sm text-indigo-900">
          <ShieldCheck className="h-5 w-5 shrink-0 text-indigo-600" />
          <span>
            OAuth refresh tokens are encrypted at rest on the backend and never exposed to the browser.
          </span>
        </CardContent>
      </Card>

      {oauthNotice && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">
          {oauthNotice}
        </div>
      )}

      {error && (
        <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          {error}
        </div>
      )}

      {/* Gmail OAuth Integration Section */}
      <Card>
        <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <div className="flex items-center gap-2">
              <Mail className="h-5 w-5 text-indigo-600" />
              <CardTitle>Gmail OAuth 2.0 Integration</CardTitle>
              <Badge variant={gmailStatus?.connected ? "success" : "default"}>
                {gmailStatus?.connected ? "Connected" : "Not Connected"}
              </Badge>
            </div>
            <CardDescription className="mt-1">
              Connect your personal Gmail account using Google OAuth 2.0 (minimum scopes: gmail.send &amp; gmail.readonly).
            </CardDescription>
          </div>
          <div className="flex items-center gap-2">
            {gmailStatus?.connected ? (
              <>
                {gmailStatus.reauth_required && (
                  <Button onClick={() => void handleConnectGmail()}>
                    <ExternalLink className="h-4 w-4" />
                    Reauthorize Gmail
                  </Button>
                )}
                <Button variant="outline" onClick={() => void handleDisconnectGmail()}>
                  <Unplug className="h-4 w-4" />
                  Disconnect Gmail
                </Button>
              </>
            ) : (
              <Button
                onClick={() => void handleConnectGmail()}
                disabled={!gmailStatus?.configured}
              >
                <ExternalLink className="h-4 w-4" />
                Connect Gmail
              </Button>
            )}
          </div>
        </CardHeader>
        <CardContent className="space-y-4">
          {gmailStatus?.connected && gmailStatus.reauth_required && (
            <div className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">
              <strong>Reauthorization Required:</strong> Your current Gmail connection does not include{" "}
              <code>gmail.readonly</code> permission for reply monitoring. Click{" "}
              <strong>Reauthorize Gmail</strong> above to grant read-only inbox sync access.
            </div>
          )}
          <div className="grid gap-3 sm:grid-cols-3 text-xs">
            <div className="rounded-lg border border-slate-200 p-3">
              <p className="text-slate-500">Connected Gmail Address</p>
              <p className="mt-1 font-semibold text-slate-900">
                {gmailStatus?.email || "Not connected"}
              </p>
            </div>
            <div className="rounded-lg border border-slate-200 p-3">
              <p className="text-slate-500">Last Successful Connection</p>
              <p className="mt-1 font-semibold text-slate-900">
                {gmailStatus?.connected_at
                  ? new Date(gmailStatus.connected_at).toLocaleString()
                  : "—"}
              </p>
            </div>
            <div className="rounded-lg border border-slate-200 p-3">
              <p className="text-slate-500">Last Test Email Status</p>
              <p className="mt-1 font-semibold text-slate-900">
                {gmailStatus?.last_test_email_status
                  ? `${gmailStatus.last_test_email_status.toUpperCase()} (${
                      gmailStatus.last_test_email_at
                        ? new Date(gmailStatus.last_test_email_at).toLocaleString()
                        : ""
                    })`
                  : "No test email sent yet"}
              </p>
              {gmailStatus?.last_test_email_error && (
                <p className="mt-1 text-red-600">{gmailStatus.last_test_email_error}</p>
              )}
            </div>
          </div>

          {!gmailStatus?.configured && (
            <div className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">
              Set <code>GOOGLE_CLIENT_ID</code>, <code>GOOGLE_CLIENT_SECRET</code>, and{" "}
              <code>GOOGLE_REDIRECT_URI</code> in <code>backend/.env</code> to enable Connect Gmail.
            </div>
          )}

          {/* Test Email Workflow */}
          {gmailStatus?.connected && (
            <form
              onSubmit={handleSendTestEmail}
              className="mt-4 space-y-4 rounded-xl border border-slate-200 bg-slate-50/70 p-4"
            >
              <div>
                <h4 className="text-sm font-semibold text-slate-900">
                  Send Real Test Email (With PDF Attachment)
                </h4>
                <p className="text-xs text-slate-500">
                  Review the exact immutable subject, body, and selected PDF resume before explicitly approving.
                </p>
              </div>

              <div className="grid gap-3 sm:grid-cols-2">
                <div>
                  <label className="mb-1 block text-xs font-medium text-slate-700">
                    Test Recipient Email
                  </label>
                  <Input
                    type="email"
                    required
                    value={testRecipient}
                    onChange={(e) => setTestRecipient(e.target.value)}
                    placeholder="your-test-inbox@gmail.com"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium text-slate-700">
                    Resume PDF Attachment
                  </label>
                  <select
                    value={selectedResumeId}
                    onChange={(e) => setSelectedResumeId(e.target.value)}
                    className="h-9 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900"
                  >
                    {resumes?.items.map((r) => (
                      <option key={r.id} value={r.id}>
                        {r.filename} {r.is_default ? "(Default)" : ""}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              {template && (
                <div className="rounded-lg border border-slate-200 bg-white p-3 text-xs space-y-1.5">
                  <p>
                    <strong>Subject:</strong> {template.subject}
                  </p>
                  <p>
                    <strong>Attachment:</strong> {selectedResume?.filename || "No resume uploaded"}
                  </p>
                  <pre className="mt-2 max-h-32 overflow-y-auto whitespace-pre-wrap font-sans text-slate-600 border-t border-slate-100 pt-2">
                    {template.body}
                  </pre>
                </div>
              )}

              <label className="flex items-center gap-2 text-xs font-medium text-slate-800">
                <input
                  type="checkbox"
                  checked={testApproved}
                  onChange={(e) => setTestApproved(e.target.checked)}
                />
                I have reviewed the recipient, immutable email content, and PDF attachment, and explicitly approve sending this test email.
              </label>

              {testError && (
                <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">
                  {testError}
                </div>
              )}

              {testResult && (
                <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-800">
                  Test email sent to <strong>{testResult.recipient_email}</strong> with{" "}
                  <strong>{testResult.resume_filename}</strong> (Gmail Message ID:{" "}
                  <code>{testResult.gmail_message_id}</code>).
                </div>
              )}

              <Button
                type="submit"
                disabled={sendingTest || !testApproved || !selectedResumeId || !testRecipient}
              >
                <Send className="h-4 w-4" />
                {sendingTest ? "Sending via Gmail API..." : "Send Approved Test Email"}
              </Button>
            </form>
          )}
        </CardContent>
      </Card>

      {/* WhatsApp Cloud API Integration & Notification History */}
      <Card>
        <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <div className="flex items-center gap-2">
              <MessageCircle className="h-5 w-5 text-emerald-600" />
              <CardTitle>Meta WhatsApp Cloud API Notifications</CardTitle>
              <Badge variant={waStatus?.enabled ? "success" : "default"}>
                {waStatus?.enabled ? "Active" : "Disabled"}
              </Badge>
            </div>
            <CardDescription className="mt-1">
              Sends alerts ONLY to your own WhatsApp number when genuine recruiter replies arrive. Never messages recruiters.
            </CardDescription>
          </div>
          <div className="flex items-center gap-2">
            {waStatus?.enabled && (
              <Button variant="outline" onClick={() => void handleDisconnectWhatsApp()}>
                Disable Alerts
              </Button>
            )}
            <Button
              variant="outline"
              disabled={waTesting || !waStatus?.enabled}
              onClick={() => void handleTestWhatsApp()}
            >
              <BellRing className="h-4 w-4" />
              {waTesting ? "Sending..." : "Send Test WhatsApp Notification"}
            </Button>
          </div>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-4 text-xs">
            <div className="rounded-lg border border-slate-200 p-3">
              <p className="text-slate-500">Business Phone Number ID</p>
              <p className="mt-1 font-semibold text-slate-900">
                {waStatus?.business_phone_number_id || "Not configured in .env"}
              </p>
            </div>
            <div className="rounded-lg border border-slate-200 p-3">
              <p className="text-slate-500">Owner Recipient Number</p>
              <p className="mt-1 font-semibold text-slate-900">
                {waStatus?.recipient_number || "Not set"}
              </p>
            </div>
            <div className="rounded-lg border border-slate-200 p-3">
              <p className="text-slate-500">Last Successful Alert</p>
              <p className="mt-1 font-semibold text-slate-900">
                {waStatus?.last_success_at
                  ? new Date(waStatus.last_success_at).toLocaleString()
                  : "—"}
              </p>
            </div>
            <div className="rounded-lg border border-slate-200 p-3">
              <p className="text-slate-500">Last Failure</p>
              <p className="mt-1 font-semibold text-slate-900">
                {waStatus?.last_failure_at
                  ? new Date(waStatus.last_failure_at).toLocaleString()
                  : "None"}
              </p>
              {waStatus?.last_failure_error && (
                <p className="mt-1 text-red-600">{waStatus.last_failure_error}</p>
              )}
            </div>
          </div>

          {waNotice && (
            <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-800">
              {waNotice}
            </div>
          )}
          {waError && (
            <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">
              {waError}
            </div>
          )}

          <form
            onSubmit={handleSaveWhatsApp}
            className="grid gap-3 rounded-xl border border-slate-200 bg-slate-50/70 p-4 sm:grid-cols-3 sm:items-end"
          >
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">
                Your WhatsApp Number (E.164)
              </label>
              <Input
                value={waRecipient}
                onChange={(e) => setWaRecipient(e.target.value)}
                placeholder="+917093760819"
                required
              />
            </div>
            <div className="space-y-1.5 text-xs text-slate-700">
              <label className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={waEnabled}
                  onChange={(e) => setWaEnabled(e.target.checked)}
                />
                Enable WhatsApp reply alerts (Opt-in)
              </label>
              <label className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={waNotifyUnmatched}
                  onChange={(e) => setWaNotifyUnmatched(e.target.checked)}
                />
                Also alert on unmatched inbox messages
              </label>
            </div>
            <div>
              <Button type="submit" disabled={waSaving}>
                {waSaving ? "Saving..." : "Save WhatsApp Settings"}
              </Button>
            </div>
          </form>

          {/* Notification History */}
          <div>
            <h4 className="mb-2 text-sm font-semibold text-slate-900">
              WhatsApp Notification History
            </h4>
            {waNotifications.length === 0 ? (
              <p className="text-xs text-slate-500">No WhatsApp notifications sent yet.</p>
            ) : (
              <div className="max-h-64 overflow-auto rounded-lg border border-slate-200">
                <table className="w-full text-left text-xs">
                  <thead className="bg-slate-50 text-slate-600">
                    <tr>
                      <th className="px-3 py-2">Company / Recruiter</th>
                      <th className="px-3 py-2">Preview</th>
                      <th className="px-3 py-2">Status</th>
                      <th className="px-3 py-2">Created</th>
                      <th className="px-3 py-2 text-right">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {waNotifications.map((n) => (
                      <tr key={n.id}>
                        <td className="px-3 py-2">
                          <div className="font-medium text-slate-900">{n.company_name}</div>
                          <div className="text-slate-500">{n.recruiter_email}</div>
                        </td>
                        <td className="px-3 py-2 text-slate-600 max-w-xs truncate">
                          {n.preview_text}
                        </td>
                        <td className="px-3 py-2">
                          <Badge
                            variant={
                              n.status === "delivered" || n.status === "read" || n.status === "sent"
                                ? "success"
                                : n.status === "failed"
                                ? "danger"
                                : "outline"
                            }
                          >
                            {n.status}
                          </Badge>
                          {n.retry_count > 0 && (
                            <span className="ml-1 text-[11px] text-slate-400">
                              (retries: {n.retry_count})
                            </span>
                          )}
                          {n.error_message && (
                            <p className="mt-0.5 text-[11px] text-red-600">{n.error_message}</p>
                          )}
                        </td>
                        <td className="px-3 py-2 text-slate-500">
                          {new Date(n.created_at).toLocaleString()}
                        </td>
                        <td className="px-3 py-2 text-right">
                          {n.status === "failed" && !n.whatsapp_message_id && (
                            <Button
                              size="sm"
                              variant="outline"
                              onClick={() => void handleRetryWhatsApp(n)}
                            >
                              <RotateCcw className="h-3 w-3" />
                              Retry
                            </Button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </CardContent>
      </Card>

      {/* AI Provider Settings */}
      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <Sparkles className="h-5 w-5 text-indigo-600" />
            <CardTitle>AI Reply Intelligence (Optional)</CardTitle>
            <Badge variant={aiStatus?.enabled ? "success" : "outline"}>
              {aiStatus?.enabled ? `Active: ${aiStatus.provider}` : "Disabled"}
            </Badge>
          </div>
          <CardDescription>
            Optional, provider-independent reply summarization &amp; classification. AI never modifies or sends outgoing emails.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          {aiNotice && (
            <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-800">
              {aiNotice}
            </div>
          )}
          <form
            onSubmit={handleSaveAI}
            className="grid gap-3 rounded-xl border border-slate-200 bg-slate-50/70 p-4 sm:grid-cols-3 sm:items-end"
          >
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">AI Provider</label>
              <select
                value={aiProvider}
                onChange={(e) => setAiProvider(e.target.value as AIStatusResponse["provider"])}
                className="h-9 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900"
              >
                <option value="none">none (Disabled)</option>
                <option value="groq">groq (Free Tier)</option>
                <option value="gemini">gemini (Free Tier)</option>
                <option value="openai_compatible">openai_compatible</option>
              </select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">
                Model Override (Optional)
              </label>
              <Input
                value={aiModel}
                onChange={(e) => setAiModel(e.target.value)}
                placeholder="e.g., llama-3.1-8b-instant or gemini-2.0-flash"
              />
            </div>
            <div>
              <Button type="submit" disabled={aiSaving}>
                {aiSaving ? "Saving..." : "Save AI Provider"}
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>

      {/* All Integrations Status */}
      {loading ? (
        <p className="text-sm text-slate-500">Loading integration status...</p>
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {data?.items.map((item) => (
            <Card key={item.key}>
              <CardHeader className="flex flex-row items-start justify-between space-y-0">
                <div>
                  <CardTitle>{item.name}</CardTitle>
                  <CardDescription className="mt-1">{item.details}</CardDescription>
                </div>
                <Badge variant="outline">{item.phase}</Badge>
              </CardHeader>
              <CardContent className="flex items-center gap-2 pt-0">
                {item.connected ? (
                  <Badge variant="success">
                    <CheckCircle2 className="mr-1 h-3 w-3" />
                    Connected
                  </Badge>
                ) : (
                  <Badge variant="default">
                    <CircleDashed className="mr-1 h-3 w-3" />
                    Not Connected
                  </Badge>
                )}
                <Badge variant={item.configured ? "success" : "warning"}>
                  {item.configured ? "Configured" : "Not Configured"}
                </Badge>
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
