import { useCallback, useEffect, useState } from "react";
import { KanbanSquare, Search } from "lucide-react";
import { apiClient, extractApiErrorMessage } from "@/lib/api";
import { PageHeader } from "@/components/common/PageHeader";
import { EmptyState } from "@/components/common/EmptyState";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";

const APPLICATION_STATUSES = [
  "Not Applied",
  "Approved",
  "Sent",
  "Replied",
  "Interested",
  "Interview",
  "Rejected",
  "Follow-up",
  "Closed",
];

interface ApplicationItem {
  id: string;
  company_id: string;
  company_name: string;
  contact_id: string;
  contact_email: string;
  status: string;
  delivery_status: string | null;
  notes: string | null;
  sent_at: string | null;
  received_at: string | null;
  last_status_change_at: string | null;
}

export function ApplicationsPage() {
  const [items, setItems] = useState<ApplicationItem[]>([]);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadApplications = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await apiClient.get<ApplicationItem[]>("/applications", {
        params: {
          q: search || undefined,
          status: statusFilter || undefined,
        },
      });
      setItems(res.data);
    } catch (err) {
      setError(extractApiErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [search, statusFilter]);

  useEffect(() => {
    const timer = setTimeout(() => {
      void loadApplications();
    }, 200);
    return () => clearTimeout(timer);
  }, [loadApplications]);

  const handleStatusChange = async (appId: string, newStatus: string) => {
    setError(null);
    try {
      await apiClient.patch(`/applications/${appId}`, { status: newStatus });
      await loadApplications();
    } catch (err) {
      setError(extractApiErrorMessage(err));
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Application Tracker"
        description="Track internship application progress independently from email delivery status."
      />

      {error && (
        <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          {error}
        </div>
      )}

      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="relative flex-1 max-w-sm">
          <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
          <Input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search company or contact email..."
            className="pl-9"
          />
        </div>
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="h-9 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900"
        >
          <option value="">All Statuses</option>
          {APPLICATION_STATUSES.map((st) => (
            <option key={st} value={st}>
              {st}
            </option>
          ))}
        </select>
      </div>

      {loading ? (
        <Card>
          <CardContent className="py-12 text-center text-sm text-slate-500">
            Loading applications...
          </CardContent>
        </Card>
      ) : items.length === 0 ? (
        <EmptyState
          icon={KanbanSquare}
          title="No internship applications tracked yet"
          description="Import companies on the Companies page to initialize your application tracker."
        />
      ) : (
        <Card>
          <CardContent className="p-0 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 text-slate-600 border-b border-slate-200">
                <tr>
                  <th className="px-4 py-3">Company</th>
                  <th className="px-4 py-3">Contact Email</th>
                  <th className="px-4 py-3">Email Delivery</th>
                  <th className="px-4 py-3">Sent At</th>
                  <th className="px-4 py-3">Reply Received</th>
                  <th className="px-4 py-3">Application Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {items.map((item) => (
                  <tr key={item.id} className="hover:bg-slate-50/60">
                    <td className="px-4 py-3 font-semibold text-slate-900">{item.company_name}</td>
                    <td className="px-4 py-3 text-slate-700">{item.contact_email}</td>
                    <td className="px-4 py-3">
                      <Badge variant={item.delivery_status === "sent" ? "success" : "outline"}>
                        {item.delivery_status || "not_queued"}
                      </Badge>
                    </td>
                    <td className="px-4 py-3 text-slate-500">
                      {item.sent_at ? new Date(item.sent_at).toLocaleString() : "—"}
                    </td>
                    <td className="px-4 py-3 text-slate-500">
                      {item.received_at ? new Date(item.received_at).toLocaleString() : "—"}
                    </td>
                    <td className="px-4 py-3">
                      <select
                        value={item.status}
                        onChange={(e) => void handleStatusChange(item.id, e.target.value)}
                        className="h-8 rounded-md border border-slate-200 bg-white px-2 text-xs font-medium text-slate-900"
                      >
                        {APPLICATION_STATUSES.map((st) => (
                          <option key={st} value={st}>
                            {st}
                          </option>
                        ))}
                      </select>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
