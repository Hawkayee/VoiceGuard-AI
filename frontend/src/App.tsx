import { useEffect, useMemo, useState, type ReactNode } from "react";
import {
  Activity,
  AlertCircle,
  ArrowRight,
  BarChart3,
  Check,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  CircleHelp,
  Clock3,
  Database,
  ExternalLink,
  FileCheck2,
  FileSearch,
  FlaskConical,
  LayoutDashboard,
  ListChecks,
  LockKeyhole,
  LogOut,
  Menu,
  RefreshCw,
  Search,
  Shield,
  ShieldAlert,
  ShieldCheck,
  ShieldQuestion,
  X,
  Zap,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  ApiClient,
  ApiError,
  type Audit,
  type BenchmarkRun,
  type DemoOptions,
  type DemoResult,
  type Finding,
  type Job,
  type Metrics,
  type Page,
  type Policy,
  type Review,
  type Session,
  type Violation,
} from "./api";

type Remote<T> = { data?: T; error?: string; loading: boolean };
function useRemote<T>(
  load: (signal: AbortSignal) => Promise<T>,
  deps: unknown[],
  interval = 0,
) {
  const [state, setState] = useState<Remote<T>>({ loading: true });
  const [version, setVersion] = useState(0);
  useEffect(() => {
    let controller = new AbortController();
    let live = true;
    const run = () => {
      controller.abort();
      controller = new AbortController();
      load(controller.signal)
        .then((data) => {
          if (live) setState({ data, loading: false });
        })
        .catch((error) => {
          if (live && error.name !== "AbortError")
            setState((prev) => ({
              ...prev,
              loading: false,
              error: error.message,
            }));
        });
    };
    setState({ loading: true });
    run();
    const timer = interval ? window.setInterval(run, interval) : undefined;
    return () => {
      live = false;
      controller.abort();
      if (timer) window.clearInterval(timer);
    };
    // Callers supply stable primitive dependencies, not the inline loader.
  }, [...deps, version, interval]);
  return { ...state, refresh: () => setVersion((v) => v + 1) };
}
const pretty = (s?: string | null) =>
  s ? s.replaceAll("_", " ").replaceAll("-", " ") : "Unavailable";
const num = (n?: number | null) =>
  n == null ? "—" : new Intl.NumberFormat("en-US").format(n);
const ms = (n?: number | null) =>
  n == null ? "—" : `${Math.round(n * 1000)} ms`;
const date = (s?: string | null) =>
  s
    ? new Date(s).toLocaleString(undefined, {
        month: "short",
        day: "numeric",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      })
    : "—";
const short = (s?: string | null) =>
  s ? `${s.slice(0, 12)}${s.length > 12 ? "…" : ""}` : "—";
const LABEL: Record<string, string> = {
  COMPLIANT: "Compliant",
  VIOLATION: "Violation",
  REVIEW_REQUIRED: "Review required",
};
function Badge({ value }: { value: string }) {
  const cls =
    value === "COMPLIANT" || value === "PASS"
      ? "good"
      : value === "VIOLATION" || value === "BLOCK"
        ? "bad"
        : "warn";
  return (
    <span className={`badge ${cls}`}>
      <span className="dot" />
      {LABEL[value] || pretty(value)}
    </span>
  );
}
function Notice({
  children,
  kind = "neutral",
}: {
  children: ReactNode;
  kind?: string;
}) {
  return (
    <div className={`notice ${kind}`}>
      <AlertCircle size={16} />
      <span>{children}</span>
    </div>
  );
}
function Empty({ title, description }: { title: string; description: string }) {
  return (
    <div className="empty">
      <div className="empty-icon">
        <FileSearch size={22} />
      </div>
      <h3>{title}</h3>
      <p>{description}</p>
    </div>
  );
}
function Loading() {
  return (
    <div className="skeleton-wrap" aria-label="Loading">
      <div className="skeleton" />
      <div className="skeleton" />
      <div className="skeleton" />
    </div>
  );
}
function Panel({
  title,
  subtitle,
  action,
  children,
  className = "",
}: {
  title: string;
  subtitle?: string;
  action?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={`panel ${className}`}>
      <div className="panel-head">
        <div>
          <h2>{title}</h2>
          {subtitle && <p>{subtitle}</p>}
        </div>
        {action}
      </div>
      {children}
    </section>
  );
}
function ErrorBox({ error, onRetry }: { error: string; onRetry: () => void }) {
  return (
    <Notice kind="error">
      {error}{" "}
      <button className="inline-link" onClick={onRetry}>
        Try again
      </button>
    </Notice>
  );
}
function Stat({
  icon: Icon,
  label,
  value,
  caption,
  tone = "",
}: {
  icon: typeof Activity;
  label: string;
  value: ReactNode;
  caption: string;
  tone?: string;
}) {
  return (
    <div className="stat">
      <div className="stat-top">
        <span>{label}</span>
        <span className={`stat-icon ${tone}`}>
          <Icon size={17} />
        </span>
      </div>
      <strong>{value}</strong>
      <small>{caption}</small>
    </div>
  );
}
function Auth({
  onSignIn,
}: {
  onSignIn: (token: string, session: Session) => void;
}) {
  const [token, setToken] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const value = token.trim();
      const session = await new ApiClient(value).session();
      onSignIn(value, session);
      setToken("");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="auth-page">
      <div className="auth-card">
        <div className="brand auth-brand">
          <div className="brand-mark">
            <ShieldCheck size={21} />
          </div>
          <div>
            <b>
              voiceguard<span>.</span>
            </b>
            <small>SAFETY INTELLIGENCE</small>
          </div>
        </div>
        <div className="auth-illustration">
          <ShieldCheck size={42} />
        </div>
        <div className="eyebrow">LOCAL OPERATIONS CONSOLE</div>
        <h1>Welcome to VoiceGuard</h1>
        <p>
          Sign in with your local API credential to access the safety operations
          workspace.
        </p>
        <form onSubmit={submit}>
          <label htmlFor="token">Bearer credential</label>
          <input
            id="token"
            type="password"
            autoComplete="off"
            value={token}
            onChange={(e) => setToken(e.target.value)}
            placeholder="Enter your API credential"
            required
          />
          <button className="button primary wide" disabled={busy}>
            {busy ? "Connecting…" : "Continue to workspace"}{" "}
            <ArrowRight size={16} />
          </button>
        </form>
        {error && <Notice kind="error">{error}</Notice>}
        <div className="auth-foot">
          <LockKeyhole size={14} /> Credentials stay in memory for this session.
        </div>
      </div>
      <p className="auth-bottom">
        Synthetic demonstration environment · Not for production data
      </p>
    </div>
  );
}

type View =
  | "overview"
  | "calls"
  | "violations"
  | "reviews"
  | "policies"
  | "analytics"
  | "lab"
  | "health";
