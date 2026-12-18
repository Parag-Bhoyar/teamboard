import React, { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { ApiError, apiRequest } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { AppLayout } from "../components/Layout";

export function LoginPage() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const { refreshUser } = useAuth();

  const nextUrl = searchParams.get("next") || "/companies";

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      await apiRequest("/auth/signin", {
        method: "POST",
        body: JSON.stringify({ email, password }),
      });
      await refreshUser();
      navigate(nextUrl);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Sign in failed");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <AppLayout>
      <div className="auth-wrapper card stack">
        <h1 style={{ margin: 0 }}>Sign in to TeamBoard</h1>
        {error ? (
          <div className="alert alert-error" role="alert">
            {error}
          </div>
        ) : null}
        <form onSubmit={handleSubmit} className="stack">
          <div className="field">
            <label htmlFor="login-email">Email</label>
            <input
              id="login-email"
              type="email"
              className="input"
              required
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          </div>
          <div className="field">
            <label htmlFor="login-password">Password</label>
            <input
              id="login-password"
              type="password"
              className="input"
              required
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </div>
          <button type="submit" className="btn" disabled={submitting}>
            {submitting ? "Signing in..." : "Sign in"}
          </button>
        </form>
        <div className="row-between muted">
          <Link to={`/signup${nextUrl !== "/companies" ? `?next=${encodeURIComponent(nextUrl)}` : ""}`}>
            Create an account
          </Link>
          <Link to="/forgot-password">Forgot password?</Link>
        </div>
      </div>
    </AppLayout>
  );
}

export function SignUpPage() {
  const [displayName, setDisplayName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const { refreshUser } = useAuth();

  const nextUrl = searchParams.get("next") || "/companies";

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      await apiRequest("/auth/signup", {
        method: "POST",
        body: JSON.stringify({ display_name: displayName, email, password }),
      });
      await refreshUser();
      navigate(nextUrl);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Sign up failed");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <AppLayout>
      <div className="auth-wrapper card stack">
        <h1 style={{ margin: 0 }}>Create your TeamBoard account</h1>
        {error ? (
          <div className="alert alert-error" role="alert">
            {error}
          </div>
        ) : null}
        <form onSubmit={handleSubmit} className="stack">
          <div className="field">
            <label htmlFor="signup-name">Display name</label>
            <input
              id="signup-name"
              type="text"
              className="input"
              required
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
            />
          </div>
          <div className="field">
            <label htmlFor="signup-email">Email</label>
            <input
              id="signup-email"
              type="email"
              className="input"
              required
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          </div>
          <div className="field">
            <label htmlFor="signup-password">Password (min 8 characters)</label>
            <input
              id="signup-password"
              type="password"
              className="input"
              minLength={8}
              required
              autoComplete="new-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </div>
          <button type="submit" className="btn" disabled={submitting}>
            {submitting ? "Creating account..." : "Sign up"}
          </button>
        </form>
        <div className="muted">
          Already have an account?{" "}
          <Link to={`/login${nextUrl !== "/companies" ? `?next=${encodeURIComponent(nextUrl)}` : ""}`}>
            Sign in
          </Link>
        </div>
      </div>
    </AppLayout>
  );
}

export function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      await apiRequest("/auth/password-reset/request", {
        method: "POST",
        body: JSON.stringify({ email }),
      });
      setSent(true);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Request failed");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <AppLayout>
      <div className="auth-wrapper card stack">
        <h1 style={{ margin: 0 }}>Reset password</h1>
        {sent ? (
          <div className="alert alert-success" role="status">
            If an account exists for {email}, the reset link has been printed to the backend server log.
          </div>
        ) : null}
        {error ? (
          <div className="alert alert-error" role="alert">
            {error}
          </div>
        ) : null}
        <form onSubmit={handleSubmit} className="stack">
          <div className="field">
            <label htmlFor="forgot-email">Email</label>
            <input
              id="forgot-email"
              type="email"
              className="input"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          </div>
          <button type="submit" className="btn" disabled={submitting}>
            {submitting ? "Sending..." : "Send reset link"}
          </button>
        </form>
        <Link to="/login" className="muted">
          Back to sign in
        </Link>
      </div>
    </AppLayout>
  );
}

export function ResetPasswordPage() {
  const [searchParams] = useSearchParams();
  const token = searchParams.get("token") || "";
  const [newPassword, setNewPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      await apiRequest("/auth/password-reset/confirm", {
        method: "POST",
        body: JSON.stringify({ token, new_password: newPassword }),
      });
      setDone(true);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Reset failed");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <AppLayout>
      <div className="auth-wrapper card stack">
        <h1 style={{ margin: 0 }}>Choose a new password</h1>
        {!token ? (
          <div className="alert alert-error" role="alert">
            Missing reset token in URL.
          </div>
        ) : done ? (
          <div className="stack">
            <div className="alert alert-success" role="status">
              Password updated. You can now sign in with your new password.
            </div>
            <Link to="/login" className="btn">
              Go to Sign in
            </Link>
          </div>
        ) : (
          <form onSubmit={handleSubmit} className="stack">
            {error ? (
              <div className="alert alert-error" role="alert">
                {error}
              </div>
            ) : null}
            <div className="field">
              <label htmlFor="reset-password">New password (min 8 characters)</label>
              <input
                id="reset-password"
                type="password"
                className="input"
                minLength={8}
                required
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
              />
            </div>
            <button type="submit" className="btn" disabled={submitting}>
              {submitting ? "Updating..." : "Update password"}
            </button>
          </form>
        )}
      </div>
    </AppLayout>
  );
}
