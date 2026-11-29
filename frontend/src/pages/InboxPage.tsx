import { useCallback, useEffect, useState } from "react";
import {
  Check,
  ExternalLink,
  Inbox,
  MailOpen,
  RefreshCw,
  Search,
  Sparkles,
} from "lucide-react";
import { apiClient, extractApiErrorMessage } from "@/lib/api";
import type {
  AIStatusResponse,
  InboxListResponse,
  IncomingMessageOut,
  SyncInboxResponse,
} from "@/types/api";
import { PageHeader } from "@/components/common/PageHeader";
import { EmptyState } from "@/components/common/EmptyState";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";

type FilterMode = "all" | "matched" | "unmatched" | "unread";

export function InboxPage() {
  const [data, setData] = useState<InboxListResponse | null>(null);
  const [selected, setSelected] = useState<IncomingMessageOut | null>(null);
  const [search, setSearch] = useState("");
  const [filterMode, setFilterMode] = useState<FilterMode>("all");
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [analyzing, setAnalyzing] = useState(false);
  const [applyingStatus, setApplyingStatus] = useState(false);
  const [aiStatus, setAiStatus] = useState<AIStatusResponse | null>(null);
  const [syncSummary, setSyncSummary] = useState<SyncInboxResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadInbox = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [res, aiRes] = await Promise.all([
        apiClient.get<InboxListResponse>("/inbox", {
          params: {
            q: search || undefined,
            filter: filterMode,
          },
        }),
        apiClient.get<AIStatusResponse>("/integrations/ai/status"),
      ]);
      setData(res.data);
      setAiStatus(aiRes.data);
      setSelected((prev) => {
        if (!prev) return res.data.items[0] ?? null;
        return res.data.items.find((item) => item.id === prev.id) ?? res.data.items[0] ?? null;
      });
    } catch (err) {
      setError(extractApiErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [search, filterMode]);

  useEffect(() => {
    const timer = setTimeout(() => {
      void loadInbox();
    }, 200);
    return () => clearTimeout(timer);
  }, [loadInbox]);

  const handleSyncNow = async () => {
    setSyncing(true);
    setError(null);
    setSyncSummary(null);
    try {
      const res = await apiClient.post<SyncInboxResponse>("/inbox/sync");
      setSyncSummary(res.data);
      await loadInbox();
    } catch (err) {
      setError(extractApiErrorMessage(err));
    } finally {
      setSyncing(false);
    }
  };

  const handleMarkRead = async (msg: IncomingMessageOut) => {
    setError(null);
    try {
      const res = await apiClient.post<IncomingMessageOut>(`/inbox/${msg.id}/read`);
      setSelected(res.data);
      await loadInbox();
    } catch (err) {
      setError(extractApiErrorMessage(err));
    }
  };

  const handleAnalyze = async (msg: IncomingMessageOut) => {
    setError(null);
    setAnalyzing(true);
    try {
      const res = await apiClient.post<IncomingMessageOut>(`/inbox/${msg.id}/analyze`);
      setSelected(res.data);
      await loadInbox();
    } catch (err) {
      setError(extractApiErrorMessage(err));
    } finally {
      setAnalyzing(false);
    }
  };

  const handleApplySuggestedStatus = async (msg: IncomingMessageOut, newStatus: string) => {
    if (
      !window.confirm(
        `Update application status for ${msg.company_name || msg.sender_email} to '${newStatus}'?`
      )
    ) {
      return;
    }
    setError(null);
    setApplyingStatus(true);
    try {
      const res = await apiClient.post<IncomingMessageOut>(`/inbox/${msg.id}/apply-status`, {
        status: newStatus,
        confirmed: true,
      });
      setSelected(res.data);
      await loadInbox();
    } catch (err) {
      setError(extractApiErrorMessage(err));
    } finally {
      setApplyingStatus(false);
    }
  };

  const filterTabs: { key: FilterMode; label: string; count?: number }[] = [
    { key: "all", label: "All", count: data?.total_count },
    { key: "matched", label: "Matched", count: data?.matched_count },
    { key: "unmatched", label: "Unmatched", count: data?.unmatched_count },
    { key: "unread", label: "Unread", count: data?.unread_count },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Recruiter Inbox"
        description="Synchronize Gmail replies, review matched company conversations, and inspect unmatched incoming messages."
        actions={
          <Button onClick={() => void handleSyncNow()} disabled={syncing}>
            <RefreshCw className={cn("h-4 w-4", syncing && "animate-spin")} />
            {syncing ? "Syncing Gmail..." : "Sync Now"}
          </Button>
        }
      />

      {error && (
        <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          {error}
        </div>
      )}

      {syncSummary && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs text-emerald-800">
          Sync complete ({syncSummary.mode}): scanned <strong>{syncSummary.messages_scanned}</strong>, ingested{" "}
          <strong>{syncSummary.new_messages_ingested}</strong> new (
          <strong>{syncSummary.matched_replies}</strong> matched,{" "}
          <strong>{syncSummary.unmatched_messages}</strong> unmatched).
        </div>
      )}

      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="relative flex-1 max-w-md">
          <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
          <Input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search company, recruiter email, subject..."
            className="pl-9"
          />
        </div>
        <div className="flex flex-wrap gap-1.5">
          {filterTabs.map((tab) => (
            <Button
              key={tab.key}
              variant={filterMode === tab.key ? "default" : "outline"}
              size="sm"
              onClick={() => setFilterMode(tab.key)}
            >
              {tab.label}
              {tab.count !== undefined ? ` (${tab.count})` : ""}
            </Button>
          ))}
        </div>
      </div>

      {loading ? (
        <Card>
          <CardContent className="py-12 text-center text-sm text-slate-500">
            Loading Recruiter Inbox...
          </CardContent>
        </Card>
      ) : !data || data.items.length === 0 ? (
        <EmptyState
          icon={Inbox}
          title="No synchronized messages found"
          description="Click 'Sync Now' to fetch incoming replies from your connected Gmail account (requires gmail.readonly permission)."
          action={
            <Button onClick={() => void handleSyncNow()} disabled={syncing}>
              <RefreshCw className="h-4 w-4" />
              Sync Gmail Now
            </Button>
          }
        />
      ) : (
        <div className="grid gap-6 lg:grid-cols-5">
          {/* Message List */}
          <Card className="lg:col-span-2">
            <CardContent className="p-0 divide-y divide-slate-100 max-h-[650px] overflow-y-auto">
              {data.items.map((msg) => (
                <button
                  key={msg.id}
                  onClick={() => setSelected(msg)}
                  className={cn(
                    "w-full text-left p-4 transition-colors hover:bg-slate-50 cursor-pointer",
                    selected?.id === msg.id && "bg-indigo-50/70"
                  )}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="truncate text-xs font-semibold text-slate-900">
                      {msg.company_name || msg.sender_email}
                    </span>
                    <div className="flex items-center gap-1.5 shrink-0">
                      {!msg.is_read && (
                        <span className="h-2 w-2 rounded-full bg-indigo-600" title="Unread" />
                      )}
                      <Badge variant={msg.matched ? "success" : "warning"}>
                        {msg.matched ? "Matched" : "Unmatched"}
                      </Badge>
                    </div>
                  </div>
                  <p className="mt-0.5 truncate text-xs text-slate-500">{msg.sender_email}</p>
                  <p className="mt-1 truncate text-sm font-medium text-slate-800">{msg.subject}</p>
                  <p className="mt-1 line-clamp-2 text-xs text-slate-500">{msg.snippet}</p>
                  <p className="mt-1.5 text-[11px] text-slate-400">
                    {new Date(msg.received_at).toLocaleString()}
                  </p>
                </button>
              ))}
            </CardContent>
          </Card>

          {/* Conversation Detail */}
          <Card className="lg:col-span-3">
            {selected ? (
              <>
                <CardHeader className="border-b border-slate-100">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <CardTitle>{selected.subject}</CardTitle>
                        <Badge variant={selected.is_read ? "outline" : "default"}>
                          {selected.is_read ? "Read" : "Unread"}
                        </Badge>
                      </div>
                      <CardDescription className="mt-1">
                        From: <strong>{selected.sender_email}</strong>
                        {selected.company_name ? ` • Company: ${selected.company_name}` : ""}
                        {selected.match_reason ? ` • Matched via ${selected.match_reason}` : ""}
                      </CardDescription>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      {!selected.is_read && (
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => void handleMarkRead(selected)}
                        >
                          <Check className="h-3.5 w-3.5" />
                          Mark as Read
                        </Button>
                      )}
                      <a
                        href={selected.gmail_url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 text-xs font-medium text-slate-700 hover:bg-slate-50"
                      >
                        <ExternalLink className="h-3.5 w-3.5" />
                        Open in Gmail
                      </a>
                    </div>
                  </div>
                </CardHeader>
                <CardContent className="space-y-4 pt-4">
                  {selected.application_context && (
                    <div className="rounded-lg border border-indigo-100 bg-indigo-50/50 p-3 text-xs text-indigo-950 space-y-1">
                      <div className="flex items-center justify-between">
                        <span className="font-semibold">Matched Application Context</span>
                        {selected.application_context.application_status && (
                          <Badge variant="success">
                            Status: {selected.application_context.application_status}
                          </Badge>
                        )}
                      </div>
                      <p>
                        Original Sent:{" "}
                        {selected.application_context.sent_at
                          ? new Date(selected.application_context.sent_at).toLocaleString()
                          : "—"}
                        {" • "}Reply Received:{" "}
                        {new Date(selected.received_at).toLocaleString()}
                      </p>
                    </div>
                  )}

                  <div className="rounded-lg border border-slate-200 bg-slate-50 p-4">
                    <div className="mb-2 flex items-center gap-1.5 text-xs font-medium text-slate-500">
                      <MailOpen className="h-3.5 w-3.5" />
                      Sanitized Message Body (Plain Text)
                    </div>
                    <pre className="whitespace-pre-wrap font-sans text-sm leading-relaxed text-slate-800">
                      {selected.body_text}
                    </pre>
                  </div>

                  {/* AI Analysis Panel */}
                  <div className="rounded-xl border border-slate-200 bg-white p-4 space-y-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <Sparkles className="h-4 w-4 text-indigo-600" />
                        <h4 className="text-sm font-semibold text-slate-900">
                          AI Reply Intelligence
                        </h4>
                      </div>
                      {aiStatus?.enabled && (
                        <Button
                          variant="outline"
                          size="sm"
                          disabled={analyzing}
                          onClick={() => void handleAnalyze(selected)}
                        >
                          <RefreshCw className={cn("h-3.5 w-3.5", analyzing && "animate-spin")} />
                          {analyzing
                            ? "Analyzing..."
                            : selected.ai_analysis
                            ? "Regenerate Analysis"
                            : "Analyze Reply"}
                        </Button>
                      )}
                    </div>

                    {!aiStatus?.enabled ? (
                      <p className="text-xs text-slate-500">
                        AI analysis is currently disabled. Configure a free AI provider (Groq or Gemini) in Settings to enable optional reply summaries and classifications.
                      </p>
                    ) : !selected.ai_analysis ? (
                      <p className="text-xs text-slate-500">
                        No AI analysis generated yet for this message. Click <strong>Analyze Reply</strong> above.
                      </p>
                    ) : (
                      <div className="space-y-3 text-xs">
                        <div className="flex flex-wrap gap-2">
                          <Badge variant="default">{selected.ai_analysis.classification}</Badge>
                          <Badge variant="outline">Sentiment: {selected.ai_analysis.sentiment}</Badge>
                          <Badge
                            variant={
                              selected.ai_analysis.priority === "high"
                                ? "danger"
                                : selected.ai_analysis.priority === "medium"
                                ? "warning"
                                : "outline"
                            }
                          >
                            Priority: {selected.ai_analysis.priority}
                          </Badge>
                          <Badge variant="outline">
                            Confidence: {Math.round(selected.ai_analysis.confidence_score * 100)}%
                          </Badge>
                        </div>

                        <p className="text-sm text-slate-800">{selected.ai_analysis.summary}</p>

                        <div className="grid gap-2 sm:grid-cols-2">
                          <div className="rounded-lg bg-slate-50 p-2.5">
                            <p className="font-semibold text-slate-700">Required Action</p>
                            <p className="mt-0.5 text-slate-600">
                              {selected.ai_analysis.required_action}
                            </p>
                          </div>
                          <div className="rounded-lg bg-slate-50 p-2.5">
                            <p className="font-semibold text-slate-700">Suggested Follow-up</p>
                            <p className="mt-0.5 text-slate-600">
                              {selected.ai_analysis.suggested_follow_up}
                            </p>
                          </div>
                        </div>

                        {selected.ai_analysis.important_dates.length > 0 && (
                          <div>
                            <span className="font-semibold text-slate-700">Important Dates: </span>
                            <span className="text-slate-600">
                              {selected.ai_analysis.important_dates.join(", ")}
                            </span>
                          </div>
                        )}

                        {selected.matched &&
                          selected.ai_analysis.suggested_application_status &&
                          selected.application_context?.application_status !==
                            selected.ai_analysis.suggested_application_status && (
                            <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-indigo-100 bg-indigo-50/50 p-2.5">
                              <span className="text-indigo-900">
                                AI suggests updating status to{" "}
                                <strong>{selected.ai_analysis.suggested_application_status}</strong>{" "}
                                (requires your confirmation).
                              </span>
                              <Button
                                size="sm"
                                disabled={applyingStatus}
                                onClick={() =>
                                  void handleApplySuggestedStatus(
                                    selected,
                                    selected.ai_analysis!.suggested_application_status!
                                  )
                                }
                              >
                                Confirm &amp; Update Status
                              </Button>
                            </div>
                          )}
                      </div>
                    )}
                  </div>
                </CardContent>
              </>
            ) : (
              <CardContent className="py-16 text-center text-sm text-slate-400">
                Select a message to view conversation details.
              </CardContent>
            )}
          </Card>
        </div>
      )}
    </div>
  );
}
