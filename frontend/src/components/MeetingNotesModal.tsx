import React, { useEffect, useState } from "react";
import { Sparkles, X } from "lucide-react";
import {
  ApiError,
  BoardColumn,
  TaskItem,
  TaskPriority,
  apiRequest,
} from "../api/client";

interface SuggestedItem {
  selected: boolean;
  title: string;
  description: string;
  priority: TaskPriority;
  due_date: string;
  column_id: string;
}

export function MeetingNotesModal({
  companyId,
  projectId,
  columns,
  onClose,
  onTasksCreated,
}: {
  companyId: string;
  projectId: string;
  columns: BoardColumn[];
  onClose: () => void;
  onTasksCreated: (created: TaskItem[]) => void;
}) {
  const [notes, setNotes] = useState("");
  const [source, setSource] = useState<string | null>(null);
  const [suggestions, setSuggestions] = useState<SuggestedItem[]>([]);
  const [extracting, setExtracting] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const handleExtract = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!notes.trim()) return;
    setExtracting(true);
    setError(null);
    try {
      const res = await apiRequest<{
        source: string;
        suggestions: Array<{
          title: string;
          description: string;
          priority: TaskPriority;
          due_date: string | null;
        }>;
      }>(`/companies/${companyId}/projects/${projectId}/ai/meeting-notes`, {
        method: "POST",
        body: JSON.stringify({ notes }),
      });
      setSource(res.source);
      const defaultCol = columns[0]?.id || "";
      setSuggestions(
        res.suggestions.map((s) => ({
          selected: true,
          title: s.title,
          description: s.description,
          priority: s.priority,
          due_date: s.due_date || "",
          column_id: defaultCol,
        }))
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to extract tasks");
    } finally {
      setExtracting(false);
    }
  };

  const handleApproveAndSave = async () => {
    const chosen = suggestions.filter((s) => s.selected && s.title.trim());
    if (chosen.length === 0) return;
    setSaving(true);
    setError(null);
    try {
      const created: TaskItem[] = [];
      for (const item of chosen) {
        const task = await apiRequest<TaskItem>(
          `/companies/${companyId}/projects/${projectId}/tasks`,
          {
            method: "POST",
            body: JSON.stringify({
              column_id: item.column_id || columns[0]?.id,
              title: item.title.trim(),
              description: item.description,
              priority: item.priority,
              due_date: item.due_date || null,
            }),
          }
        );
        created.push(task);
      }
      onTasksCreated(created);
      onClose();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to save approved tasks");
    } finally {
      setSaving(false);
    }
  };

  const selectedCount = suggestions.filter((s) => s.selected).length;

  return (
    <div
      className="modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="ai-notes-title"
    >
      <div className="modal-panel stack">
        <div className="row-between">
          <div className="row">
            <Sparkles size={18} aria-hidden="true" />
            <h2 id="ai-notes-title" style={{ margin: 0 }}>
              Meeting Notes to Suggested Tasks
            </h2>
          </div>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            aria-label="Close AI meeting notes dialog"
            onClick={onClose}
          >
            <X size={16} aria-hidden="true" />
          </button>
        </div>

        <p className="muted" style={{ margin: 0 }}>
          Paste raw meeting notes below. Nothing is saved until you review, edit, and approve the
          suggested tasks.
        </p>

        {error ? (
          <div className="alert alert-error" role="alert">
            {error}
          </div>
        ) : null}

        <form onSubmit={handleExtract} className="stack">
          <label htmlFor="meeting-notes-input" className="sr-only">
            Meeting notes
          </label>
          <textarea
            id="meeting-notes-input"
            className="textarea"
            placeholder="- TODO: Finalize API rate limiting (urgent, due 2026-12-22)&#10;- Action: Review onboarding copy with design"
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            required
          />
          <div>
            <button type="submit" className="btn" disabled={extracting}>
              <Sparkles size={15} aria-hidden="true" />
              <span>{extracting ? "Extracting..." : "Extract suggested tasks"}</span>
            </button>
          </div>
        </form>

        {suggestions.length > 0 ? (
          <section className="stack" aria-label="Review suggested tasks">
            <div className="row-between">
              <strong>Review Suggestions ({suggestions.length})</strong>
              {source ? <span className="badge">Source: {source}</span> : null}
            </div>
            {suggestions.map((item, idx) => (
              <div key={idx} className="card stack" style={{ padding: "0.75rem" }}>
                <div className="row">
                  <input
                    type="checkbox"
                    aria-label={`Select suggestion ${idx + 1}`}
                    checked={item.selected}
                    onChange={(e) =>
                      setSuggestions((prev) =>
                        prev.map((s, i) => (i === idx ? { ...s, selected: e.target.checked } : s))
                      )
                    }
                  />
                  <input
                    type="text"
                    aria-label={`Title for suggestion ${idx + 1}`}
                    className="input"
                    value={item.title}
                    onChange={(e) =>
                      setSuggestions((prev) =>
                        prev.map((s, i) => (i === idx ? { ...s, title: e.target.value } : s))
                      )
                    }
                  />
                </div>
                <textarea
                  aria-label={`Description for suggestion ${idx + 1}`}
                  className="textarea"
                  style={{ minHeight: "60px" }}
                  value={item.description}
                  onChange={(e) =>
                    setSuggestions((prev) =>
                      prev.map((s, i) => (i === idx ? { ...s, description: e.target.value } : s))
                    )
                  }
                />
                <div className="row">
                  <select
                    aria-label={`Column for suggestion ${idx + 1}`}
                    className="select"
                    style={{ flex: 1 }}
                    value={item.column_id}
                    onChange={(e) =>
                      setSuggestions((prev) =>
                        prev.map((s, i) => (i === idx ? { ...s, column_id: e.target.value } : s))
                      )
                    }
                  >
                    {columns.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.name}
                      </option>
                    ))}
                  </select>
                  <select
                    aria-label={`Priority for suggestion ${idx + 1}`}
                    className="select"
                    style={{ flex: 1 }}
                    value={item.priority}
                    onChange={(e) =>
                      setSuggestions((prev) =>
                        prev.map((s, i) =>
                          i === idx ? { ...s, priority: e.target.value as TaskPriority } : s
                        )
                      )
                    }
                  >
                    <option value="low">Low</option>
                    <option value="medium">Medium</option>
                    <option value="high">High</option>
                    <option value="urgent">Urgent</option>
                  </select>
                  <input
                    type="date"
                    aria-label={`Due date for suggestion ${idx + 1}`}
                    className="input"
                    style={{ flex: 1 }}
                    value={item.due_date}
                    onChange={(e) =>
                      setSuggestions((prev) =>
                        prev.map((s, i) => (i === idx ? { ...s, due_date: e.target.value } : s))
                      )
                    }
                  />
                </div>
              </div>
            ))}
            <div className="row-between">
              <button type="button" className="btn btn-secondary" onClick={onClose}>
                Cancel (save nothing)
              </button>
              <button
                type="button"
                className="btn"
                disabled={saving || selectedCount === 0}
                onClick={handleApproveAndSave}
              >
                {saving ? "Saving..." : `Approve & Create ${selectedCount} Task(s)`}
              </button>
            </div>
          </section>
        ) : null}
      </div>
    </div>
  );
}
