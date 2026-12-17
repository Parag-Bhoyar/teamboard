export type CompanyRole = "owner" | "member" | "viewer";
export type TaskPriority = "low" | "medium" | "high" | "urgent";

export interface UserCompanySummary {
  id: string;
  name: string;
  role: CompanyRole;
}

export interface UserProfile {
  id: string;
  email: string;
  display_name: string;
  created_at: string;
  companies: UserCompanySummary[];
}

export interface Company {
  id: string;
  name: string;
  role: CompanyRole;
  created_at: string;
}

export interface CompanyMember {
  user_id: string;
  email: string;
  display_name: string;
  role: CompanyRole;
  created_at: string;
}

export interface Invite {
  id: string;
  company_id: string;
  role: CompanyRole;
  expires_at: string;
  used_at: string | null;
  created_at: string;
  invite_url?: string | null;
  token?: string | null;
}

export interface InvitePreview {
  company_id: string;
  company_name: string;
  role: CompanyRole;
  expires_at: string;
  valid: boolean;
  reason?: string | null;
}

export interface Paginated<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
  total_pages: intOrNum;
}

type intOrNum = number;

export interface BoardColumn {
  id: string;
  project_id: string;
  name: string;
  position: number;
}

export interface Project {
  id: string;
  company_id: string;
  name: string;
  description: string;
  created_at: string;
  columns: BoardColumn[];
  latest_event_seq?: number;
}

export interface TaskItem {
  id: string;
  company_id: string;
  project_id: string;
  column_id: string;
  assignee_id: string | null;
  assignee_name: string | null;
  title: string;
  description: string;
  priority: TaskPriority;
  due_date: string | null;
  position: number;
  version: number;
  created_at: string;
  updated_at: string;
}

export interface TaskComment {
  id: string;
  task_id: string;
  author_id: string;
  author_name: string;
  body: string;
  created_at: string;
}

export interface TaskAttachment {
  id: string;
  task_id: string;
  uploader_id: string;
  original_filename: string;
  content_type: string;
  size_bytes: number;
  created_at: string;
}

export interface ActivityEntry {
  id: string;
  task_id: string;
  actor_id: string;
  actor_name: string;
  action: string;
  changes: Record<string, unknown>;
  created_at: string;
}

export class ApiError extends Error {
  status: number;
  data: unknown;

  constructor(status: number, message: string, data?: unknown) {
    super(message);
    this.status = status;
    this.data = data;
  }
}

const API_BASE = import.meta.env.VITE_API_BASE_URL || "/api";

export async function apiRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (!(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers,
    credentials: "include",
  });

  if (response.status === 204) {
    return undefined as T;
  }

  const text = await response.text();
  let parsed: any = null;
  try {
    parsed = text ? JSON.parse(text) : null;
  } catch {
    parsed = text;
  }

  if (!response.ok) {
    const message =
      (parsed && typeof parsed === "object" && (parsed.detail?.message || parsed.detail)) ||
      `Request failed (${response.status})`;
    throw new ApiError(response.status, String(message), parsed);
  }

  return parsed as T;
}
