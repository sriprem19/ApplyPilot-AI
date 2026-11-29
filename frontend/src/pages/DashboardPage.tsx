import { useEffect, useState } from "react";
import {
  Building2,
  Users,
  Send,
  AlertTriangle,
  MessageSquareReply,
  CalendarCheck,
  Percent,
  Activity,
} from "lucide-react";
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
} from "recharts";
import { apiClient, extractApiErrorMessage } from "@/lib/api";
import type { DashboardSummary } from "@/types/api";
import { PageHeader } from "@/components/common/PageHeader";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

export function DashboardPage() {
  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    async function load() {
      setLoading(true);
      setError(null);
      try {
        const res = await apiClient.get<DashboardSummary>("/dashboard/summary");
        if (active) setSummary(res.data);
      } catch (err) {
        if (active) setError(extractApiErrorMessage(err));
      } finally {
        if (active) setLoading(false);
      }
    }
    void load();
    return () => {
      active = false;
    };
  }, []);

  const stats = [
    { label: "Imported Companies", value: summary?.total_companies ?? 0, icon: Building2 },
    { label: "Valid Contacts", value: summary?.total_contacts ?? 0, icon: Users },
    { label: "Uploaded Resumes", value: summary?.uploaded_resumes ?? 0, icon: Activity },
    { label: "Prepared Campaigns", value: summary?.total_campaigns ?? 0, icon: Send },
    { label: "Emails Sent", value: summary?.emails_sent ?? 0, icon: Send },
    { label: "Failed Emails", value: summary?.failed_emails ?? 0, icon: AlertTriangle },
    { label: "Replies Received", value: summary?.replies_received ?? 0, icon: MessageSquareReply },
    { label: "Unread Replies", value: summary?.unread_replies ?? 0, icon: MessageSquareReply },
    { label: "Matched Conversations", value: summary?.matched_conversations ?? 0, icon: Activity },
    { label: "Unmatched Messages", value: summary?.unmatched_messages ?? 0, icon: AlertTriangle },
    { label: "Interviews", value: summary?.interviews ?? 0, icon: CalendarCheck },
    {
      label: "Response Rate",
      value: `${summary?.response_rate ?? 0}%`,
      icon: Percent,
    },
  ];

  const hasApplications =
    (summary?.status_breakdown ?? []).some((item) => item.count > 0);

  return (
    <div>
      <PageHeader
        title="Dashboard"
        description="Live overview of your Hyderabad IT internship outreach and application pipeline."
      />

      {error && (
        <div className="mb-6 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          {error}
        </div>
      )}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {stats.map((stat) => (
          <Card key={stat.label}>
            <CardContent className="flex items-center justify-between p-5">
              <div>
                <p className="text-xs font-medium text-slate-500">{stat.label}</p>
                <p className="mt-1 text-2xl font-bold text-slate-900">
                  {loading ? "—" : stat.value}
                </p>
              </div>
              <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-slate-100 text-slate-600">
                <stat.icon className="h-5 w-5" />
              </div>
            </CardContent>
          </Card>
        ))}
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle>Application Status Breakdown</CardTitle>
            <CardDescription>
              Counts across all application stages (tracked separately from email delivery).
            </CardDescription>
          </CardHeader>
          <CardContent className="h-72">
            {loading ? (
              <div className="flex h-full items-center justify-center text-sm text-slate-400">
                Loading chart...
              </div>
            ) : !hasApplications ? (
              <div className="flex h-full flex-col items-center justify-center rounded-lg border border-dashed border-slate-200 bg-slate-50/50 text-center px-4">
                <p className="text-sm font-medium text-slate-700">No applications tracked yet</p>
                <p className="mt-1 text-xs text-slate-500">
                  Import companies in Phase 2 and approve campaigns in Phase 5 to populate this chart.
                </p>
              </div>
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={summary?.status_breakdown ?? []}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="status" tick={{ fontSize: 11 }} />
                  <YAxis allowDecimals={false} tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Bar dataKey="count" fill="#4f46e5" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Recent Activity</CardTitle>
            <CardDescription>Latest approvals, sends, and reply events.</CardDescription>
          </CardHeader>
          <CardContent>
            {loading ? (
              <p className="text-sm text-slate-400">Loading activity...</p>
            ) : (summary?.recent_activity.length ?? 0) === 0 ? (
              <div className="flex flex-col items-center justify-center rounded-lg border border-dashed border-slate-200 py-10 text-center px-4">
                <Activity className="mb-2 h-6 w-6 text-slate-400" />
                <p className="text-sm font-medium text-slate-700">No recent activity</p>
                <p className="mt-1 text-xs text-slate-500">
                  Actions will appear here once you import contacts or send approved emails.
                </p>
              </div>
            ) : (
              <ul className="space-y-3">
                {summary?.recent_activity.map((item) => (
                  <li key={item.id} className="border-b border-slate-100 pb-2.5 last:border-0">
                    <p className="text-sm font-medium text-slate-900">{item.title}</p>
                    <p className="text-xs text-slate-500">{item.description}</p>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
