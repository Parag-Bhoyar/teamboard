import React, { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Building2, Plus } from "lucide-react";
import { ApiError, Company, apiRequest } from "../api/client";
import { AppLayout } from "../components/Layout";
import { EmptyState, ErrorState, LoadingState } from "../components/StateViews";
import { useAuth } from "../context/AuthContext";

export function CompaniesPage() {
  const { refreshUser } = useAuth();
  const [companies, setCompanies] = useState<Company[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [creating, setCreating] = useState(false);

  const loadCompanies = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await apiRequest<Company[]>("/companies");
      setCompanies(data);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load companies");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadCompanies();
  }, [loadCompanies]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return;
    setCreating(true);
    setError(null);
    try {
      const created = await apiRequest<Company>("/companies", {
        method: "POST",
        body: JSON.stringify({ name: name.trim() }),
      });
      setCompanies((prev) => [created, ...prev]);
      setName("");
      await refreshUser();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to create company");
    } finally {
      setCreating(false);
    }
  };

  return (
    <AppLayout>
      <div className="stack">
        <div className="row-between">
          <div>
            <h1 style={{ margin: 0 }}>Your Companies</h1>
            <p className="muted" style={{ margin: "0.25rem 0 0" }}>
              Select a workspace or create a new company.
            </p>
          </div>
          <form onSubmit={handleCreate} className="row">
            <label htmlFor="new-company-name" className="sr-only">
              Company name
            </label>
            <input
              id="new-company-name"
              type="text"
              className="input"
              placeholder="New company name..."
              style={{ width: "220px" }}
              value={name}
              onChange={(e) => setName(e.target.value)}
              required
            />
            <button type="submit" className="btn" disabled={creating}>
              <Plus size={16} aria-hidden="true" />
              <span>{creating ? "Creating..." : "Create company"}</span>
            </button>
          </form>
        </div>

        {error ? <ErrorState message={error} onRetry={loadCompanies} /> : null}

        {loading ? (
          <LoadingState message="Loading your companies..." />
        ) : companies.length === 0 ? (
          <EmptyState
            title="No companies yet"
            description="Create your first company above or ask a teammate for an invite link."
          />
        ) : (
          <div className="grid-cards">
            {companies.map((c) => (
              <div key={c.id} className="card stack">
                <div className="row-between">
                  <div className="row">
                    <Building2 size={18} aria-hidden="true" />
                    <strong>{c.name}</strong>
                  </div>
                  <span className={`badge badge-${c.role}`}>{c.role}</span>
                </div>
                <div className="row">
                  <Link to={`/c/${c.id}/projects`} className="btn btn-sm">
                    Open Projects
                  </Link>
                  {c.role === "owner" ? (
                    <Link to={`/c/${c.id}/members`} className="btn btn-secondary btn-sm">
                      Manage Team
                    </Link>
                  ) : null}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </AppLayout>
  );
}
