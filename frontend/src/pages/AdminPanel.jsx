import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, formatApiError } from "../lib/api";
import { useAuth } from "../context/AuthContext";
import { toast } from "sonner";
import { ShieldCheck, ArrowLeft, CheckCircle, XCircle } from "@phosphor-icons/react";

export default function AdminPanel() {
  const { user, loading } = useAuth();
  const navigate = useNavigate();

  const [config, setConfig] = useState(null);
  const [stats, setStats] = useState(null);
  const [oddsKey, setOddsKey] = useState("");
  const [stripeKey, setStripeKey] = useState("");

  const [form, setForm] = useState({
    category: "Soccer",
    league: "",
    icon: "⚽",
    question: "",
    home_team: "",
    away_team: "",
    starts_at: new Date(Date.now() + 24 * 3600 * 1000).toISOString().slice(0, 16),
    initial_yes_probability: 0.5,
  });

  const [markets, setMarkets] = useState([]);

  useEffect(() => {
    if (loading) return;
    if (!user || user === false || user.role !== "admin") {
      navigate("/");
    }
  }, [user, loading, navigate]);

  const loadAll = async () => {
    try {
      const [c, s, m] = await Promise.all([
        api.get("/admin/config"),
        api.get("/admin/stats"),
        api.get("/markets?limit=50&status=all"),
      ]);
      setConfig(c.data); setStats(s.data); setMarkets(m.data.markets);
    } catch (e) { /* ignore */ }
  };
  useEffect(() => { if (user?.role === "admin") loadAll(); }, [user]); // eslint-disable-line

  const saveConfig = async (patch) => {
    try {
      await api.post("/admin/config", patch);
      toast.success("Config saved");
      loadAll();
    } catch (e) { toast.error(formatApiError(e?.response?.data?.detail)); }
  };

  const createMarket = async (e) => {
    e.preventDefault();
    try {
      const payload = { ...form, initial_yes_probability: Number(form.initial_yes_probability),
        starts_at: new Date(form.starts_at).toISOString() };
      await api.post("/admin/markets", payload);
      toast.success("Market created");
      setForm({ ...form, question: "", home_team: "", away_team: "" });
      loadAll();
    } catch (e) { toast.error(formatApiError(e?.response?.data?.detail)); }
  };

  const resolve = async (id, outcome) => {
    try {
      const { data } = await api.post(`/admin/markets/${id}/resolve`, { outcome });
      toast.success(`Resolved. Paid ${data.winners_paid} winners · $${data.total_payout}`);
      loadAll();
    } catch (e) { toast.error(formatApiError(e?.response?.data?.detail)); }
  };

  const sync = async () => {
    try {
      const { data } = await api.post("/admin/sync-odds");
      toast.success(`Synced. ${data.new_markets} new markets`);
      loadAll();
    } catch (e) { toast.error(formatApiError(e?.response?.data?.detail)); }
  };

  if (loading || !user || user.role !== "admin") {
    return <div className="p-8 text-zinc-500 font-mono">Checking admin…</div>;
  }

  return (
    <div className="min-h-screen bg-black text-white overflow-y-auto" data-testid="admin-panel">
      <div className="border-b border-zinc-800 px-6 h-14 flex items-center justify-between sticky top-0 bg-black z-10">
        <div className="flex items-center gap-3">
          <Link to="/" className="flex items-center gap-1.5 text-zinc-500 hover:text-white text-xs uppercase tracking-wider" data-testid="admin-back-link">
            <ArrowLeft size={14} weight="bold" /> Terminal
          </Link>
          <span className="text-zinc-800">|</span>
          <div className="flex items-center gap-2">
            <ShieldCheck weight="bold" className="text-[#F59E0B]" />
            <h1 className="font-heading uppercase font-black tracking-tight">Admin Control</h1>
          </div>
        </div>
      </div>

      <div className="p-6 max-w-6xl mx-auto space-y-6">
        {/* stats */}
        {stats && (
          <div className="grid grid-cols-2 sm:grid-cols-5 gap-0 border border-zinc-800">
            {[
              ["Users", stats.users],
              ["Open Mkts", stats.markets_open],
              ["Resolved", stats.markets_resolved],
              ["Trades", stats.trades],
              ["Volume", `$${stats.total_volume.toFixed(2)}`],
            ].map(([l, v], i) => (
              <div key={i} className="p-4 border-r last:border-r-0 border-zinc-800">
                <div className="panel-title mb-1">{l}</div>
                <div className="font-mono text-xl font-bold" data-testid={`admin-stat-${i}`}>{v}</div>
              </div>
            ))}
          </div>
        )}

        {/* config */}
        <div className="border border-zinc-800">
          <div className="px-4 h-10 border-b border-zinc-800 flex items-center">
            <span className="panel-title">Integrations</span>
          </div>
          <div className="p-4 space-y-4">
            <Row label="The Odds API Key"
                 value={config?.odds_api_key_set ? `SET · ${config.odds_api_key_masked}` : "NOT SET"}
                 valueOk={config?.odds_api_key_set}>
              <div className="flex items-center gap-2">
                <input
                  type="text"
                  value={oddsKey}
                  onChange={(e) => setOddsKey(e.target.value)}
                  placeholder="Paste Odds API key"
                  data-testid="admin-odds-key-input"
                  className="flex-1 h-9 bg-black border border-zinc-800 px-2 font-mono text-xs focus:border-zinc-500 outline-none"
                />
                <button
                  onClick={() => { saveConfig({ odds_api_key: oddsKey }); setOddsKey(""); }}
                  data-testid="admin-odds-save-button"
                  className="h-9 px-3 bg-[#00E676] text-black font-bold text-xs uppercase tracking-wider"
                >Save</button>
                <button
                  onClick={sync}
                  data-testid="admin-odds-sync-button"
                  className="h-9 px-3 border border-zinc-800 hover:border-[#F59E0B] text-[#F59E0B] text-xs uppercase tracking-wider font-bold"
                >Sync Now</button>
              </div>
            </Row>

            <Row label="Stripe (Card Payments)"
                 value={config?.stripe_enabled ? "ENABLED" : "DISABLED"}
                 valueOk={config?.stripe_enabled}>
              <div className="flex items-center gap-2">
                <button
                  onClick={() => saveConfig({ stripe_enabled: !config?.stripe_enabled })}
                  data-testid="admin-stripe-toggle-button"
                  className={`h-9 px-3 font-bold text-xs uppercase tracking-wider ${
                    config?.stripe_enabled ? "bg-[#FF3B30] text-white" : "bg-[#00E676] text-black"
                  }`}
                >
                  {config?.stripe_enabled ? "Disable" : "Enable"}
                </button>
                <input
                  type="text"
                  value={stripeKey}
                  onChange={(e) => setStripeKey(e.target.value)}
                  placeholder={config?.stripe_api_key_set ? `Set · ${config.stripe_api_key_masked}` : "sk_test_..."}
                  data-testid="admin-stripe-key-input"
                  className="flex-1 h-9 bg-black border border-zinc-800 px-2 font-mono text-xs focus:border-zinc-500 outline-none"
                />
                <button
                  onClick={() => { saveConfig({ stripe_api_key: stripeKey }); setStripeKey(""); }}
                  data-testid="admin-stripe-save-button"
                  className="h-9 px-3 border border-zinc-800 hover:border-zinc-500 text-xs uppercase tracking-wider"
                >Save Key</button>
              </div>
            </Row>

            <Row label="AI Analysis (Claude 4.5)"
                 value={config?.ai_enabled ? "ENABLED" : "DISABLED"}
                 valueOk={config?.ai_enabled}>
              <button
                onClick={() => saveConfig({ ai_enabled: !config?.ai_enabled })}
                data-testid="admin-ai-toggle-button"
                className={`h-9 px-3 font-bold text-xs uppercase tracking-wider ${
                  config?.ai_enabled ? "bg-[#FF3B30] text-white" : "bg-[#00E676] text-black"
                }`}
              >
                {config?.ai_enabled ? "Disable" : "Enable"}
              </button>
            </Row>
          </div>
        </div>

        {/* manual create */}
        <form onSubmit={createMarket} className="border border-zinc-800" data-testid="admin-create-form">
          <div className="px-4 h-10 border-b border-zinc-800 flex items-center">
            <span className="panel-title">Create Manual Market</span>
          </div>
          <div className="p-4 grid grid-cols-2 md:grid-cols-4 gap-3">
            <Inp label="Category" value={form.category} onChange={(v) => setForm({ ...form, category: v })} id="category" />
            <Inp label="League" value={form.league} onChange={(v) => setForm({ ...form, league: v })} id="league" />
            <Inp label="Icon" value={form.icon} onChange={(v) => setForm({ ...form, icon: v })} id="icon" />
            <Inp label="Initial YES%" type="number" step="0.01" value={form.initial_yes_probability}
                 onChange={(v) => setForm({ ...form, initial_yes_probability: v })} id="prob" />
            <Inp label="Home Team" value={form.home_team} onChange={(v) => setForm({ ...form, home_team: v })} id="home" />
            <Inp label="Away Team" value={form.away_team} onChange={(v) => setForm({ ...form, away_team: v })} id="away" />
            <Inp label="Starts At" type="datetime-local" value={form.starts_at}
                 onChange={(v) => setForm({ ...form, starts_at: v })} id="starts" />
            <Inp label="Question" value={form.question} onChange={(v) => setForm({ ...form, question: v })} id="question" className="col-span-2 md:col-span-2" />
            <button type="submit" data-testid="admin-create-submit"
                    className="col-span-2 md:col-span-1 h-9 bg-[#00E676] text-black font-bold uppercase tracking-wider text-xs">
              Create Market
            </button>
          </div>
        </form>

        {/* markets */}
        <div className="border border-zinc-800">
          <div className="px-4 h-10 border-b border-zinc-800 flex items-center justify-between">
            <span className="panel-title">Markets ({markets.length})</span>
          </div>
          <div className="divide-y divide-zinc-800" data-testid="admin-markets-list">
            {markets.map((m) => (
              <div key={m.id} className="p-3 flex items-center justify-between gap-4">
                <div className="min-w-0">
                  <div className="text-xs">{m.icon} <span className="text-zinc-500 uppercase tracking-wider">{m.league}</span> · <span className="text-white">{m.question}</span></div>
                  <div className="font-mono text-[10px] text-zinc-500 mt-1">
                    YES {(m.yes_price * 100).toFixed(0)}¢ · NO {(m.no_price * 100).toFixed(0)}¢ · VOL ${m.volume.toFixed(2)} · {m.trades_count} trades · {m.status.toUpperCase()}{m.outcome ? ` (${m.outcome})` : ""}
                  </div>
                </div>
                {m.status === "open" && (
                  <div className="flex items-center gap-1 shrink-0">
                    <button onClick={() => resolve(m.id, "YES")} data-testid={`admin-resolve-yes-${m.id}`}
                            className="h-8 px-2 bg-[#00E676] text-black text-[11px] font-bold uppercase tracking-wider flex items-center gap-1">
                      <CheckCircle size={12} weight="bold" /> YES
                    </button>
                    <button onClick={() => resolve(m.id, "NO")} data-testid={`admin-resolve-no-${m.id}`}
                            className="h-8 px-2 bg-[#FF3B30] text-white text-[11px] font-bold uppercase tracking-wider flex items-center gap-1">
                      <XCircle size={12} weight="bold" /> NO
                    </button>
                  </div>
                )}
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}

function Row({ label, value, valueOk, children }) {
  return (
    <div className="border border-zinc-800 p-3 bg-[#0A0A0A]">
      <div className="flex items-center justify-between mb-2">
        <span className="panel-title">{label}</span>
        <span className={`font-mono text-xs font-bold ${valueOk ? "text-[#00E676]" : "text-[#FF3B30]"}`}>{value}</span>
      </div>
      {children}
    </div>
  );
}
function Inp({ label, value, onChange, type = "text", step, id, className = "" }) {
  return (
    <label className={`flex flex-col ${className}`}>
      <span className="text-[10px] uppercase tracking-[0.15em] text-zinc-500 mb-1">{label}</span>
      <input
        type={type} step={step} value={value}
        onChange={(e) => onChange(e.target.value)}
        data-testid={`admin-input-${id}`}
        className="h-9 bg-black border border-zinc-800 px-2 font-mono text-xs focus:border-zinc-500 outline-none text-white"
      />
    </label>
  );
}
