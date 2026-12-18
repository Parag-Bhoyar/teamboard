import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ApiError, Company, InvitePreview, apiRequest } from "../api/client";
import { AppLayout } from "../components/Layout";
import { ErrorState, LoadingState } from "../components/StateViews";
import { useAuth } from "../context/AuthContext";

export function InvitePage() {
  const { token } = useParams<{ token: string }>();
  const { user, loading: authLoading, refreshUser } = useAuth();
  const navigate = useNavigate();
  const [preview, setPreview] = useState<InvitePreview | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [accepting, setAccepting] = useState(false);

  const loadInvite = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setError(null);
    try {
      const data = await apiRequest<InvitePreview>(`/invites/${token}`);
      setPreview(data);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Invite link not found");
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    void loadInvite();
  }, [loadInvite]);

  const handleAccept = async () => {
    if (!token) return;
    setAccepting(true);
    setError(null);
    try {
      const company = await apiRequest<Company>(`/invites/${token}/accept`, {
        method: "POST",
      });
      await refreshUser();
      navigate(`/c/${company.id}/projects`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not accept invite");
    } finally {
      setAccepting(false);
    }
  };

  const nextParam = encodeURIComponent(`/invite/${token || ""}`);

  return (
    <AppLayout>
      <div className="auth-wrapper card stack">
        <h1 style={{ margin: 0 }}>Company Invitation</h1>
        {loading || authLoading ? (
          <LoadingState message="Checking invite link..." />
        ) : error ? (
          <ErrorState message={error} onRetry={loadInvite} />
        ) : preview ? (
          <>
            <p>
              You have been invited to join <strong>{preview.company_name}</strong> as a{" "}
              <span className={`badge badge-${preview.role}`}>{preview.role}</span>.
            </p>
            {!preview.valid ? (
              <div className="alert alert-warning" role="alert">
                {preview.reason || "This invite link is no longer valid."}
              </div>
            ) : !user ? (
              <div className="stack">
                <p className="muted">Sign in or create an account to accept this single-use invite.</p>
                <div className="row">
                  <Link to={`/login?next=${nextParam}`} className="btn">
                    Sign in to accept
                  </Link>
                  <Link to={`/signup?next=${nextParam}`} className="btn btn-secondary">
                    Create account
                  </Link>
                </div>
              </div>
            ) : (
              <button
                type="button"
                className="btn"
                disabled={accepting}
                onClick={handleAccept}
              >
                {accepting ? "Joining company..." : `Join ${preview.company_name}`}
              </button>
            )}
          </>
        ) : null}
      </div>
    </AppLayout>
  );
}
