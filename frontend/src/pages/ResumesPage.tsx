import React, { useCallback, useEffect, useState } from "react";
import {
  CheckCircle2,
  Download,
  Eye,
  FileText,
  Star,
  Trash2,
  Upload,
  X,
} from "lucide-react";
import { apiClient, extractApiErrorMessage } from "@/lib/api";
import type { ResumeListResponse, ResumeOut } from "@/types/api";
import { PageHeader } from "@/components/common/PageHeader";
import { EmptyState } from "@/components/common/EmptyState";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function ResumesPage() {
  const [data, setData] = useState<ResumeListResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [selectedPdf, setSelectedPdf] = useState<File | null>(null);
  const [setAsDefault, setSetAsDefault] = useState(true);
  const [uploading, setUploading] = useState(false);

  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [previewTitle, setPreviewTitle] = useState<string>("");

  const loadResumes = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await apiClient.get<ResumeListResponse>("/resumes");
      setData(res.data);
    } catch (err) {
      setError(extractApiErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadResumes();
  }, [loadResumes]);

  useEffect(() => {
    return () => {
      if (previewUrl) URL.revokeObjectURL(previewUrl);
    };
  }, [previewUrl]);

  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedPdf) return;
    setUploading(true);
    setError(null);
    try {
      const formData = new FormData();
      formData.append("file", selectedPdf);
      formData.append("set_as_default", String(setAsDefault));
      await apiClient.post<ResumeOut>("/resumes", formData, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      setSelectedPdf(null);
      await loadResumes();
    } catch (err) {
      setError(extractApiErrorMessage(err));
    } finally {
      setUploading(false);
    }
  };

  const handleSetDefault = async (resumeId: string) => {
    setError(null);
    try {
      await apiClient.post(`/resumes/${resumeId}/default`);
      await loadResumes();
    } catch (err) {
      setError(extractApiErrorMessage(err));
    }
  };

  const handlePreview = async (resume: ResumeOut) => {
    setError(null);
    try {
      const res = await apiClient.get<Blob>(`/resumes/${resume.id}/download?disposition=inline`, {
        responseType: "blob",
      });
      if (previewUrl) URL.revokeObjectURL(previewUrl);
      const url = URL.createObjectURL(res.data);
      setPreviewTitle(resume.filename);
      setPreviewUrl(url);
    } catch (err) {
      setError(extractApiErrorMessage(err));
    }
  };

  const handleDownload = async (resume: ResumeOut) => {
    setError(null);
    try {
      const res = await apiClient.get<Blob>(`/resumes/${resume.id}/download?disposition=attachment`, {
        responseType: "blob",
      });
      const url = URL.createObjectURL(res.data);
      const a = document.createElement("a");
      a.href = url;
      a.download = resume.filename;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(extractApiErrorMessage(err));
    }
  };

  const handleDelete = async (resume: ResumeOut) => {
    if (!window.confirm(`Delete resume '${resume.filename}'? This cannot be undone.`)) return;
    setError(null);
    try {
      await apiClient.delete(`/resumes/${resume.id}`);
      await loadResumes();
    } catch (err) {
      setError(extractApiErrorMessage(err));
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Resume Management"
        description="Upload your PDF resume from your computer into private storage, preview it securely, and select your default resume."
      />

      {error && (
        <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          {error}
        </div>
      )}

      <Card>
        <CardContent className="p-5">
          <form onSubmit={handleUpload} className="flex flex-col gap-4 sm:flex-row sm:items-center">
            <div className="flex-1">
              <label className="mb-1.5 block text-xs font-medium text-slate-700">
                Upload Resume PDF (max 10 MB, stored privately)
              </label>
              <input
                type="file"
                accept=".pdf,application/pdf"
                onChange={(e) => setSelectedPdf(e.target.files?.[0] ?? null)}
                className="block w-full text-sm text-slate-600 file:mr-4 file:rounded-lg file:border-0 file:bg-indigo-50 file:px-4 file:py-2 file:text-xs file:font-semibold file:text-indigo-700 hover:file:bg-indigo-100"
              />
            </div>
            <label className="flex items-center gap-2 text-xs text-slate-700">
              <input
                type="checkbox"
                checked={setAsDefault}
                onChange={(e) => setSetAsDefault(e.target.checked)}
                className="rounded border-slate-300"
              />
              Set as default
            </label>
            <Button type="submit" disabled={!selectedPdf || uploading}>
              <Upload className="h-4 w-4" />
              {uploading ? "Uploading..." : "Upload Resume"}
            </Button>
          </form>
        </CardContent>
      </Card>

      {loading ? (
        <Card>
          <CardContent className="py-12 text-center text-sm text-slate-500">
            Loading uploaded resumes...
          </CardContent>
        </Card>
      ) : !data || data.items.length === 0 ? (
        <EmptyState
          icon={FileText}
          title="No resume PDF uploaded yet"
          description="Select your resume PDF above to upload it into private authenticated storage."
        />
      ) : (
        <div className="space-y-3">
          {data.items.map((resume) => (
            <Card key={resume.id}>
              <CardContent className="flex flex-col gap-3 p-5 sm:flex-row sm:items-center sm:justify-between">
                <div className="flex items-start gap-3">
                  <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-indigo-50 text-indigo-600">
                    <FileText className="h-5 w-5" />
                  </div>
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-sm font-semibold text-slate-900">
                        {resume.filename}
                      </span>
                      {resume.is_default && (
                        <Badge variant="success">
                          <CheckCircle2 className="mr-1 h-3 w-3" />
                          Default Resume
                        </Badge>
                      )}
                      <Badge variant="outline">Private ({resume.storage_backend})</Badge>
                    </div>
                    <p className="mt-1 text-xs text-slate-500">
                      {formatBytes(resume.size_bytes)} • Uploaded{" "}
                      {new Date(resume.created_at).toLocaleString()}
                    </p>
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <Button variant="outline" size="sm" onClick={() => void handlePreview(resume)}>
                    <Eye className="h-3.5 w-3.5" />
                    Preview
                  </Button>
                  <Button variant="outline" size="sm" onClick={() => void handleDownload(resume)}>
                    <Download className="h-3.5 w-3.5" />
                    Download
                  </Button>
                  {!resume.is_default && (
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => void handleSetDefault(resume.id)}
                    >
                      <Star className="h-3.5 w-3.5" />
                      Set Default
                    </Button>
                  )}
                  <Button variant="ghost" size="sm" onClick={() => void handleDelete(resume)}>
                    <Trash2 className="h-4 w-4 text-red-500" />
                  </Button>
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      )}

      {previewUrl && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 p-4">
          <div className="flex h-[85vh] w-full max-w-4xl flex-col rounded-xl bg-white shadow-xl">
            <div className="flex items-center justify-between border-b border-slate-200 px-5 py-3">
              <h3 className="text-sm font-semibold text-slate-900">
                Secure PDF Preview — {previewTitle}
              </h3>
              <button
                onClick={() => {
                  URL.revokeObjectURL(previewUrl);
                  setPreviewUrl(null);
                }}
                className="rounded-lg p-1 text-slate-400 hover:bg-slate-100"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            <iframe
              src={previewUrl}
              title={previewTitle}
              className="flex-1 w-full rounded-b-xl border-0"
            />
          </div>
        </div>
      )}
    </div>
  );
}
