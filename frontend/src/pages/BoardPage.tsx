import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useParams, useSearchParams } from "react-router-dom";
import {
  DndContext,
  DragEndEvent,
  KeyboardSensor,
  PointerSensor,
  closestCorners,
  useDroppable,
  useSensor,
  useSensors,
} from "@dnd-kit/core";
import {
  SortableContext,
  sortableKeyboardCoordinates,
  useSortable,
  verticalListSortingStrategy,
} from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import { ArrowDown, ArrowUp, GripVertical, Plus, Search, Sparkles, Wifi, WifiOff } from "lucide-react";
import {
  ApiError,
  BoardColumn,
  Company,
  CompanyMember,
  Paginated,
  Project,
  TaskItem,
  TaskPriority,
  apiRequest,
} from "../api/client";
import { AppLayout } from "../components/Layout";
import { MeetingNotesModal } from "../components/MeetingNotesModal";
import { EmptyState, ErrorState, LoadingState } from "../components/StateViews";
import { TaskDetailModal } from "../components/TaskDetailModal";
import { useAuth } from "../context/AuthContext";

interface ColumnTaskState {
  items: TaskItem[];
  total: number;
  page: number;
}

function SortableTaskCard({
  task,
  columns,
  canWrite,
  onOpen,
  onMoveStep,
  onMoveColumn,
}: {
  task: TaskItem;
  columns: BoardColumn[];
  canWrite: boolean;
  onOpen: (task: TaskItem) => void;
  onMoveStep: (task: TaskItem, direction: -1 | 1) => void;
  onMoveColumn: (task: TaskItem, targetColumnId: string) => void;
}) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({
    id: task.id,
    disabled: !canWrite,
  });

  const style: React.CSSProperties = {
    transform: CSS.Transform.toString(transform),
    transition,
    opacity: isDragging ? 0.55 : 1,
  };

  return (
    <article ref={setNodeRef} style={style} className="task-card" aria-label={task.title}>
      <div className="row-between">
        <button
          type="button"
          className="btn btn-secondary btn-sm"
          style={{
            border: "none",
            padding: "0.15rem 0.25rem",
            textAlign: "left",
            justifyContent: "flex-start",
            flex: 1,
            fontWeight: 600,
          }}
          onClick={() => onOpen(task)}
        >
          {task.title}
        </button>
        {canWrite ? (
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            aria-label={`Drag ${task.title}`}
            style={{ padding: "0.2rem 0.35rem", cursor: "grab" }}
            {...attributes}
            {...listeners}
          >
            <GripVertical size={14} aria-hidden="true" />
          </button>
        ) : null}
      </div>

      {task.description ? (
        <p className="muted" style={{ margin: 0, fontSize: "0.82rem" }}>
          {task.description.slice(0, 120)}
          {task.description.length > 120 ? "..." : ""}
        </p>
      ) : null}

      <div className="row-between" style={{ fontSize: "0.78rem" }}>
        <span className="badge">{task.priority}</span>
        {task.assignee_name ? <span className="muted">{task.assignee_name}</span> : null}
        {task.due_date ? <span className="muted">Due {task.due_date}</span> : null}
      </div>

      {canWrite ? (
        <div className="row" style={{ marginTop: "0.2rem" }}>
          <select
            aria-label={`Move ${task.title} to column`}
            className="select"
            style={{ fontSize: "0.78rem", padding: "0.2rem 0.4rem", flex: 1 }}
            value={task.column_id}
            onChange={(e) => onMoveColumn(task, e.target.value)}
          >
            {columns.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            aria-label={`Move ${task.title} up`}
            onClick={() => onMoveStep(task, -1)}
          >
            <ArrowUp size={12} aria-hidden="true" />
          </button>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            aria-label={`Move ${task.title} down`}
            onClick={() => onMoveStep(task, 1)}
          >
            <ArrowDown size={12} aria-hidden="true" />
          </button>
        </div>
      ) : null}
    </article>
  );
}

