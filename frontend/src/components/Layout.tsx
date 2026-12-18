import React from "react";
import { Link, useNavigate } from "react-router-dom";
import { Kanban, LogOut, Users } from "lucide-react";
import { useAuth } from "../context/AuthContext";

export function AppLayout({
  companyId,
  companyName,
  role,
  children,
}: {
  companyId?: string;
  companyName?: string;
  role?: string;
  children: React.ReactNode;
}) {
  const { user, signOut } = useAuth();
  const navigate = useNavigate();

  const handleSignOut = async () => {
    await signOut();
    navigate("/login");
  };

  return (
    <div className="app-shell">
      <a href="#main-content" className="sr-only">
        Skip to main content
      </a>
      <header className="topbar">
        <div className="topbar-left">
          <Link to="/companies" className="brand">
            <Kanban size={20} aria-hidden="true" />
            <span>TeamBoard</span>
          </Link>
          {companyId ? (
            <>
              <span className="muted" aria-hidden="true">
                /
              </span>
              <Link to={`/c/${companyId}/projects`}>{companyName || "Projects"}</Link>
              {role ? <span className={`badge badge-${role}`}>{role}</span> : null}
            </>
          ) : null}
        </div>
        {user ? (
          <nav className="topbar-right" aria-label="Account navigation">
            {companyId && role === "owner" ? (
              <Link to={`/c/${companyId}/members`} className="btn btn-secondary btn-sm">
                <Users size={15} aria-hidden="true" />
                <span>Team & Invites</span>
              </Link>
            ) : null}
            <span className="muted">{user.display_name}</span>
            <button type="button" className="btn btn-secondary btn-sm" onClick={handleSignOut}>
              <LogOut size={15} aria-hidden="true" />
              <span>Sign out</span>
            </button>
          </nav>
        ) : null}
      </header>
      <main id="main-content" className="main-container">
        {children}
      </main>
    </div>
  );
}
