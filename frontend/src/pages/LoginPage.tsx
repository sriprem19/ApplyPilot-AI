import React, { useState } from "react";
import { Navigate } from "react-router-dom";
import { BriefcaseBusiness, Lock } from "lucide-react";
import { useAuth } from "@/context/AuthContext";
import { extractApiErrorMessage } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";

export function LoginPage() {
  const { user, loading, setupRequired, login, setupAccount } = useAuth();
  const [email, setEmail] = useState("punnasriprem1411@gmail.com");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("Punna Sri Prem");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-50">
        <p className="text-sm text-slate-500">Checking session...</p>
      </div>
    );
  }

  if (user) {
    return <Navigate to="/" replace />;
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      if (setupRequired) {
        await setupAccount(email, password, fullName);
      } else {
        await login(email, password);
      }
    } catch (err) {
      setError(extractApiErrorMessage(err));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-50 px-4">
      <Card className="w-full max-w-md">
        <CardHeader className="text-center">
          <div className="mx-auto mb-3 flex h-12 w-12 items-center justify-center rounded-xl bg-indigo-600 text-white">
            <BriefcaseBusiness className="h-6 w-6" />
          </div>
          <CardTitle className="text-xl">
            {setupRequired ? "Initialize ApplyPilot AI" : "Sign in to ApplyPilot AI"}
          </CardTitle>
          <CardDescription>
            {setupRequired
              ? "Create your single-user administrator account to get started."
              : "Manage your Hyderabad internship outreach securely."}
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleSubmit} className="space-y-4">
            {setupRequired && (
              <div>
                <label className="mb-1.5 block text-xs font-medium text-slate-700">
                  Full Name
                </label>
                <Input
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  required
                  minLength={2}
                />
              </div>
            )}
            <div>
              <label className="mb-1.5 block text-xs font-medium text-slate-700">
                Email Address
              </label>
              <Input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
                autoComplete="email"
              />
            </div>
            <div>
              <label className="mb-1.5 block text-xs font-medium text-slate-700">
                Password
              </label>
              <Input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
                minLength={setupRequired ? 8 : 1}
                placeholder={setupRequired ? "Minimum 8 characters" : "Enter your password"}
                autoComplete={setupRequired ? "new-password" : "current-password"}
              />
            </div>

            {error && (
              <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">
                {error}
              </div>
            )}

            <Button type="submit" className="w-full" disabled={submitting}>
              <Lock className="h-4 w-4" />
              {submitting
                ? "Please wait..."
                : setupRequired
                ? "Create Account & Enter"
                : "Sign In"}
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}