function DroppableColumn({
  column,
  state,
  columns,
  canWrite,
  onLoadMore,
  onOpenTask,
  onMoveStep,
  onMoveColumn,
}: {
  column: BoardColumn;
  state: ColumnTaskState;
  columns: BoardColumn[];
  canWrite: boolean;
  onLoadMore: (columnId: string) => void;
  onOpenTask: (task: TaskItem) => void;
  onMoveStep: (task: TaskItem, direction: -1 | 1) => void;
  onMoveColumn: (task: TaskItem, targetColumnId: string) => void;
}) {
  const { setNodeRef } = useDroppable({ id: `col:${column.id}` });

  return (
    <section ref={setNodeRef} className="board-column" aria-label={`Column ${column.name}`}>
      <div className="row-between">
        <h2 style={{ margin: 0, fontSize: "1rem" }}>{column.name}</h2>
        <span className="badge">{state.total}</span>
      </div>

      <SortableContext items={state.items.map((t) => t.id)} strategy={verticalListSortingStrategy}>
        {state.items.length === 0 ? (
          <div className="muted" style={{ fontSize: "0.85rem", padding: "0.75rem 0" }}>
            No tasks in {column.name}.
          </div>
        ) : (
          state.items.map((task) => (
            <SortableTaskCard
              key={task.id}
              task={task}
              columns={columns}
              canWrite={canWrite}
              onOpen={onOpenTask}
              onMoveStep={onMoveStep}
              onMoveColumn={onMoveColumn}
            />
          ))
        )}
      </SortableContext>

      {state.items.length < state.total ? (
        <button
          type="button"
          className="btn btn-secondary btn-sm"
          onClick={() => onLoadMore(column.id)}
        >
          Load more ({state.total - state.items.length} remaining)
        </button>
      ) : null}
    </section>
  );
}

