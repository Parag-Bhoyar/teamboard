import React, { useCallback, useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { Copy, Link2, Trash2 } from "lucide-react";
import {
  ApiError,
  Company,
  CompanyMember,
  CompanyRole,
  Invite,
  apiRequest,
} from "../api/client";
import { AppLayout } from "../components/Layout";
import { EmptyState, ErrorState, LoadingState } from "../components/StateViews";

export function MembersPage() {
  const { companyId } = useParams<{ companyId: string }>();
  const [company, setCompany] = useState<Company | null>(null);
  const [members, setMembers] = useState<CompanyMember[]>([]);
  const [invites, setInvites] = useState<Invite[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [inviteRole, setInviteRole] = useState<"member" | "viewer">("member");
  const [latestInviteUrl, setLatestInviteUrl] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  const loadData = useCallback(async () => {
    if (!companyId) return;
    setLoading(true);
    setError(null);
    try {
      const [comp, mems, invs] = await Promise.all([
        apiRequest<Company>(`/companies/${companyId}`),
        apiRequest<CompanyMember[]>(`/companies/${companyId}/members`),
        apiRequest<Invite[]>(`/companies/${companyId}/invites`).catch(() => []),
      ]);
      setCompany(comp);
      setMembers(mems);
      setInvites(invs);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load members");
    } finally {
      setLoading(false);
    }
  }, [companyId]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleCreateInvite = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!companyId) return;
    setError(null);
    try {
      const created = await apiRequest<Invite>(`/companies/${companyId}/invites`, {
        method: "POST",
        body: JSON.stringify({ role: inviteRole }),
      });
      setLatestInviteUrl(created.invite_url || null);
      setCopied(false);
      setInvites((prev) => [created, ...prev]);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not generate invite");
    }
  };

  const handleRoleChange = async (userId: string, role: CompanyRole) => {
    if (!companyId) return;
    try {
      const updated = await apiRequest<CompanyMember>(
        `/companies/${companyId}/members/${userId}`,
        {
          method: "PATCH",
          body: JSON.stringify({ role }),
        }
      );
      setMembers((prev) => prev.map((m) => (m.user_id === userId ? updated : m)));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Role update failed");
    }
  };

  const handleRemove = async (userId: string) => {
    if (!companyId) return;
    try {
      await apiRequest<void>(`/companies/${companyId}/members/${userId}`, {
        method: "DELETE",
      });
      setMembers((prev) => prev.filter((m) => m.user_id !== userId));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Remove failed");
    }
  };

  return (
    <AppLayout companyId={companyId} companyName={company?.name} role={company?.role}>
      <div className="stack">
        <h1 style={{ margin: 0 }}>Team & Single-Use Invites</h1>
        {error ? <ErrorState message={error} onRetry={loadData} /> : null}

        {loading ? (
          <LoadingState message="Loading team settings..." />
        ) : (
          <>
            {company?.role === "owner" ? (
              <section className="card stack" aria-label="Create invite link">
                <h2 style={{ margin: 0, fontSize: "1.05rem" }}>Generate single-use invite link</h2>
                <form onSubmit={handleCreateInvite} className="row">
                  <label htmlFor="invite-role" className="sr-only">
                    Invite role
                  </label>
                  <select
                    id="invite-role"
                    className="select"
                    style={{ width: "160px" }}
                    value={inviteRole}
                    onChange={(e) => setInviteRole(e.target.value as "member" | "viewer")}
                  >
                    <option value="member">Member</option>
                    <option value="viewer">Viewer</option>
                  </select>
                  <button type="submit" className="btn">
                    <Link2 size={16} aria-hidden="true" />
                    <span>Create invite link</span>
                  </button>
                </form>
                {latestInviteUrl ? (
                  <div className="alert alert-success row-between">
                    <code style={{ wordBreak: "break-all" }}>{latestInviteUrl}</code>
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      onClick={() => {
                        void navigator.clipboard?.writeText(latestInviteUrl);
                        setCopied(true);
                      }}
                    >
                      <Copy size={14} aria-hidden="true" />
                      <span>{copied ? "Copied" : "Copy"}</span>
                    </button>
                  </div>
                ) : null}
              </section>
            ) : null}

            <section className="card stack" aria-label="Company members">
              <h2 style={{ margin: 0, fontSize: "1.05rem" }}>Members ({members.length})</h2>
              {members.length === 0 ? (
                <EmptyState title="No members" description="Invite teammates to collaborate." />
              ) : (
                <div className="stack">
                  {members.map((m) => (
                    <div
                      key={m.user_id}
                      className="row-between"
                      style={{
                        padding: "0.6rem 0",
                        borderBottom: "1px solid var(--border)",
                      }}
                    >
                      <div>
                        <strong>{m.display_name}</strong>{" "}
                        <span className="muted">({m.email})</span>
                      </div>
                      <div className="row">
                        {company?.role === "owner" ? (
                          <>
                            <select
                              aria-label={`Role for ${m.display_name}`}
                              className="select"
                              style={{ width: "130px" }}
                              value={m.role}
                              onChange={(e) =>
                                handleRoleChange(m.user_id, e.target.value as CompanyRole)
                              }
                            >
                              <option value="owner">owner</option>
                              <option value="member">member</option>
                              <option value="viewer">viewer</option>
                            </select>
                            <button
                              type="button"
                              className="btn btn-secondary btn-sm"
                              aria-label={`Remove ${m.display_name}`}
                              onClick={() => handleRemove(m.user_id)}
                            >
                              <Trash2 size={14} aria-hidden="true" />
                            </button>
                          </>
                        ) : (
                          <span className={`badge badge-${m.role}`}>{m.role}</span>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </section>

            {invites.length > 0 ? (
              <section className="card stack" aria-label="Recent invites">
                <h2 style={{ margin: 0, fontSize: "1.05rem" }}>Invite history</h2>
                {invites.map((inv) => (
                  <div key={inv.id} className="row-between muted">
                    <span>
                      Role: <strong>{inv.role}</strong> · Expires{" "}
                      {new Date(inv.expires_at).toLocaleString()}
                    </span>
                    <span className="badge">{inv.used_at ? "Used" : "Active / Unredeemed"}</span>
                  </div>
                ))}
              </section>
            ) : null}
          </>
        )}
      </div>
    </AppLayout>
  );
}
