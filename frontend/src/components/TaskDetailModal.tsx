import React, { useCallback, useEffect, useState } from "react";
import { AlertTriangle, X } from "lucide-react";
import {
  ActivityEntry,
  ApiError,
  CompanyMember,
  Paginated,
  TaskComment,
  TaskItem,
  TaskPriority,
  apiRequest,
} from "../api/client";
import { EmptyState, ErrorState, LoadingState } from "./StateViews";

export function TaskDetailModal({
  companyId,
  projectId,
  task,
  members,
  canWrite,
  onClose,
  onTaskUpdated,
}: {
  companyId: string;
  projectId: string;
  task: TaskItem;
  members: CompanyMember[];
  canWrite: boolean;
  onClose: () => void;
  onTaskUpdated: (updated: TaskItem) => void;
}) {
  const [title, setTitle] = useState(task.title);
  const [description, setDescription] = useState(task.description);
  const [priority, setPriority] = useState<TaskPriority>(task.priority);
  const [assigneeId, setAssigneeId] = useState(task.assignee_id || "");
  const [dueDate, setDueDate] = useState(task.due_date || "");
  const [version, setVersion] = useState(task.version);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [conflictTask, setConflictTask] = useState<TaskItem | null>(null);

  const [commentsPage, setCommentsPage] = useState<Paginated<TaskComment> | null>(null);
  const [activityPage, setActivityPage] = useState<Paginated<ActivityEntry> | null>(null);
  const [collabLoading, setCollabLoading] = useState(true);
  const [collabError, setCollabError] = useState<string | null>(null);
  const [commentBody, setCommentBody] = useState("");
  const [postingComment, setPostingComment] = useState(false);

  const loadCollab = useCallback(async () => {
    setCollabLoading(true);
    setCollabError(null);
    try {
      const [c, a] = await Promise.all([
        apiRequest<Paginated<TaskComment>>(
          `/companies/${companyId}/projects/${projectId}/tasks/${task.id}/comments?page=1&page_size=25`
        ),
        apiRequest<Paginated<ActivityEntry>>(
          `/companies/${companyId}/projects/${projectId}/tasks/${task.id}/activity?page=1&page_size=25`
        ),
      ]);
      setCommentsPage(c);
      setActivityPage(a);
    } catch (err) {
      setCollabError(err instanceof ApiError ? err.message : "Failed to load task details");
    } finally {
      setCollabLoading(false);
    }
  }, [companyId, projectId, task.id]);

  useEffect(() => {
    void loadCollab();
  }, [loadCollab]);

  const submitUpdate = async (overrideVersion?: number) => {
    setSaving(true);
    setSaveError(null);
    try {
      const updated = await apiRequest<TaskItem>(
        `/companies/${companyId}/projects/${projectId}/tasks/${task.id}`,
        {
          method: "PATCH",
          body: JSON.stringify({
            version: overrideVersion ?? version,
            title: title.trim(),
            description,
            priority,
            assignee_id: assigneeId || null,
            clear_assignee: !assigneeId,
            due_date: dueDate || null,
            clear_due_date: !dueDate,
          }),
        }
      );
      setConflictTask(null);
      setVersion(updated.version);
      onTaskUpdated(updated);
      await loadCollab();
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        const current = (err.data as any)?.detail?.current_task as TaskItem | undefined;
        if (current) {
          setConflictTask(current);
          onTaskUpdated(current);
        }
        setSaveError(err.message);
      } else {
        setSaveError(err instanceof ApiError ? err.message : "Failed to save task");
      }
    } finally {
      setSaving(false);
    }
  };

  const applyServerVersion = () => {
    if (!conflictTask) return;
    setTitle(conflictTask.title);
    setDescription(conflictTask.description);
    setPriority(conflictTask.priority);
    setAssigneeId(conflictTask.assignee_id || "");
    setDueDate(conflictTask.due_date || "");
    setVersion(conflictTask.version);
    setConflictTask(null);
    setSaveError(null);
  };

  const handleAddComment = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!commentBody.trim()) return;
    setPostingComment(true);
    try {
      await apiRequest<TaskComment>(
        `/companies/${companyId}/projects/${projectId}/tasks/${task.id}/comments`,
        {
          method: "POST",
          body: JSON.stringify({ body: commentBody.trim() }),
        }
      );
      setCommentBody("");
      await loadCollab();
    } catch (err) {
      setCollabError(err instanceof ApiError ? err.message : "Failed to add comment");
    } finally {
      setPostingComment(false);
    }
  };

  return (
    <div
      className="modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="task-modal-title"
    >
      <div className="modal-panel stack">
        <div className="row-between">
          <h2 id="task-modal-title" style={{ margin: 0 }}>
            Task Details (v{version})
          </h2>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            aria-label="Close task details"
            onClick={onClose}
          >
            <X size={16} aria-hidden="true" />
          </button>
        </div>

        {conflictTask ? (
          <div className="alert alert-warning stack" role="alert">
            <div className="row">
              <AlertTriangle size={18} aria-hidden="true" />
              <strong>Edit conflict detected (server is at v{conflictTask.version})</strong>
            </div>
            <div className="muted">
              Latest server title: <strong>{conflictTask.title}</strong>
            </div>
            <div className="row">
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={applyServerVersion}
              >
                Load server version
              </button>
              <button
                type="button"
                className="btn btn-danger btn-sm"
                disabled={saving}
                onClick={() => void submitUpdate(conflictTask.version)}
              >
                Overwrite with my edits (v{conflictTask.version})
              </button>
            </div>
          </div>
        ) : saveError ? (
          <div className="alert alert-error" role="alert">
            {saveError}
          </div>
        ) : null}

        <form
          onSubmit={(e) => {
            e.preventDefault();
            void submitUpdate();
          }}
          className="stack"
        >
          <div className="field">
            <label htmlFor="detail-title">Title</label>
            <input
              id="detail-title"
              type="text"
              className="input"
              disabled={!canWrite}
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              required
            />
          </div>

          <div className="field">
            <label htmlFor="detail-description">Description (rendered safely as plain text)</label>
            {canWrite ? (
              <textarea
                id="detail-description"
                className="textarea"
                value={description}
                onChange={(e) => setDescription(e.target.value)}
              />
            ) : (
              <pre
                style={{
                  whiteSpace: "pre-wrap",
                  background: "var(--surface-muted)",
                  padding: "0.75rem",
                  borderRadius: "8px",
                  margin: 0,
                }}
              >
                {description || "No description"}
              </pre>
            )}
          </div>

          <div className="row">
            <div className="field" style={{ flex: "1 1 150px" }}>
              <label htmlFor="detail-priority">Priority</label>
              <select
                id="detail-priority"
                className="select"
                disabled={!canWrite}
                value={priority}
                onChange={(e) => setPriority(e.target.value as TaskPriority)}
              >
                <option value="low">Low</option>
                <option value="medium">Medium</option>
                <option value="high">High</option>
                <option value="urgent">Urgent</option>
              </select>
            </div>
            <div className="field" style={{ flex: "1 1 180px" }}>
              <label htmlFor="detail-assignee">Assignee</label>
              <select
                id="detail-assignee"
                className="select"
                disabled={!canWrite}
                value={assigneeId}
                onChange={(e) => setAssigneeId(e.target.value)}
              >
                <option value="">Unassigned</option>
                {members.map((m) => (
                  <option key={m.user_id} value={m.user_id}>
                    {m.display_name}
                  </option>
                ))}
              </select>
            </div>
            <div className="field" style={{ flex: "1 1 160px" }}>
              <label htmlFor="detail-due">Due date</label>
              <input
                id="detail-due"
                type="date"
                className="input"
                disabled={!canWrite}
                value={dueDate}
                onChange={(e) => setDueDate(e.target.value)}
              />
            </div>
          </div>

          {canWrite ? (
            <div>
              <button type="submit" className="btn" disabled={saving}>
                {saving ? "Saving..." : "Save changes"}
              </button>
            </div>
          ) : null}
        </form>

        <hr style={{ border: 0, borderTop: "1px solid var(--border)", width: "100%" }} />

        {collabError ? <ErrorState message={collabError} onRetry={loadCollab} /> : null}
        {collabLoading ? (
          <LoadingState message="Loading comments and history..." />
        ) : (
          <>
            <section className="stack" aria-label="Comments">
              <h3 style={{ margin: 0 }}>Comments ({commentsPage?.total ?? 0})</h3>
              {!commentsPage || commentsPage.items.length === 0 ? (
                <EmptyState title="No comments yet" description="Start the discussion below." />
              ) : (
                commentsPage.items.map((c) => (
                  <div key={c.id} className="card" style={{ padding: "0.75rem" }}>
                    <div className="row-between muted">
                      <strong>{c.author_name}</strong>
                      <span>{new Date(c.created_at).toLocaleString()}</span>
                    </div>
                    <p style={{ margin: "0.35rem 0 0", whiteSpace: "pre-wrap" }}>{c.body}</p>
                  </div>
                ))
              )}
              {canWrite ? (
                <form onSubmit={handleAddComment} className="row">
                  <label htmlFor="new-comment" className="sr-only">
                    Add comment
                  </label>
                  <input
                    id="new-comment"
                    type="text"
                    className="input"
                    placeholder="Write a comment..."
                    value={commentBody}
                    onChange={(e) => setCommentBody(e.target.value)}
                    required
                  />
                  <button type="submit" className="btn btn-sm" disabled={postingComment}>
                    {postingComment ? "Posting..." : "Comment"}
                  </button>
                </form>
              ) : null}
            </section>

            <section className="stack" aria-label="Activity history">
              <h3 style={{ margin: 0 }}>Activity History ({activityPage?.total ?? 0})</h3>
              {!activityPage || activityPage.items.length === 0 ? (
                <p className="muted">No recorded activity.</p>
              ) : (
                activityPage.items.map((act) => (
                  <div key={act.id} className="muted" style={{ fontSize: "0.82rem" }}>
                    <strong>{act.actor_name}</strong> · <code>{act.action}</code> ·{" "}
                    {new Date(act.created_at).toLocaleString()}
                  </div>
                ))
              )}
            </section>
          </>
        )}
      </div>
    </div>
  );
}