export function BoardPage() {
  const { companyId, projectId } = useParams<{ companyId: string; projectId: string }>();
  const { user, refreshUser } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();

  const q = searchParams.get("q") || "";
  const priorityFilter = searchParams.get("priority") || "";
  const assigneeFilter = searchParams.get("assignee_id") || "";
  const dueBeforeFilter = searchParams.get("due_before") || "";
  const dueAfterFilter = searchParams.get("due_after") || "";

  const [company, setCompany] = useState<Company | null>(null);
  const [project, setProject] = useState<Project | null>(null);
  const [members, setMembers] = useState<CompanyMember[]>([]);
  const [columnTasks, setColumnTasks] = useState<Record<string, ColumnTaskState>>({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const [newTitle, setNewTitle] = useState("");
  const [newDescription, setNewDescription] = useState("");
  const [newPriority, setNewPriority] = useState<TaskPriority>("medium");
  const [newColumnId, setNewColumnId] = useState("");
  const [newAssigneeId, setNewAssigneeId] = useState("");
  const [newDueDate, setNewDueDate] = useState("");
  const [newColName, setNewColName] = useState("");
  const [creating, setCreating] = useState(false);

  const [selectedTask, setSelectedTask] = useState<TaskItem | null>(null);
  const [collabRefreshTick, setCollabRefreshTick] = useState(0);
  const [showMeetingModal, setShowMeetingModal] = useState(false);
  const [wsStatus, setWsStatus] = useState<"connecting" | "live" | "reconnecting" | "revoked">(
    "connecting"
  );
  const lastSeqRef = useRef<number>(0);

  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 5 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates })
  );

  const buildFilterQuery = useCallback(
    (columnId: string, page: number) => {
      const params = new URLSearchParams();
      params.set("column_id", columnId);
      params.set("page", String(page));
      params.set("page_size", "25");
      if (q.trim()) params.set("q", q.trim());
      if (priorityFilter) params.set("priority", priorityFilter);
      if (assigneeFilter) params.set("assignee_id", assigneeFilter);
      if (dueBeforeFilter) params.set("due_before", dueBeforeFilter);
      if (dueAfterFilter) params.set("due_after", dueAfterFilter);
      return params.toString();
    },
    [q, priorityFilter, assigneeFilter, dueBeforeFilter, dueAfterFilter]
  );

  const loadBoard = useCallback(async () => {
    if (!companyId || !projectId) return;
    setLoading(true);
    setError(null);
    try {
      const [comp, proj, mems] = await Promise.all([
        apiRequest<Company>(`/companies/${companyId}`),
        apiRequest<Project>(`/companies/${companyId}/projects/${projectId}`),
        apiRequest<CompanyMember[]>(`/companies/${companyId}/members`),
      ]);
      setCompany(comp);
      setProject(proj);
      setMembers(mems);
      if (typeof proj.latest_event_seq === "number" && proj.latest_event_seq > lastSeqRef.current) {
        lastSeqRef.current = proj.latest_event_seq;
      }
      if (proj.columns.length > 0) {
        setNewColumnId((cur) => cur || proj.columns[0].id);
      }

      const perColResults = await Promise.all(
        proj.columns.map(async (col) => {
          const res = await apiRequest<Paginated<TaskItem>>(
            `/companies/${companyId}/projects/${projectId}/tasks?${buildFilterQuery(col.id, 1)}`
          );
          return [col.id, { items: res.items, total: res.total, page: 1 }] as const;
        })
      );
      setColumnTasks(Object.fromEntries(perColResults));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load board");
    } finally {
      setLoading(false);
    }
  }, [companyId, projectId, buildFilterQuery]);

  useEffect(() => {
    void loadBoard();
  }, [loadBoard]);

  const applyBoardEvent = useCallback((ev: { seq?: number; event_type: string; payload: any }) => {
    if (typeof ev.seq === "number" && ev.seq > lastSeqRef.current) {
      lastSeqRef.current = ev.seq;
    }

    if (ev.event_type === "task.created" && ev.payload?.task) {
      const task = ev.payload.task as TaskItem;
      setColumnTasks((prev) => {
        const col = prev[task.column_id];
        if (!col) return prev;
        if (col.items.some((t) => t.id === task.id)) {
          return {
            ...prev,
            [task.column_id]: {
              ...col,
              items: col.items.map((t) => (t.id === task.id ? task : t)),
            },
          };
        }
        return {
          ...prev,
          [task.column_id]: {
            ...col,
            items: [...col.items, task].sort((a, b) => a.position - b.position),
            total: col.total + 1,
          },
        };
      });
    } else if (
      (ev.event_type === "task.updated" || ev.event_type === "task.moved") &&
      ev.payload?.task
    ) {
      const task = ev.payload.task as TaskItem;
      setColumnTasks((prev) => {
        const nextState: Record<string, ColumnTaskState> = {};
        for (const [colId, col] of Object.entries(prev)) {
          const filtered = col.items.filter((t) => t.id !== task.id);
          const removed = filtered.length !== col.items.length;
          if (colId === task.column_id) {
            const merged = [...filtered, task].sort((a, b) => a.position - b.position);
            nextState[colId] = {
              ...col,
              items: merged,
              total: removed ? col.total : col.total + 1,
            };
          } else {
            nextState[colId] = {
              ...col,
              items: filtered,
              total: removed ? Math.max(0, col.total - 1) : col.total,
            };
          }
        }
        return nextState;
      });
      setSelectedTask((cur) => (cur && cur.id === task.id ? task : cur));
    } else if (ev.event_type === "task.deleted" && ev.payload?.task_id) {
      const deletedId = String(ev.payload.task_id);
      setColumnTasks((prev) => {
        const nextState: Record<string, ColumnTaskState> = {};
        for (const [colId, col] of Object.entries(prev)) {
          const filtered = col.items.filter((t) => t.id !== deletedId);
          nextState[colId] = {
            ...col,
            items: filtered,
            total: filtered.length !== col.items.length ? Math.max(0, col.total - 1) : col.total,
          };
        }
        return nextState;
      });
      setSelectedTask((cur) => (cur && cur.id === deletedId ? null : cur));
    } else if (
      (ev.event_type === "comment.added" || ev.event_type === "attachment.uploaded") &&
      ev.payload?.task_id
    ) {
      const targetTaskId = String(ev.payload.task_id);
      setSelectedTask((cur) => {
        if (cur && cur.id === targetTaskId) {
          setCollabRefreshTick((t) => t + 1);
        }
        return cur;
      });
    } else if (ev.event_type === "member.role_updated" && ev.payload?.user_id && ev.payload?.role) {
      const updatedUserId = String(ev.payload.user_id);
      const newRole = ev.payload.role;
      setMembers((prev) =>
        prev.map((m) => (m.user_id === updatedUserId ? { ...m, role: newRole } : m))
      );
      if (user && updatedUserId === user.id) {
        setCompany((prev) => (prev ? { ...prev, role: newRole } : prev));
        void refreshUser();
      }
    } else if (ev.event_type === "column.created" && ev.payload?.column) {
      const col = ev.payload.column as BoardColumn;
      setProject((prev) => {
        if (!prev || prev.columns.some((c) => c.id === col.id)) return prev;
        return { ...prev, columns: [...prev.columns, col] };
      });
      setColumnTasks((prev) =>
        prev[col.id] ? prev : { ...prev, [col.id]: { items: [], total: 0, page: 1 } }
      );
    }
  }, [user, refreshUser]);

  const applyBoardEventRef = useRef(applyBoardEvent);
  applyBoardEventRef.current = applyBoardEvent;

  useEffect(() => {
    if (!companyId || !projectId) return;
    let disposed = false;
    let ws: WebSocket | null = null;
    let retryTimer: number | null = null;
    let attempt = 0;

    const connect = () => {
      if (disposed) return;
      const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
      const since = lastSeqRef.current;
      const url = `${proto}//${window.location.host}/api/companies/${companyId}/projects/${projectId}/ws?since_seq=${since}`;
      ws = new WebSocket(url);

      ws.onopen = () => {
        attempt = 0;
        setWsStatus("live");
      };

      ws.onmessage = (msg) => {
        if (msg.data === "pong") return;
        try {
          const parsed = JSON.parse(msg.data);
          applyBoardEventRef.current(parsed);
        } catch {
          // ignore malformed messages
        }
      };

      ws.onclose = (ev) => {
        if (disposed) return;
        if (ev.code === 4003 || ev.code === 4403) {
          setWsStatus("revoked");
          setActionError("You were removed from this company. Live updates stopped.");
          return;
        }
        setWsStatus("reconnecting");
        const delayMs = Math.min(10000, 1000 * Math.pow(2, attempt));
        attempt += 1;
        retryTimer = window.setTimeout(connect, delayMs);
      };
    };

    connect();
    const pingId = window.setInterval(() => {
      if (ws && ws.readyState === WebSocket.OPEN) {
        ws.send("ping");
      }
    }, 20000);

    return () => {
      disposed = true;
      if (retryTimer !== null) window.clearTimeout(retryTimer);
      window.clearInterval(pingId);
      ws?.close();
    };
  }, [companyId, projectId]);

  const loadMoreForColumn = async (columnId: string) => {
    if (!companyId || !projectId) return;
    const current = columnTasks[columnId];
    if (!current) return;
    const nextPage = current.page + 1;
    try {
      const res = await apiRequest<Paginated<TaskItem>>(
        `/companies/${companyId}/projects/${projectId}/tasks?${buildFilterQuery(columnId, nextPage)}`
      );
      setColumnTasks((prev) => ({
        ...prev,
        [columnId]: {
          items: [...prev[columnId].items, ...res.items],
          total: res.total,
          page: nextPage,
        },
      }));
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Failed to load more tasks");
    }
  };

  const updateUrlFilter = (key: string, value: string) => {
    const next = new URLSearchParams(searchParams);
    if (value) {
      next.set(key, value);
    } else {
      next.delete(key);
    }
    setSearchParams(next, { replace: true });
  };

  const handleCreateTask = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!companyId || !projectId || !newTitle.trim()) return;
    setCreating(true);
    setActionError(null);
    try {
      const created = await apiRequest<TaskItem>(
        `/companies/${companyId}/projects/${projectId}/tasks`,
        {
          method: "POST",
          body: JSON.stringify({
            column_id: newColumnId || project?.columns[0]?.id,
            title: newTitle.trim(),
            description: newDescription,
            priority: newPriority,
            assignee_id: newAssigneeId || null,
            due_date: newDueDate || null,
          }),
        }
      );
      setNewTitle("");
      setNewDescription("");
      setNewAssigneeId("");
      setNewDueDate("");
      setColumnTasks((prev) => {
        const col = prev[created.column_id] || { items: [], total: 0, page: 1 };
        if (col.items.some((t) => t.id === created.id)) {
          return prev;
        }
        return {
          ...prev,
          [created.column_id]: {
            ...col,
            items: [...col.items, created],
            total: col.total + 1,
          },
        };
      });
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Could not create task");
    } finally {
      setCreating(false);
    }
  };

  const handleCreateColumn = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!companyId || !projectId || !newColName.trim()) return;
    setActionError(null);
    try {
      const col = await apiRequest<BoardColumn>(
        `/companies/${companyId}/projects/${projectId}/columns`,
        { method: "POST", body: JSON.stringify({ name: newColName.trim() }) }
      );
      setNewColName("");
      setProject((prev) =>
        prev && !prev.columns.some((c) => c.id === col.id)
          ? { ...prev, columns: [...prev.columns, col] }
          : prev
      );
      setColumnTasks((prev) =>
        prev[col.id] ? prev : { ...prev, [col.id]: { items: [], total: 0, page: 1 } }
      );
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Could not add column");
    }
  };

  const allTasksById = useMemo(() => {
    const map = new Map<string, TaskItem>();
    Object.values(columnTasks).forEach((st) => st.items.forEach((t) => map.set(t.id, t)));
    return map;
  }, [columnTasks]);

  const executeOptimisticMove = async (
    task: TaskItem,
    targetColumnId: string,
    insertIndex: number
  ) => {
    if (!companyId || !projectId) return;
    const snapshot = columnTasks;
    setActionError(null);

    const sourceItems = [...(columnTasks[task.column_id]?.items || [])].filter(
      (t) => t.id !== task.id
    );
    const destBase =
      task.column_id === targetColumnId
        ? sourceItems
        : [...(columnTasks[targetColumnId]?.items || [])];
    const clampedIdx = Math.max(0, Math.min(insertIndex, destBase.length));
    const prevTask = clampedIdx > 0 ? destBase[clampedIdx - 1] : null;
    const nextTask = clampedIdx < destBase.length ? destBase[clampedIdx] : null;

    const optimisticTask: TaskItem = { ...task, column_id: targetColumnId };
    const nextDest = [...destBase];
    nextDest.splice(clampedIdx, 0, optimisticTask);

    setColumnTasks((prev) => {
      const updated = { ...prev };
      if (task.column_id === targetColumnId) {
        updated[targetColumnId] = { ...updated[targetColumnId], items: nextDest };
      } else {
        updated[task.column_id] = {
          ...updated[task.column_id],
          items: sourceItems,
          total: Math.max(0, updated[task.column_id].total - 1),
        };
        updated[targetColumnId] = {
          ...updated[targetColumnId],
          items: nextDest,
          total: updated[targetColumnId].total + 1,
        };
      }
      return updated;
    });

    try {
      const saved = await apiRequest<TaskItem>(
        `/companies/${companyId}/projects/${projectId}/tasks/${task.id}/move`,
        {
          method: "POST",
          body: JSON.stringify({
            version: task.version,
            target_column_id: targetColumnId,
            prev_task_id: prevTask?.id || null,
            next_task_id: nextTask?.id || null,
          }),
        }
      );
      setColumnTasks((prev) => ({
        ...prev,
        [saved.column_id]: {
          ...prev[saved.column_id],
          items: prev[saved.column_id].items.map((t) => (t.id === saved.id ? saved : t)),
        },
      }));
    } catch (err) {
      // Roll back optimistic move cleanly when server refuses
      setColumnTasks(snapshot);
      setActionError(
        err instanceof ApiError
          ? `Move rolled back: ${err.message}`
          : "Move failed and was rolled back"
      );
    }
  };

  const handleDragEnd = (event: DragEndEvent) => {
    const { active, over } = event;
    if (!over) return;

    const activeTask = allTasksById.get(String(active.id));
    if (!activeTask) return;

    const overId = String(over.id);
    if (overId.startsWith("col:")) {
      const targetColId = overId.slice(4);
      const targetLen = columnTasks[targetColId]?.items.length || 0;
      void executeOptimisticMove(activeTask, targetColId, targetLen);
      return;
    }

    const overTask = allTasksById.get(overId);
    if (!overTask || overTask.id === activeTask.id) return;

    const targetColId = overTask.column_id;
    const destItems = (columnTasks[targetColId]?.items || []).filter((t) => t.id !== activeTask.id);
    const overIdx = destItems.findIndex((t) => t.id === overTask.id);
    void executeOptimisticMove(activeTask, targetColId, overIdx >= 0 ? overIdx : destItems.length);
  };

  const handleMoveStep = (task: TaskItem, direction: -1 | 1) => {
    const list = columnTasks[task.column_id]?.items || [];
    const idx = list.findIndex((t) => t.id === task.id);
    if (idx < 0) return;
    const targetIdx = idx + direction;
    if (targetIdx < 0 || targetIdx >= list.length) return;
    void executeOptimisticMove(task, task.column_id, targetIdx);
  };

  const handleMoveColumn = (task: TaskItem, targetColumnId: string) => {
    if (targetColumnId === task.column_id) return;
    const targetLen = columnTasks[targetColumnId]?.items.length || 0;
    void executeOptimisticMove(task, targetColumnId, targetLen);
  };

  const canWrite = company?.role === "owner" || company?.role === "member";

  return (
    <AppLayout companyId={companyId} companyName={company?.name} role={company?.role}>
      <div className="stack">
        <div className="row-between">
          <div>
            <h1 style={{ margin: 0 }}>{project?.name || "Board"}</h1>
            {project?.description ? (
              <p className="muted" style={{ margin: "0.2rem 0 0" }}>
                {project.description}
              </p>
            ) : null}
          </div>
          <div className="row">
            {canWrite && project ? (
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => setShowMeetingModal(true)}
              >
                <Sparkles size={14} aria-hidden="true" />
                <span>AI: Meeting Notes</span>
              </button>
            ) : null}
            {wsStatus === "live" ? (
              <span className="badge badge-live" role="status">
                <Wifi size={13} aria-hidden="true" />
                <span>Live</span>
              </span>
            ) : wsStatus === "revoked" ? (
              <span className="badge badge-offline" role="alert">
                <WifiOff size={13} aria-hidden="true" />
                <span>Access revoked</span>
              </span>
            ) : (
              <span className="badge badge-offline" role="status">
                <WifiOff size={13} aria-hidden="true" />
                <span>Reconnecting...</span>
              </span>
            )}
          </div>
        </div>

        {/* URL-Synced Search & Filter Bar */}
        <section className="card row" aria-label="Search and filters">
          <div className="row" style={{ flex: "2 1 240px" }}>
            <Search size={16} aria-hidden="true" />
            <input
              aria-label="Search tasks"
              type="search"
              className="input"
              placeholder="Search title or description..."
              value={q}
              onChange={(e) => updateUrlFilter("q", e.target.value)}
            />
          </div>
          <select
            aria-label="Filter by priority"
            className="select"
            style={{ width: "140px" }}
            value={priorityFilter}
            onChange={(e) => updateUrlFilter("priority", e.target.value)}
          >
            <option value="">All priorities</option>
            <option value="low">Low</option>
            <option value="medium">Medium</option>
            <option value="high">High</option>
            <option value="urgent">Urgent</option>
          </select>
          <select
            aria-label="Filter by assignee"
            className="select"
            style={{ width: "170px" }}
            value={assigneeFilter}
            onChange={(e) => updateUrlFilter("assignee_id", e.target.value)}
          >
            <option value="">All assignees</option>
            {members.map((m) => (
              <option key={m.user_id} value={m.user_id}>
                {m.display_name}
              </option>
            ))}
          </select>
          <input
            aria-label="Due after date"
            type="date"
            className="input"
            style={{ width: "160px" }}
            value={dueAfterFilter}
            onChange={(e) => updateUrlFilter("due_after", e.target.value)}
          />
          <input
            aria-label="Due before date"
            type="date"
            className="input"
            style={{ width: "160px" }}
            value={dueBeforeFilter}
            onChange={(e) => updateUrlFilter("due_before", e.target.value)}
          />
          {(q || priorityFilter || assigneeFilter || dueBeforeFilter || dueAfterFilter) ? (
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => setSearchParams({}, { replace: true })}
            >
              Clear
            </button>
          ) : null}
        </section>

        {/* Quick Create Task Form */}
        {canWrite && project ? (
          <form onSubmit={handleCreateTask} className="card row">
            <input
              aria-label="New task title"
              type="text"
              className="input"
              placeholder="Add a task title..."
              style={{ flex: "2 1 200px" }}
              value={newTitle}
              onChange={(e) => setNewTitle(e.target.value)}
              required
            />
            <input
              aria-label="New task description"
              type="text"
              className="input"
              placeholder="Description (optional)"
              style={{ flex: "2 1 200px" }}
              value={newDescription}
              onChange={(e) => setNewDescription(e.target.value)}
            />
            <select
              aria-label="Target column"
              className="select"
              style={{ width: "150px" }}
              value={newColumnId}
              onChange={(e) => setNewColumnId(e.target.value)}
            >
              {project.columns.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
            <select
              aria-label="Task priority"
              className="select"
              style={{ width: "120px" }}
              value={newPriority}
              onChange={(e) => setNewPriority(e.target.value as TaskPriority)}
            >
              <option value="low">Low</option>
              <option value="medium">Medium</option>
              <option value="high">High</option>
              <option value="urgent">Urgent</option>
            </select>
            <select
              aria-label="Task assignee"
              className="select"
              style={{ width: "150px" }}
              value={newAssigneeId}
              onChange={(e) => setNewAssigneeId(e.target.value)}
            >
              <option value="">Unassigned</option>
              {members.map((m) => (
                <option key={m.user_id} value={m.user_id}>
                  {m.display_name}
                </option>
              ))}
            </select>
            <input
              aria-label="Task due date"
              type="date"
              className="input"
              style={{ width: "150px" }}
              value={newDueDate}
              onChange={(e) => setNewDueDate(e.target.value)}
            />
            <button type="submit" className="btn" disabled={creating}>
              <Plus size={16} aria-hidden="true" />
              <span>{creating ? "Adding..." : "Add task"}</span>
            </button>
          </form>
        ) : null}

        {canWrite && project ? (
          <form onSubmit={handleCreateColumn} className="row">
            <input
              aria-label="New column name"
              type="text"
              className="input"
              placeholder="New column name..."
              style={{ width: "220px" }}
              value={newColName}
              onChange={(e) => setNewColName(e.target.value)}
            />
            <button type="submit" className="btn btn-secondary btn-sm">
              <Plus size={14} aria-hidden="true" />
              <span>Add column</span>
            </button>
          </form>
        ) : null}

        {actionError ? (
          <div className="alert alert-error" role="alert">
            {actionError}
          </div>
        ) : null}
        {error ? <ErrorState message={error} onRetry={loadBoard} /> : null}

        {loading ? (
          <LoadingState message="Loading board..." />
        ) : !project || project.columns.length === 0 ? (
          <EmptyState title="No columns" description="This project has no board columns." />
        ) : (
          <DndContext
            sensors={sensors}
            collisionDetection={closestCorners}
            onDragEnd={handleDragEnd}
          >
            <div className="board-columns">
              {project.columns.map((col) => (
                <DroppableColumn
                  key={col.id}
                  column={col}
                  state={columnTasks[col.id] || { items: [], total: 0, page: 1 }}
                  columns={project.columns}
                  canWrite={canWrite}
                  onLoadMore={loadMoreForColumn}
                  onOpenTask={setSelectedTask}
                  onMoveStep={handleMoveStep}
                  onMoveColumn={handleMoveColumn}
                />
              ))}
            </div>
          </DndContext>
        )}
      </div>

      {selectedTask && companyId && projectId ? (
        <TaskDetailModal
          companyId={companyId}
          projectId={projectId}
          task={selectedTask}
          members={members}
          canWrite={canWrite}
          refreshSignal={collabRefreshTick}
          onClose={() => setSelectedTask(null)}
          onTaskUpdated={(updated) => {
            setSelectedTask(updated);
            setColumnTasks((prev) => {
              const col = prev[updated.column_id];
              if (!col) return prev;
              return {
                ...prev,
                [updated.column_id]: {
                  ...col,
                  items: col.items.map((t) => (t.id === updated.id ? updated : t)),
                },
              };
            });
          }}
        />
      ) : null}
      {showMeetingModal && companyId && projectId && project ? (
        <MeetingNotesModal
          companyId={companyId}
          projectId={projectId}
          columns={project.columns}
          onClose={() => setShowMeetingModal(false)}
          onTasksCreated={(created) => {
            setColumnTasks((prev) => {
              const next = { ...prev };
              for (const task of created) {
                const col = next[task.column_id] || { items: [], total: 0, page: 1 };
                if (!col.items.some((t) => t.id === task.id)) {
                  next[task.column_id] = {
                    ...col,
                    items: [...col.items, task],
                    total: col.total + 1,
                  };
                }
              }
              return next;
            });
          }}
        />
      ) : null}
    </AppLayout>
  );
}
