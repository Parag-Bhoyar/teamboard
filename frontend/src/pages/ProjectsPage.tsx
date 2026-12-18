import React, { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { FolderKanban, Plus } from "lucide-react";
import { ApiError, Company, Paginated, Project, apiRequest } from "../api/client";
import { AppLayout } from "../components/Layout";
import { EmptyState, ErrorState, LoadingState } from "../components/StateViews";

export function ProjectsPage() {
  const { companyId } = useParams<{ companyId: string }>();
  const [company, setCompany] = useState<Company | null>(null);
  const [projectsPage, setProjectsPage] = useState<Paginated<Project> | null>(null);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [creating, setCreating] = useState(false);

  const loadData = useCallback(async () => {
    if (!companyId) return;
    setLoading(true);
    setError(null);
    try {
      const [comp, projs] = await Promise.all([
        apiRequest<Company>(`/companies/${companyId}`),
        apiRequest<Paginated<Project>>(`/companies/${companyId}/projects?page=${page}&page_size=12`),
      ]);
      setCompany(comp);
      setProjectsPage(projs);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load projects");
    } finally {
      setLoading(false);
    }
  }, [companyId, page]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!companyId || !name.trim()) return;
    setCreating(true);
    setError(null);
    try {
      await apiRequest<Project>(`/companies/${companyId}/projects`, {
        method: "POST",
        body: JSON.stringify({ name: name.trim(), description: description.trim() }),
      });
      setName("");
      setDescription("");
      await loadData();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to create project");
    } finally {
      setCreating(false);
    }
  };

  const canWrite = company?.role === "owner" || company?.role === "member";

  return (
    <AppLayout companyId={companyId} companyName={company?.name} role={company?.role}>
      <div className="stack">
        <div className="row-between">
          <div>
            <h1 style={{ margin: 0 }}>{company?.name || "Projects"}</h1>
            <p className="muted" style={{ margin: "0.2rem 0 0" }}>
              Choose a project board or create a new one.
            </p>
          </div>
        </div>

        {canWrite ? (
          <form onSubmit={handleCreate} className="card row">
            <input
              aria-label="Project name"
              type="text"
              className="input"
              placeholder="New project name..."
              style={{ flex: "1 1 200px" }}
              value={name}
              onChange={(e) => setName(e.target.value)}
              required
            />
            <input
              aria-label="Project description"
              type="text"
              className="input"
              placeholder="Short description (optional)"
              style={{ flex: "2 1 260px" }}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
            />
            <button type="submit" className="btn" disabled={creating}>
              <Plus size={16} aria-hidden="true" />
              <span>{creating ? "Creating..." : "Create project"}</span>
            </button>
          </form>
        ) : null}

        {error ? <ErrorState message={error} onRetry={loadData} /> : null}

        {loading ? (
          <LoadingState message="Loading projects..." />
        ) : !projectsPage || projectsPage.items.length === 0 ? (
          <EmptyState
            title="No projects yet"
            description={
              canWrite
                ? "Create a project above to open your shared Kanban board."
                : "Ask a company owner or member to create a project."
            }
          />
        ) : (
          <>
            <div className="grid-cards">
              {projectsPage.items.map((p) => (
                <div key={p.id} className="card stack">
                  <div className="row">
                    <FolderKanban size={18} aria-hidden="true" />
                    <strong>{p.name}</strong>
                  </div>
                  <p className="muted" style={{ margin: 0 }}>
                    {p.description || "No description"}
                  </p>
                  <div>
                    <Link to={`/c/${companyId}/projects/${p.id}/board`} className="btn btn-sm">
                      Open Board
                    </Link>
                  </div>
                </div>
              ))}
            </div>
            {projectsPage.total_pages > 1 ? (
              <div className="row">
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  disabled={page <= 1}
                  onClick={() => setPage((p) => p - 1)}
                >
                  Previous
                </button>
                <span className="muted">
                  Page {projectsPage.page} of {projectsPage.total_pages} ({projectsPage.total} total)
                </span>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  disabled={page >= projectsPage.total_pages}
                  onClick={() => setPage((p) => p + 1)}
                >
                  Next
                </button>
              </div>
            ) : null}
          </>
        )}
      </div>
    </AppLayout>
  );
}