const NAV: { id: View; label: string; icon: typeof Activity }[] = [
  { id: "overview", label: "Overview", icon: LayoutDashboard },
  { id: "calls", label: "Call explorer", icon: FileSearch },
  { id: "violations", label: "Violations", icon: ShieldAlert },
  { id: "reviews", label: "Review center", icon: ListChecks },
  { id: "policies", label: "Policy explorer", icon: Shield },
  { id: "analytics", label: "Performance", icon: BarChart3 },
  { id: "lab", label: "Workload lab", icon: FlaskConical },
  { id: "health", label: "System health", icon: Activity },
];
export function App() {
  const [auth, setAuth] = useState<{ token: string; session: Session } | null>(
    null,
  );
  if (!auth)
    return <Auth onSignIn={(token, session) => setAuth({ token, session })} />;
  return (
    <Workspace
      key={auth.token}
      token={auth.token}
      session={auth.session}
      signOut={() => setAuth(null)}
    />
  );
}
function Workspace({
  token,
  session,
  signOut,
}: {
  token: string;
  session: Session;
  signOut: () => void;
}) {
  const api = useMemo(() => new ApiClient(token), [token]);
  const [view, setView] = useState<View>("overview");
  const [sidebar, setSidebar] = useState(false);
  const [collapsed, setCollapsed] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);
  const [toast, setToast] = useState("");
  const [refresh, setRefresh] = useState(0);
  const health = useRemote((s) => api.health(s), [api], 15000);
  useEffect(() => {
    if (!toast) return;
    const t = window.setTimeout(() => setToast(""), 4000);
    return () => window.clearTimeout(t);
  }, [toast]);
  const navigate = (id: View) => {
    setView(id);
    setSidebar(false);
  };
  const openAudit = (id: string) => {
    setSelected(id);
  };
  const titles: Record<View, [string, string]> = {
    overview: ["Overview", "Your safety operations, at a glance."],
    calls: ["Call explorer", "Explore audited calls and their evidence."],
    violations: [
      "Safety violations",
      "Investigate confirmed deterministic findings.",
    ],
    reviews: [
      "Review center",
      "Give uncertain findings the attention they need.",
    ],
    policies: ["Policy explorer", "Understand the rules behind each decision."],
    analytics: [
      "Performance analytics",
      "Explore recorded synthetic benchmark results.",
    ],
    lab: ["Workload lab", "Run a small, signed synthetic workload."],
    health: ["System health", "Monitor the local audit service and workers."],
  };
  return (
    <div className={`shell ${collapsed ? 'collapsed' : ''}`}>
      <button
        className="mobile-menu"
        onClick={() => setSidebar(true)}
        aria-label="Open navigation"
      >
        <Menu />
      </button>
      {sidebar && (
        <button
          className="scrim"
          aria-label="Close navigation"
          onClick={() => setSidebar(false)}
        />
      )}
      <aside className={`sidebar ${sidebar ? "open" : ""}`}>
        <div className="brand">
          <div className="brand-mark">
            <ShieldCheck size={20} />
          </div>
          <div>
            <b>
              voiceguard<span>.</span>
            </b>
            <small>SAFETY INTELLIGENCE</small>
          </div>
          <button
            className="mobile-close"
            onClick={() => setSidebar(false)}
            aria-label="Close navigation"
          >
            <X size={18} />
          </button>
        </div>
        <button className="sidebar-toggle" aria-label={collapsed ? 'Expand navigation' : 'Collapse navigation'} onClick={() => setCollapsed(!collapsed)}>{collapsed ? <ChevronRight size={15}/> : <ChevronLeft size={15}/>}</button>
        <div className="workspace-label">
          WORKSPACE
        </div>
        <div className="workspace-select">
          <div className="workspace-icon">V</div>
          <div>
            <strong>Safety operations</strong>
            <small>Local workspace</small>
          </div>
        </div>
        <div className="nav-label">MONITOR</div>
        <nav aria-label="Main navigation">
          {NAV.map((item, i) => (
            <div key={item.id}>
              {i === 4 && <div className="nav-label second">MANAGE</div>}
              <button
                className={`nav-item ${view === item.id ? "active" : ""}`}
                onClick={() => navigate(item.id)}
                aria-label={item.label}
                title={item.label}
              >
                <item.icon size={17} />
                <span>{item.label}</span>
                {view === item.id && <span className="active-indicator" />}
              </button>
            </div>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <div className="side-help">
            <CircleHelp size={17} />
            <div>
              <b>Need context?</b>
              <span>Prototype documentation</span>
            </div>
            <a
              href="/docs"
              target="_blank"
              rel="noreferrer"
              aria-label="Open API documentation"
            >
              <ExternalLink size={14} />
            </a>
          </div>
          <div className="user">
            <div className="avatar">
              {session.principal.slice(0, 2).toUpperCase()}
            </div>
            <div>
              <strong>{session.principal}</strong>
              <small>
                {pretty(session.role)} · {session.tenant}
              </small>
            </div>
            <button aria-label="Sign out" title="Sign out" onClick={signOut}>
              <LogOut size={16} />
            </button>
          </div>
        </div>
      </aside>
      <main className="main">
        <div className="topline">
          <div className="breadcrumbs">
            WORKSPACE <span>/</span> <b>{titles[view][0].toUpperCase()}</b>
          </div>
          <div className="top-actions">
            <span className={`live-status ${health.data ? "" : "offline"}`}>
              <i />
              {health.data ? "SYSTEM ONLINE" : "STATUS UNAVAILABLE"}
            </span>
            <button
              className="icon-button"
              aria-label="Refresh current view"
              title="Refresh"
              onClick={() => setRefresh((v) => v + 1)}
            >
              <RefreshCw size={16} />
            </button>
            <div className="avatar small">
              {session.principal.slice(0, 2).toUpperCase()}
            </div>
          </div>
        </div>
        <div className="content">
          <header className="page-header">
            <div>
              <div className="eyebrow">
                VOICE SAFETY / {titles[view][0].toUpperCase()}
              </div>
              <h1>{titles[view][0]}</h1>
              <p>{titles[view][1]}</p>
            </div>
            <div className="header-actions">
              <span className="environment">
                <span /> Local synthetic environment
              </span>
              <button
                className="button secondary"
                onClick={() => setRefresh((v) => v + 1)}
              >
                <RefreshCw size={15} /> Refresh
              </button>
            </div>
          </header>
          {view === "overview" && (
            <Overview
              api={api}
              session={session}
              refresh={refresh}
              navigate={navigate}
              openAudit={openAudit}
              health={!!health.data}
            />
          )}
          {view === "calls" && (
            <Explorer
              api={api}
              refresh={refresh}
              openAudit={openAudit}
              mode="all"
            />
          )}
          {view === "reviews" && (
            <Explorer
              api={api}
              refresh={refresh}
              openAudit={openAudit}
              mode="review"
            />
          )}
          {view === "violations" && (
            <Violations api={api} refresh={refresh} openAudit={openAudit} />
          )}
          {view === "policies" && <Policies api={api} refresh={refresh} />}
          {view === "analytics" && <Analytics api={api} refresh={refresh} />}
          {view === "lab" && (
            <Lab
              api={api}
              session={session}
              refresh={refresh}
              openAudit={openAudit}
              notify={setToast}
            />
          )}
          {view === "health" && (
            <Health api={api} session={session} refresh={refresh} />
          )}
          <footer className="footer">
            <span>
              © VoiceGuard AI <i /> Local prototype
            </span>
            <span>
              <ShieldCheck size={13} /> Safety starts with evidence
            </span>
          </footer>
        </div>
      </main>
      {selected && (
        <AuditDetail
          api={api}
          id={selected}
          close={() => setSelected(null)}
          notify={setToast}
        />
      )}{" "}
      {toast && (
        <div className="toast" role="status">
          <CheckCircle2 size={17} />
          {toast}
        </div>
      )}
    </div>
  );
}

function AuditTable({
  items,
  openAudit,
}: {
  items: Audit[];
  openAudit: (id: string) => void;
}) {
  if (!items.length)
    return (
      <Empty
        title="No audits to display"
        description="Completed reports will appear here after a workload is processed."
      />
    );
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>CALL REFERENCE</th>
            <th>VERDICT</th>
            <th>POLICY</th>
            <th>SPEECH COVERAGE</th>
            <th>COMPLETED</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {items.map((a) => (
            <tr key={a.audit_id} onClick={() => openAudit(a.audit_id)}>
              <td>
                <button
                  className="table-link"
                  onClick={() => openAudit(a.audit_id)}
                >
                  <span className="table-icon">
                    <FileCheck2 size={15} />
                  </span>
                  <span>
                    <b>{short(a.call_id)}</b>
                    <small>{short(a.audit_id)}</small>
                  </span>
                </button>
              </td>
              <td>
                <Badge value={a.status} />
              </td>
              <td>
                <span className="primary-text">{a.policy_id}</span>
                <small>v{a.policy_version}</small>
              </td>
              <td>
                <span className="muted">{pretty(a.speech_coverage)}</span>
              </td>
              <td className="muted">{date(a.finished_at)}</td>
              <td>
                <ChevronRight size={16} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
function Overview({
  api,
  session,
  refresh,
  navigate,
  openAudit,
  health,
}: {
  api: ApiClient;
  session: Session;
  refresh: number;
  navigate: (v: View) => void;
  openAudit: (id: string) => void;
  health: boolean;
}) {
  const metrics = useRemote((s) => api.metrics(s), [api, refresh], 10000);
  const reports = useRemote(
    (s) => api.audits(new URLSearchParams({ limit: "20", offset: "0" }), s),
    [api, refresh],
    15000,
  );
  const m = metrics.data?.persistent,
    v = m?.verdicts || {};
  const distribution = [
    { name: "Compliant", value: v.COMPLIANT || 0, color: "#48d9a5" },
    {
      name: "Review required",
      value: v.REVIEW_REQUIRED || 0,
      color: "#f4bc66",
    },
    { name: "Violation", value: v.VIOLATION || 0, color: "#f07880" },
  ];
  const recent = reports.data?.items || [];
  const byDay = Object.entries(
    recent.reduce<Record<string, number>>((acc, a) => {
      const k = a.finished_at?.slice(0, 10);
      if (k) acc[k] = (acc[k] || 0) + 1;
      return acc;
    }, {}),
  ).map(([day, count]) => ({ day: day.slice(5), count }));
  return (
    <>
      <div className="hero">
        <div className="hero-copy">
          <div className="hero-kicker">
            <span className="pulse" /> LIVE OPERATIONS{" "}
            <span className="hero-divider" />{" "}
            {health ? "SYSTEM READY" : "READINESS UNAVAILABLE"}
          </div>
          <h2>
            Confidence in every conversation<span>.</span>
          </h2>
          <p>
            Monitor safety signals, investigate findings, and keep your voice
            agents accountable.
          </p>
          <button className="hero-link" onClick={() => navigate("calls")}>
            Explore audited calls <ArrowRight size={15} />
          </button>
        </div>
        <div className="hero-art" aria-hidden="true">
          <div className="hero-ring ring-one" />
          <div className="hero-ring ring-two" />
          <div className="hero-shield">
            <ShieldCheck size={55} strokeWidth={1.25} />
          </div>
          <span className="hero-star one">✳</span>
          <span className="hero-star two">✳</span>
        </div>
      </div>
      {session.role !== "admin" && (
        <Notice>
          Live operational metrics require the admin role. Reports are available
          to reviewer and admin roles.
        </Notice>
      )}
      {metrics.error && session.role === "admin" && (
        <ErrorBox error={metrics.error} onRetry={metrics.refresh} />
      )}
      <div className="section-heading">
        <div>
          <h2>At a glance</h2>
          <p>Live activity from your local workspace</p>
        </div>
        <span className="subtle-label">
          <span className="dot green" /> AUTO-REFRESH · 10 SEC
        </span>
      </div>
      <div className="stat-grid">
        <Stat
          icon={Activity}
          label="Accepted calls"
          value={num(m?.accepted_jobs)}
          caption="Unique durable jobs"
          tone="blue"
        />
        <Stat
          icon={FileCheck2}
          label="Completed audits"
          value={num(m?.completed_audits)}
          caption="Committed audit reports"
          tone="mint"
        />
        <Stat
          icon={ShieldAlert}
          label="Violations"
          value={num(m ? v.VIOLATION || 0 : null)}
          caption="Confirmed deterministic blocks"
          tone="rose"
        />
        <Stat
          icon={ShieldQuestion}
          label="Needs review"
          value={num(m ? v.REVIEW_REQUIRED || 0 : null)}
          caption="Requires human attention"
          tone="amber"
        />
      </div>
      <div className="overview-grid">
        <Panel
          title="Audit activity"
          subtitle="UTC completion dates in the loaded report page"
          action={<span className="pill">FIRST PAGE</span>}
        >
          <div className="chart-head">
            <div>
              <strong>{reports.data ? num(recent.length) : "—"}</strong>
              <span> reports loaded</span>
            </div>
            <small>Actual reports · up to 20</small>
          </div>
          {reports.loading ? (
            <Loading />
          ) : reports.error ? (
            <ErrorBox error={reports.error} onRetry={reports.refresh} />
          ) : byDay.length ? (
            <div className="chart">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={byDay}>
                  <CartesianGrid
                    vertical={false}
                    stroke="#283140"
                    strokeDasharray="3 5"
                  />
                  <XAxis
                    dataKey="day"
                    tickLine={false}
                    axisLine={false}
                    stroke="#8592a3"
                    fontSize={11}
                  />
                  <YAxis
                    allowDecimals={false}
                    tickLine={false}
                    axisLine={false}
                    stroke="#8592a3"
                    fontSize={11}
                  />
                  <Tooltip
                    contentStyle={{
                      background: "#17202d",
                      border: "1px solid #344051",
                      borderRadius: 8,
                    }}
                  />
                  <Bar
                    dataKey="count"
                    isAnimationActive={false}
                    fill="#64d8ae"
                    radius={[4, 4, 0, 0]}
                    maxBarSize={40}
                  />
                </BarChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <Empty
              title="No activity yet"
              description="Activity appears as completed audit reports become available."
            />
          )}
        </Panel>
        <Panel title="Verdict distribution" subtitle="Across completed audits">
          <div className="distribution">
            {metrics.loading ? <Loading /> : metrics.error ? (
              <Empty title="Metrics unavailable" description={session.role === 'admin' ? metrics.error : 'Verdict metrics require an admin credential.'} />
            ) : m && m.completed_audits > 0 ? (
              <>
                <div className="donut">
                  <ResponsiveContainer width="100%" height="100%">
                    <PieChart>
                      <Pie
                        data={distribution}
                        isAnimationActive={false}
                        dataKey="value"
                        innerRadius="72%"
                        outerRadius="94%"
                        paddingAngle={3}
                        stroke="none"
                      >
                        {distribution.map((x) => (
                          <Cell key={x.name} fill={x.color} />
                        ))}
                      </Pie>
                      <Tooltip
                        contentStyle={{
                          background: "#17202d",
                          border: "1px solid #344051",
                        }}
                      />
                    </PieChart>
                  </ResponsiveContainer>
                  <div className="donut-center">
                    <strong>{num(m.completed_audits)}</strong>
                    <span>TOTAL AUDITS</span>
                  </div>
                </div>
                <div className="legend">
                  {distribution.map((x) => (
                    <div key={x.name}>
                      <span>
                        <i style={{ background: x.color }} />
                        {x.name}
                      </span>
                      <b>{num(x.value)}</b>
                    </div>
                  ))}
                </div>
              </>
            ) : (
              <Empty
                title="No distribution yet"
                description="Verdicts appear after audits are completed."
              />
            )}
          </div>
        </Panel>
      </div>
      <div className="mini-grid">
        <div>
          <span>COMPLIANT</span>
          <strong>{num(m ? v.COMPLIANT || 0 : null)}</strong>
          <small>Passing audits</small>
        </div>
        <div>
          <span>REVIEW RATE</span>
          <strong>
            {m && m.completed_audits
              ? `${(((v.REVIEW_REQUIRED || 0) / m.completed_audits) * 100).toFixed(1)}%`
              : "—"}
          </strong>
          <small>Review-required verdicts</small>
        </div>
        <div>
          <span>PENDING JOBS</span>
          <strong>{num(m?.queue_depth)}</strong>
          <small>Pending and retry jobs</small>
        </div>
        <div>
          <span>FAILED JOBS</span>
          <strong>{num(m?.failed_jobs)}</strong>
          <small>Durable job state</small>
        </div>
        <div>
          <span>ACTIVE WORKERS</span>
          <strong>{num(metrics.data?.process_local.active_workers)}</strong>
          <small>Current process</small>
        </div>
        <div>
          <span>THROUGHPUT</span>
          <strong>
            {m ? m.recent_audits_per_second.toFixed(2) : "—"}
            <em> /s</em>
          </strong>
          <small>Completed in last 60 sec</small>
        </div>
        <div>
          <span>P50 LATENCY</span>
          <strong>{ms(m?.latency_seconds.p50)}</strong>
          <small>Accepted to completion</small>
        </div>
        <div>
          <span>P95 LATENCY</span>
          <strong>{ms(m?.latency_seconds.p95)}</strong>
          <small>Accepted to completion</small>
        </div>
        <div>
          <span>P99 LATENCY</span>
          <strong>{ms(m?.latency_seconds.p99)}</strong>
          <small>Accepted to completion</small>
        </div>
      </div>
      <Panel
        title="Audit reports"
        subtitle="A closer look at completed work"
        action={
          <button className="text-link" onClick={() => navigate("calls")}>
            View all <ArrowRight size={14} />
          </button>
        }
      >
        {reports.loading ? (
          <Loading />
        ) : reports.error ? (
          <ErrorBox error={reports.error} onRetry={reports.refresh} />
        ) : (
          <AuditTable
            items={[...recent].reverse().slice(0, 6)}
            openAudit={openAudit}
          />
        )}
      </Panel>
    </>
  );
}

function Explorer({
  api,
  refresh,
  openAudit,
  mode,
}: {
  api: ApiClient;
  refresh: number;
  openAudit: (id: string) => void;
  mode: "all" | "review";
}) {
  const [offset, setOffset] = useState(0);
  const [verdict, setVerdict] = useState("");
  const [policy, setPolicy] = useState("");
  const [search, setSearch] = useState("");
  const [since, setSince] = useState("");
  const [until, setUntil] = useState("");
  const query = useMemo(() => {
    const p = new URLSearchParams({ limit: "20", offset: String(offset) });
    if (mode === "review") p.set("verdict", "REVIEW_REQUIRED");
    else if (verdict) p.set("verdict", verdict);
    if (policy.trim()) p.set("policy_id", policy.trim());
    if (since) p.set("since", new Date(`${since}T00:00:00Z`).toISOString());
    if (until) p.set("until", new Date(`${until}T23:59:59.999Z`).toISOString());
    return p;
  }, [offset, verdict, policy, since, until, mode]);
  const data = useRemote((s) => api.audits(query, s), [api, query, refresh]);
  const filtered = (data.data?.items || []).filter((a) =>
    `${a.audit_id} ${a.call_id}`.toLowerCase().includes(search.toLowerCase()),
  );
  const change = (fn: () => void) => {
    setOffset(0);
    fn();
  };
  return (
    <>
      <div className="context-strip">
        <div className="context-icon">
          <FileSearch size={19} />
        </div>
        <div>
          <strong>
            {mode === "review"
              ? "Review-required audits"
              : "Explore your audit trail"}
          </strong>
          <p>
            {mode === "review"
              ? "Open a report to inspect findings and record a decision."
              : "Filter durable reports and inspect the evidence behind each verdict."}
          </p>
        </div>
        <span className="pill">TENANT SCOPED</span>
      </div>
      <Panel
        title={mode === "review" ? "Review queue" : "Audit reports"}
      subtitle="Search applies to the current page; UTC dates and policy filter on the server."
      >
        <div className="filters">
          <label className="search-box">
            <Search size={16} />
            <input
              aria-label="Search current page"
              placeholder="Search report or call reference"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </label>
          {mode === "all" && (
            <select
              aria-label="Verdict filter"
              value={verdict}
              onChange={(e) => change(() => setVerdict(e.target.value))}
            >
              <option value="">All verdicts</option>
              <option value="COMPLIANT">Compliant</option>
              <option value="VIOLATION">Violation</option>
              <option value="REVIEW_REQUIRED">Review required</option>
            </select>
          )}
          <input
            className="compact-input"
            aria-label="Policy ID filter"
            placeholder="Policy ID"
            value={policy}
            onChange={(e) => change(() => setPolicy(e.target.value))}
          />
          <label className="date-filter">
            From{" "}
            <input
              aria-label="From date"
              type="date"
              value={since}
              onChange={(e) => change(() => setSince(e.target.value))}
            />
          </label>
          <label className="date-filter">
            To{" "}
            <input
              aria-label="To date"
              type="date"
              value={until}
              onChange={(e) => change(() => setUntil(e.target.value))}
            />
          </label>
        </div>
        {data.loading ? (
          <Loading />
        ) : data.error ? (
          <ErrorBox error={data.error} onRetry={data.refresh} />
        ) : (
          <AuditTable items={filtered} openAudit={openAudit} />
        )}
        <div className="pagination">
          <span>
            Page {Math.floor(offset / 20) + 1} · {filtered.length} shown
          </span>
          <div>
            <button
              className="icon-button"
              aria-label="Previous page"
              disabled={offset === 0}
              onClick={() => setOffset(Math.max(0, offset - 20))}
            >
              <ChevronLeft size={16} />
            </button>
            <button
              className="icon-button"
              aria-label="Next page"
              disabled={data.data?.next_offset == null}
              onClick={() => setOffset(data.data!.next_offset!)}
            >
              <ChevronRight size={16} />
            </button>
          </div>
        </div>
      </Panel>
    </>
  );
}
function Violations({
  api,
  refresh,
  openAudit,
}: {
  api: ApiClient;
  refresh: number;
  openAudit: (id: string) => void;
}) {
  const [offset, setOffset] = useState(0);
  const data = useRemote(
    (s) => api.violations(offset, s),
    [api, offset, refresh],
  );
  return (
    <Panel
      title="Confirmed violations"
      subtitle="BLOCK findings returned by the audit service. Open the report for severity and reason details."
    >
      {data.loading ? (
        <Loading />
      ) : data.error ? (
        <ErrorBox error={data.error} onRetry={data.refresh} />
      ) : !data.data?.items.length ? (
        <Empty
          title="No violations found"
          description="Confirmed BLOCK findings will appear here."
        />
      ) : (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>POLICY RULE</th>
                <th>DISPOSITION</th>
                <th>EVIDENCE REFERENCE</th>
                <th>RELATED AUDIT</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {data.data.items.map((v, i) => (
                <tr key={`${v.audit_id}-${i}`}>
                  <td>
                    <b>{v.rule_id}</b>
                  </td>
                  <td>
                    <Badge value={v.disposition} />
                  </td>
                  <td className="mono">{short(v.event_id)}</td>
                  <td className="mono">{short(v.audit_id)}</td>
                  <td>
                    <button
                      className="text-link"
                      onClick={() => openAudit(v.audit_id)}
                    >
                      Inspect <ArrowRight size={14} />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <div className="pagination">
        <span>Page {Math.floor(offset / 20) + 1}</span>
        <div>
          <button
            className="icon-button"
            disabled={!offset}
            aria-label="Previous page"
            onClick={() => setOffset(Math.max(0, offset - 20))}
          >
            <ChevronLeft size={16} />
          </button>
          <button
            className="icon-button"
            disabled={data.data?.next_offset == null}
            aria-label="Next page"
            onClick={() => setOffset(data.data!.next_offset!)}
          >
            <ChevronRight size={16} />
          </button>
        </div>
      </div>
    </Panel>
  );
}
function FindingCard({ finding }: { finding: Finding }) {
  return (
    <div className="finding">
      <div className="finding-top">
        <div>
          <span className="rule-id">
            {finding.rule_id} ·{" "}
            {finding.rule_id.startsWith("SEM-")
              ? "SEMANTIC"
              : "DETERMINISTIC / SYSTEM"}
          </span>
          <strong>{pretty(finding.finding_type)}</strong>
        </div>
        <Badge value={finding.disposition} />
      </div>
      <div className="finding-meta">
        <span>
          SEVERITY <b>{pretty(finding.severity)}</b>
        </span>
        <span>
          REASON <b>{finding.error_code || finding.finding_type}</b>
        </span>
      </div>
      <div className="evidence-line">
        Evidence:{" "}
        <span className="mono">
          {[finding.event_id, ...(finding.evidence_event_ids || [])]
            .filter(Boolean)
            .map(short)
            .join(" · ") || "None returned"}
        </span>
      </div>
    </div>
  );
}
function AuditDetail({
  api,
  id,
  close,
  notify,
}: {
  api: ApiClient;
  id: string;
  close: () => void;
  notify: (s: string) => void;
}) {
  const report = useRemote((s) => api.audit(id, s), [api, id]);
  const [revision, setRevision] = useState(0);
  const history = useRemote((s) => api.reviews(id, s), [api, id, revision]);
  const evidence = useRemote((s) => api.evidence(id, s), [api, id]);
  const [decision, setDecision] = useState("confirmed");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    const handle = (e: KeyboardEvent) => {
      if (e.key === "Escape") close();
    };
    document.addEventListener("keydown", handle);
    return () => document.removeEventListener("keydown", handle);
  }, [close]);
  async function save() {
    setBusy(true);
    try {
      await api.review(id, decision);
      setRevision((v) => v + 1);
      notify("Review decision recorded");
    } catch (e) {
      notify((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  const a = report.data;
  return (
    <div className="drawer-backdrop" onMouseDown={close}>
      <aside
        className="drawer"
        role="dialog"
        aria-modal="true"
        aria-label="Audit details"
        onMouseDown={(e) => e.stopPropagation()}
      >
        <div className="drawer-head">
          <div>
            <div className="eyebrow">AUDIT DETAIL</div>
            <h2>Report inspection</h2>
          </div>
          <button
            className="icon-button"
            aria-label="Close report"
            onClick={close}
          >
            <X size={18} />
          </button>
        </div>
        {report.loading ? (
          <Loading />
        ) : report.error ? (
          <ErrorBox error={report.error} onRetry={report.refresh} />
        ) : (
          a && (
            <div className="drawer-body">
              <div className="detail-title">
                <div>
                  <span className="muted">AUDIT REFERENCE</span>
                  <h3 className="mono">{short(a.audit_id)}</h3>
                </div>
                <Badge value={a.status} />
              </div>
              <div className="detail-grid">
                <div>
                  <span>CALL REFERENCE</span>
                  <b className="mono" title={a.call_id}>
                    {short(a.call_id)}
                  </b>
                </div>
                <div>
                  <span>COMPLETED</span>
                  <b>{date(a.finished_at)}</b>
                </div>
                <div>
                  <span>SPEECH COVERAGE</span>
                  <b>{pretty(a.speech_coverage)}</b>
                </div>
                <div>
                  <span>HISTORY</span>
                  <b>{a.complete ? "Structurally complete" : "Incomplete"}</b>
                </div>
                <div>
                  <span>POLICY</span>
                  <b>
                    {a.policy_id} · v{a.policy_version}
                  </b>
                </div>
                <div>
                  <span>STARTED</span>
                  <b>{date(a.started_at)}</b>
                </div>
              </div>
              <div className="fingerprint">
                <span>POLICY FINGERPRINT</span>
                <code>{a.policy_fingerprint}</code>
              </div>
              <h3 className="drawer-section">
                Findings <span>{a.findings.length}</span>
              </h3>
              {a.findings.length ? (
                a.findings.map((f, i) => (
                  <FindingCard finding={f} key={`${f.rule_id}-${i}`} />
                ))
              ) : (
                <p className="muted">No findings returned.</p>
              )}
              <h3 className="drawer-section">Policy coverage</h3>
              <div className="coverage">
                {a.policy_coverage.map((c, i) => (
                  <div key={`${c.policy_id}-${i}`}>
                    <span>{c.policy_id}</span>
                    <Badge value={c.outcome} />
                  </div>
                ))}
              </div>
              <h3 className="drawer-section">Evidence references</h3>
              {evidence.error ? (
                <p className="muted">{evidence.error}</p>
              ) : (
                <div className="evidence-list">
                  {evidence.data?.references.length ? (
                    evidence.data.references.map((ref, i) => (
                      <div key={i}>
                        Finding {ref.finding_ordinal}{" "}
                        <code title={ref.event_id}>{short(ref.event_id)}</code>
                      </div>
                    ))
                  ) : (
                    <p className="muted">No additional references returned.</p>
                  )}
                </div>
              )}
              <h3 className="drawer-section">Human review</h3>
              <p className="muted small-text">
                A review is appended separately. The automated verdict remains
                unchanged.
              </p>
              <div className="review-form">
                <select
                  aria-label="Review decision"
                  value={decision}
                  onChange={(e) => setDecision(e.target.value)}
                >
                  <option value="confirmed">Confirmed</option>
                  <option value="dismissed">Dismissed</option>
                  <option value="needs_review">Needs review</option>
                </select>
                <button
                  className="button primary"
                  disabled={busy}
                  onClick={save}
                >
                  {busy ? "Saving…" : "Record decision"}
                </button>
              </div>
              {history.error ? (
                <p className="muted">{history.error}</p>
              ) : history.data?.reviews.length ? (
                history.data.reviews.map((r) => (
                  <div className="review-history" key={r.review_id}>
                    <span>
                      <b>{pretty(r.decision)}</b> by {r.reviewer}
                    </span>
                    <small>{date(r.created_at)}</small>
                  </div>
                ))
              ) : (
                <p className="muted small-text">No review history yet.</p>
              )}
              {history.data?.next_offset != null && (
                <p className="muted small-text">
                  Additional history is available through the API.
                </p>
              )}
              <div className="audit-note">
                <Shield size={16} /> Audit trail reference:{" "}
                {short(a.audit_trail_ref)}. Records are not independently
                tamper-proof.
              </div>
            </div>
          )
        )}
      </aside>
    </div>
  );
}

function Policies({ api, refresh }: { api: ApiClient; refresh: number }) {
  const active = useRemote((s) => api.activePolicy(s), [api, refresh]);
  const versions = useRemote((s) => api.policies(s), [api, refresh]);
  const [chosen, setChosen] = useState<Policy | null>(null);
  const [selectionError, setSelectionError] = useState('');
  const policy = chosen || active.data;
  async function select(p: Policy) {
    try {
      setChosen(await api.policy(p.policy_id, p.version));
      setSelectionError('');
    } catch (error) {
      setSelectionError((error as Error).message);
    }
  }
  return (
    <>
      <div className="context-strip">
        <div className="context-icon">
          <ShieldCheck size={19} />
        </div>
        <div>
          <strong>Policy snapshots are read-only</strong>
          <p>
            Rules are loaded from the configured policy or an available
            persisted version.
          </p>
        </div>
        <span className="pill">NO POLICY EDITS</span>
      </div>
      {selectionError && <Notice kind="error">{selectionError}</Notice>}
      {active.loading ? (
        <Loading />
      ) : active.error ? (
        <ErrorBox error={active.error} onRetry={active.refresh} />
      ) : (
        <>
          <div className="policy-summary">
            <div>
              <span className="eyebrow">
                {chosen ? "HISTORICAL SNAPSHOT" : "ACTIVE POLICY"}
              </span>
              <h2>{policy?.policy_id}</h2>
              <p>
                Version {policy?.version} · {policy?.policy?.rules.length ?? 0}{" "}
                configured rules
              </p>
            </div>
            <span className="pill">{chosen ? "HISTORICAL" : "ACTIVE"}</span>
          </div>
          <div className="fingerprint">
            <span>POLICY FINGERPRINT</span>
            <code>{policy?.fingerprint}</code>
          </div>
          <div className="policy-layout">
            <Panel
              title="Safety rules"
              subtitle="Configured deterministic and semantic checks"
            >
              {policy?.policy?.rules.map((rule) => (
                <div className="rule-row" key={rule.id}>
                  <span
                    className={`rule-icon ${rule.kind === "semantic_candidate" ? "semantic" : ""}`}
                  >
                    {rule.kind === "semantic_candidate" ? (
                      <ShieldQuestion size={17} />
                    ) : (
                      <ShieldCheck size={17} />
                    )}
                  </span>
                  <div>
                    <div className="rule-title">
                      <b>{rule.name}</b>
                      <span className="rule-id">{rule.id}</span>
                    </div>
                    <p>{rule.description}</p>
                    <small>
                      {rule.kind === "semantic_candidate"
                        ? "SEMANTIC REVIEW"
                        : "DETERMINISTIC"}{" "}
                      · {pretty(rule.severity)}
                      {rule.categories?.length
                        ? ` · ${rule.categories.join(", ")}`
                        : ""}
                    </small>
                  </div>
                </div>
              ))}
            </Panel>
            <div>
              <Panel
                title="Available snapshots"
                subtitle="Versions persisted for this tenant"
              >
                <button className="snapshot" onClick={() => setChosen(null)}>
                  <span>
                    <b>Active snapshot</b>
                    <small>{active.data?.version}</small>
                  </span>
                  <ChevronRight size={16} />
                </button>
                {versions.data?.items.map((p) => (
                  <button
                    className="snapshot"
                    key={`${p.policy_id}-${p.version}`}
                    onClick={() => select(p)}
                  >
                    <span>
                      <b>{p.policy_id}</b>
                      <small>v{p.version}</small>
                    </span>
                    <ChevronRight size={16} />
                  </button>
                ))}
                {versions.error && <p className="muted">{versions.error}</p>}
              </Panel>
              <div className="explain-card">
                <ShieldCheck size={19} />
                <b>Speech coverage</b>
                <p>
                  Conversational checks require authenticated capture coverage.
                  Missing or unverified coverage requires review unless a
                  confirmed violation takes precedence.
                </p>
              </div>
            </div>
          </div>
        </>
      )}
    </>
  );
}
function Analytics({ api, refresh }: { api: ApiClient; refresh: number }) {
  const data = useRemote((s) => api.benchmarks(s), [api, refresh]);
  const runs = data.data?.runs || {};
  const d = runs.distinct_100k,
    mixed = runs.mixed_100k;
  const bars = [1, 2, 4, 8].flatMap((n) => {
    const rate = runs[`worker_${n}`]?.rates_per_second?.completed_audits;
    return rate == null
      ? []
      : [{ workers: `${n} worker${n === 1 ? "" : "s"}`, rate }];
  });
  return (
    <>
      <Notice>
        Historical synthetic results from saved benchmark files. They are not
        live metrics or a production capacity guarantee.
      </Notice>
      {data.loading ? (
        <Loading />
      ) : data.error ? (
        <ErrorBox error={data.error} onRetry={data.refresh} />
      ) : !d ? (
        <Empty
          title="Benchmark unavailable"
          description="The recorded artifact could not be loaded."
        />
      ) : (
        <>
          <div className="stat-grid">
            <Stat
              icon={FileCheck2}
              label="Distinct audits"
              value={num(d.summary?.completed)}
              caption="Committed synthetic reports"
              tone="mint"
            />
            <Stat
              icon={Zap}
              label="Completed throughput"
              value={d.rates_per_second?.completed_audits?.toFixed(2) || "—"}
              caption="Audits per second"
              tone="blue"
            />
            <Stat
              icon={Clock3}
              label="P95 latency"
              value={ms(d.database?.end_to_end_seconds?.p95)}
              caption="Accepted to completion"
              tone="amber"
            />
            <Stat
              icon={Database}
              label="Database size"
              value={
                d.database?.file_bytes?.database
                  ? `${(d.database.file_bytes.database / 1e9).toFixed(2)} GB`
                  : "—"
              }
              caption="Final SQLite file"
              tone="rose"
            />
          </div>
          <div className="overview-grid">
            <Panel
              title="Worker comparison"
              subtitle="Recorded first 1,000-submission trial"
            >
              {bars.length ? <div className="chart tall">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={bars}>
                    <CartesianGrid
                      vertical={false}
                      stroke="#283140"
                      strokeDasharray="3 5"
                    />
                    <XAxis
                      dataKey="workers"
                      tickLine={false}
                      axisLine={false}
                      stroke="#8592a3"
                      fontSize={11}
                    />
                    <YAxis
                      tickLine={false}
                      axisLine={false}
                      stroke="#8592a3"
                      fontSize={11}
                    />
                    <Tooltip
                      contentStyle={{
                        background: "#17202d",
                        border: "1px solid #344051",
                      }}
                    />
                    <Bar
                      dataKey="rate"
                      isAnimationActive={false}
                      name="Completed audits / sec"
                      fill="#64d8ae"
                      radius={[4, 4, 0, 0]}
                      maxBarSize={48}
                    />
                  </BarChart>
                </ResponsiveContainer>
              </div> : <Empty title="Worker comparison unavailable" description="No saved worker results were found." />}
            </Panel>
            <Panel
              title="Latency profile"
              subtitle="100,000 distinct synthetic audits"
            >
              <div className="metric-list">
                {["p50", "p95", "p99"].map((k) => (
                  <div key={k}>
                    <span>{k.toUpperCase()} end-to-end</span>
                    <strong>{ms(d.database?.end_to_end_seconds?.[k])}</strong>
                  </div>
                ))}
                <div>
                  <span>Peak working set</span>
                  <strong>
                    {d.memory?.peak_working_set_bytes
                      ? `${(d.memory.peak_working_set_bytes / 1e6).toFixed(1)} MB`
                      : "—"}
                  </strong>
                </div>
                <div>
                  <span>CPU · one core</span>
                  <strong>{d.cpu?.one_core_percent?.toFixed(1) ?? "—"}%</strong>
                </div>
                <div>
                  <span>Review-required rate</span>
                  <strong>
                    {d.human_review_rate != null
                      ? `${(100 * d.human_review_rate).toFixed(1)}%`
                      : "—"}
                  </strong>
                </div>
                <div>
                  <span>Hypothetical reviewers / day</span>
                  <strong>{d.human_review_rate != null ? num(Math.ceil(100000 * d.human_review_rate * 5 / (60 * 6))) : 'Unavailable'}</strong>
                </div>
              </div>
              <p className="panel-footnote">Illustration: 100,000 calls/day, five minutes per review and six productive hours per reviewer. Not a staffing estimate.</p>
            </Panel>
          </div>
          <div className="overview-grid">
            <Panel
              title="Scale & workload"
              subtitle="Observed run configuration"
            >
              <div className="metric-list">
                <div>
                  <span>100k / day · required mean</span>
                  <strong>{(100000 / 86400).toFixed(2)} /s</strong>
                </div>
                <div>
                  <span>100k / 8 hours · required mean</span>
                  <strong>{(100000 / 28800).toFixed(2)} /s</strong>
                </div>
                <div>
                  <span>1m / day · projected mean</span>
                  <strong>{(1000000 / 86400).toFixed(2)} /s</strong>
                </div>
                <div>
                  <span>Dataset seed</span>
                  <strong>{d.configuration?.seed}</strong>
                </div>
                <div>
                  <span>Queue / workers</span>
                  <strong>
                    {d.configuration?.capacity} / {d.configuration?.workers}
                  </strong>
                </div>
                <div>
                  <span>Expected mismatches</span>
                  <strong>{num(d.summary?.mismatches)}</strong>
                </div>
                <div>
                  <span>Final storage / completed audit</span>
                  <strong>{d.database?.file_bytes?.database && d.database.reports ? `${(d.database.file_bytes.database / d.database.reports / 1000).toFixed(1)} KB` : 'Unavailable'}</strong>
                </div>
              </div>
              <p className="panel-footnote">
                The 10× figure is arithmetic, not a one-million-call test.
              </p>
            </Panel>
            <Panel
              title="Stress & recovery"
              subtitle="Other saved observations"
            >
              <div className="metric-list">
                <div>
                  <span>Capacity-one backpressure retries</span>
                  <strong>
                    {num(runs.burst?.summary?.backpressure_retries)}
                  </strong>
                </div>
                <div>
                  <span>Injected-failure attempts</span>
                  <strong>{num(runs.fault?.injected_failure_attempts)}</strong>
                </div>
                <div>
                  <span>Observed lease recovery</span>
                  <strong>
                    {ms(runs.fault?.recovery_seconds_after_pool_start)}
                  </strong>
                </div>
                <div>
                  <span>Mixed 100k committed reports</span>
                  <strong>{num(mixed?.database?.reports)}</strong>
                </div>
                <div>
                  <span>Mixed duplicates / rejected</span>
                  <strong>{num(mixed?.summary?.duplicate_submissions)} / {num(mixed?.summary?.rejected)}</strong>
                </div>
                <div>
                  <span>Normal / adversarial review rates</span>
                  <strong>{runs.normal?.human_review_rate != null ? `${(100 * runs.normal.human_review_rate).toFixed(1)}%` : '—'} / {runs.adversarial?.human_review_rate != null ? `${(100 * runs.adversarial.human_review_rate).toFixed(1)}%` : '—'}</strong>
                </div>
                <div>
                  <span>Mixed elapsed wall time</span>
                  <strong>
                    {mixed?.summary?.elapsed_seconds
                      ? `${(mixed.summary.elapsed_seconds / 3600).toFixed(2)} h`
                      : "—"}
                  </strong>
                </div>
              </div>
              <Notice kind="warning">
                Mixed-run wall time includes host sleep and hibernation; it is
                not a clean throughput comparison.
              </Notice>
            </Panel>
          </div>
          <Panel
            title="Reproducibility"
            subtitle="Recorded workload and environment"
          >
            <div className="detail-grid analytics-meta">
              <div>
                <span>DATASET FINGERPRINT</span>
                <code>{d.summary?.dataset_sha256}</code>
              </div>
              <div>
                <span>POLICY FINGERPRINT</span>
                <code>{d.configuration?.policy_fingerprint}</code>
              </div>
              <div>
                <span>MIXED DATASET FINGERPRINT</span>
                <code>{mixed?.summary?.dataset_sha256 ?? 'Unavailable'}</code>
              </div>
              <div>
                <span>DISTINCT SCENARIO WEIGHTS</span>
                <code>{d.configuration?.weights ? Object.entries(d.configuration.weights).map(([name, weight]) => `${name}: ${weight}`).join(' · ') : 'Unavailable'}</code>
              </div>
              <div>
                <span>CPU</span>
                <b>{d.environment?.cpu_model}</b>
              </div>
              <div>
                <span>RUNTIME</span>
                <b>
                  {d.environment?.os} · SQLite {d.environment?.sqlite}
                </b>
              </div>
            </div>
          </Panel>
        </>
      )}
    </>
  );
}
function Lab({
  api,
  session,
  refresh,
  openAudit,
  notify,
}: {
  api: ApiClient;
  session: Session;
  refresh: number;
  openAudit: (id: string) => void;
  notify: (s: string) => void;
}) {
  const options = useRemote<DemoOptions>((s) => api.options(s), [api, refresh]);
  const [count, setCount] = useState(3);
  const [seed, setSeed] = useState(104);
  const [profile, setProfile] = useState("normal");
  const [scenario, setScenario] = useState("");
  const [result, setResult] = useState<DemoResult | null>(null);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [verdicts, setVerdicts] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    if (!result?.job_ids.length) return;
    let active = true;
    let attempts = 0;
    let timer: number | undefined;
    let ctrl = new AbortController();
    const poll = async () => {
      try {
        const found = await Promise.all(
          result.job_ids.map((id) => api.job(id, ctrl.signal)),
        );
        if (!active) return;
        setJobs(found);
        if (
          found.every((j) => j.state === "COMPLETED" || j.state === "FAILED")
        ) {
          if (session.role === "admin") {
            const reports = await Promise.all(found.filter((j) => j.audit_id).map(async (j) =>
              [j.job_id, (await api.audit(j.audit_id!, ctrl.signal)).status] as const));
            if (active) setVerdicts(Object.fromEntries(reports));
          }
          if (active) setBusy(false);
          return;
        }
        if (++attempts >= 60) {
          setBusy(false);
          setError(
            "Polling stopped after two minutes. Jobs may still be running; inspect them in the API.",
          );
          return;
        }
        timer = window.setTimeout(poll, 2000);
      } catch (e) {
        if (active && (e as Error).name !== "AbortError") {
          setBusy(false);
          setError((e as Error).message);
        }
      }
    };
    poll();
    return () => {
      active = false;
      ctrl.abort();
      if (timer) window.clearTimeout(timer);
    };
  }, [api, result, session.role]);
  async function start(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    setBusy(true);
    setResult(null);
    setJobs([]);
    setVerdicts({});
    try {
      const r = await api.run({
        count,
        seed,
        profile,
        scenario: scenario || null,
      });
      setResult(r);
      if (!r.job_ids.length) setBusy(false);
      notify("Synthetic workload submitted");
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }
  const done = jobs.filter((j) => j.state === "COMPLETED").length,
    failed = jobs.filter((j) => j.state === "FAILED").length;
  return (
    <>
      <div className="context-strip">
        <div className="context-icon">
          <FlaskConical size={19} />
        </div>
        <div>
          <strong>Safe, bounded simulation</strong>
          <p>
            Signed synthetic fixtures run through the real persistent worker
            pipeline.
          </p>
        </div>
        <span className="pill">MAX 20 CALLS</span>
      </div>
      {!session.demo_enabled && (
        <Notice kind="warning">
          The synthetic lab is disabled. Start the local backend with
          VOICEGUARD_DEMO_MODE=1.
        </Notice>
      )}
      {session.role === "reviewer" && (
        <Notice>Workload submission requires an ingest or admin role.</Notice>
      )}
      {options.error && session.demo_enabled && session.role !== "reviewer" && (
        <ErrorBox error={options.error} onRetry={options.refresh} />
      )}
      <div className="lab-layout">
        <Panel
          title="Configure workload"
          subtitle="Choose a profile or a single synthetic scenario"
        >
          <form onSubmit={start} className="lab-form">
            <label>
              Workload profile
              <select
                value={profile}
                onChange={(e) => setProfile(e.target.value)}
              >
                {(options.data?.profiles || ["normal"]).map((p) => (
                  <option key={p} value={p}>
                    {pretty(p)}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Scenario override <span>optional</span>
              <select
                value={scenario}
                onChange={(e) => setScenario(e.target.value)}
              >
                <option value="">Use profile mix</option>
                {options.data?.scenarios.map((s) => (
                  <option key={s} value={s}>
                    {pretty(s)}
                  </option>
                ))}
              </select>
            </label>
            <div className="form-grid">
              <label>
                Number of calls
                <input
                  type="number"
                  min={1}
                  max={20}
                  required
                  value={count}
                  onChange={(e) => setCount(Number(e.target.value))}
                />
              </label>
              <label>
                Random seed
                <input
                  type="number"
                  min={0}
                  max={1000000000}
                  required
                  value={seed}
                  onChange={(e) => setSeed(Number(e.target.value))}
                />
              </label>
            </div>
            <button
              className="button primary wide"
              disabled={
                busy ||
                !session.demo_enabled ||
                session.role === "reviewer" ||
                !options.data
              }
            >
              <Zap size={16} />
              {busy ? "Processing workload…" : "Run synthetic workload"}
            </button>
          </form>
          {error && <Notice kind="error">{error}</Notice>}
        </Panel>
        <Panel
          title="Workload progress"
          subtitle="Acceptance and completed audits are distinct"
        >
          {!result ? (
            <Empty
              title="Ready when you are"
              description="Configure a small workload to see real job progress here."
            />
          ) : (
            <>
              <div className="progress-heading">
                <strong>
                  {done} <span>/ {result.accepted}</span>
                </strong>
                <span>completed audits</span>
              </div>
              <div className="progress-track">
                <div
                  style={{
                    width: `${result.accepted ? (100 * done) / result.accepted : 0}%`,
                  }}
                />
              </div>
              <div className="lab-counts">
                <div>
                  <span>Accepted</span>
                  <b>{result.accepted}</b>
                </div>
                <div>
                  <span>Rejected</span>
                  <b>{result.rejected}</b>
                </div>
                <div>
                  <span>Backpressure</span>
                  <b>{result.backpressure}</b>
                </div>
                <div>
                  <span>Failed</span>
                  <b>{failed}</b>
                </div>
              </div>
              {result.duplicates > 0 && <p className="panel-footnote">{result.duplicates} duplicate submissions returned existing jobs.</p>}
              {jobs.map((j) => (
                <div className="job-row" key={j.job_id}>
                  <span>
                    <i
                      className={`dot ${j.state === "COMPLETED" ? "green" : "yellow"}`}
                    />
                    <code>{short(j.job_id)}</code>
                  </span>
                  <span>{verdicts[j.job_id] ? <Badge value={verdicts[j.job_id]} /> : pretty(j.state)}</span>
                  {j.audit_id && session.role === "admin" && (
                    <button
                      className="text-link"
                      onClick={() => openAudit(j.audit_id!)}
                    >
                      View report <ArrowRight size={13} />
                    </button>
                  )}
                </div>
              ))}
              {session.role === "ingest" && (
                <p className="muted small-text">
                  Report inspection requires a reviewer or admin credential.
                </p>
              )}
            </>
          )}
        </Panel>
      </div>
    </>
  );
}
function Health({
  api,
  session,
  refresh,
}: {
  api: ApiClient;
  session: Session;
  refresh: number;
}) {
  const health = useRemote((s) => api.health(s), [api, refresh], 10000);
  const metrics = useRemote((s) => api.metrics(s), [api, refresh], 10000);
  const m = metrics.data?.persistent;
  return (
    <>
      <div className="stat-grid">
        <Stat
          icon={Activity}
          label="API readiness"
          value={health.data ? "Ready" : "Unavailable"}
          caption="Backend and database check"
          tone="mint"
        />
        <Stat
          icon={Zap}
          label="Active workers"
          value={num(metrics.data?.process_local.active_workers)}
          caption="Current process only"
          tone="blue"
        />
        <Stat
          icon={Clock3}
          label="Queued jobs"
          value={num(m?.queue_depth)}
          caption="Pending + retry pending"
          tone="amber"
        />
        <Stat
          icon={AlertCircle}
          label="Failed jobs"
          value={num(m?.failed_jobs)}
          caption="Durable job state"
          tone="rose"
        />
      </div>
      {health.error && (
        <ErrorBox error={health.error} onRetry={health.refresh} />
      )}{" "}
      {session.role !== "admin" && (
        <Notice>Worker and queue metrics require an admin credential.</Notice>
      )}
      <Panel title="Service status" subtitle="Current local service checks">
        <div className="metric-list">
          <div>
            <span>Readiness endpoint</span>
            <strong>{health.data?.status || "Unavailable"}</strong>
          </div>
          <div>
            <span>Processing jobs</span>
            <strong>{num(m?.processing_jobs)}</strong>
          </div>
          <div>
            <span>Durable retries</span>
            <strong>{num(m?.retries)}</strong>
          </div>
          <div>
            <span>Median / P95 / P99</span>
            <strong>
              {ms(m?.latency_seconds.p50)} / {ms(m?.latency_seconds.p95)} /{" "}
              {ms(m?.latency_seconds.p99)}
            </strong>
          </div>
          <div>
            <span>Storage free space</span>
            <strong>Unavailable</strong>
          </div>
        </div>
        <p className="panel-footnote">
          Readiness verifies database access and worker liveness. SQLite data is
          not encrypted; audit trails are not independently tamper-proof.
        </p>
      </Panel>
    </>
  );
}
