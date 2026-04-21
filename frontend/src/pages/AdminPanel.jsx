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
  const [keys, setKeys] = useState({});

  const setKey = (k, v) => setKeys((prev) => ({ ...prev, [k]: v }));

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
          <div className="px-4 h-10 border-b border-zinc-800 flex items-center justify-between">
            <span className="panel-title">Integrations · Add/Update API Keys</span>
            <span className="text-[10px] font-mono text-zinc-500">
              Stripe keys, WalletConnect, RPC URLs & more
            </span>
          </div>
          <div className="p-4 grid grid-cols-1 lg:grid-cols-2 gap-3">

            <KeyField
              id="odds_api_key"
              label="The Odds API Key"
              help="Get free key at the-odds-api.com (500 req/mo)"
              valueMasked={config?.odds_api_key_masked}
              valueSet={config?.odds_api_key_set}
              input={keys.odds_api_key || ""}
              onChange={(v) => setKey("odds_api_key", v)}
              onSave={() => { saveConfig({ odds_api_key: keys.odds_api_key }); setKey("odds_api_key", ""); }}
              extra={<button onClick={sync} data-testid="admin-odds-sync-button"
                className="h-9 px-3 border border-zinc-800 hover:border-[#F59E0B] text-[#F59E0B] text-xs uppercase tracking-wider font-bold">Sync Now</button>}
            />

            <KeyField
              id="walletconnect_project_id"
              label="WalletConnect Project ID"
              help="cloud.reown.com (ex-walletconnect) — free tier"
              valueMasked={config?.walletconnect_project_id_masked}
              valueSet={config?.walletconnect_project_id_set}
              input={keys.walletconnect_project_id || ""}
              onChange={(v) => setKey("walletconnect_project_id", v)}
              onSave={() => { saveConfig({ walletconnect_project_id: keys.walletconnect_project_id }); setKey("walletconnect_project_id", ""); }}
            />

            <KeyField
              id="polygon_rpc_url"
              label="Polygon RPC URL"
              help="alchemy.com / infura.io — for deposit listener"
              valueMasked={config?.polygon_rpc_url_masked}
              valueSet={config?.polygon_rpc_url_set}
              input={keys.polygon_rpc_url || ""}
              onChange={(v) => setKey("polygon_rpc_url", v)}
              onSave={() => { saveConfig({ polygon_rpc_url: keys.polygon_rpc_url }); setKey("polygon_rpc_url", ""); }}
            />

            <KeyField
              id="base_rpc_url"
              label="Base RPC URL"
              help="alchemy.com — base-mainnet endpoint"
              valueMasked={config?.base_rpc_url_masked}
              valueSet={config?.base_rpc_url_set}
              input={keys.base_rpc_url || ""}
              onChange={(v) => setKey("base_rpc_url", v)}
              onSave={() => { saveConfig({ base_rpc_url: keys.base_rpc_url }); setKey("base_rpc_url", ""); }}
            />

            <KeyField
              id="solana_rpc_url"
              label="Solana RPC URL"
              help="helius.xyz / quicknode — mainnet-beta"
              valueMasked={config?.solana_rpc_url_masked}
              valueSet={config?.solana_rpc_url_set}
              input={keys.solana_rpc_url || ""}
              onChange={(v) => setKey("solana_rpc_url", v)}
              onSave={() => { saveConfig({ solana_rpc_url: keys.solana_rpc_url }); setKey("solana_rpc_url", ""); }}
            />

            <KeyField
              id="live_scores_api_key"
              label="Live Scores API Key (optional)"
              help="Alt provider — defaults to Odds API /scores"
              valueMasked={config?.live_scores_api_key_masked}
              valueSet={config?.live_scores_api_key_set}
              input={keys.live_scores_api_key || ""}
              onChange={(v) => setKey("live_scores_api_key", v)}
              onSave={() => { saveConfig({ live_scores_api_key: keys.live_scores_api_key }); setKey("live_scores_api_key", ""); }}
            />
          </div>

          {/* Stripe block */}
          <div className="border-t border-zinc-800 p-4 bg-black/40">
            <div className="flex items-center justify-between mb-3">
              <span className="panel-title">Stripe · Card Payments</span>
              <div className="flex items-center gap-2">
                <span className={`font-mono text-xs font-bold ${config?.stripe_enabled ? "text-[#00E676]" : "text-[#FF3B30]"}`}>
                  {config?.stripe_enabled ? "ENABLED" : "DISABLED"}
                </span>
                <button
                  onClick={() => saveConfig({ stripe_enabled: !config?.stripe_enabled })}
                  data-testid="admin-stripe-toggle-button"
                  className={`h-8 px-3 font-bold text-xs uppercase tracking-wider ${
                    config?.stripe_enabled ? "bg-[#FF3B30] text-white" : "bg-[#00E676] text-black"
                  }`}
                >
                  {config?.stripe_enabled ? "Disable" : "Enable"}
                </button>
              </div>
            </div>
            <div className="grid grid-cols-1 lg:grid-cols-3 gap-3">
              <KeyField
                id="stripe_api_key" label="Stripe Secret Key" help="sk_test_… or sk_live_…"
                valueMasked={config?.stripe_api_key_masked} valueSet={config?.stripe_api_key_set}
                input={keys.stripe_api_key || ""} onChange={(v) => setKey("stripe_api_key", v)}
                onSave={() => { saveConfig({ stripe_api_key: keys.stripe_api_key }); setKey("stripe_api_key", ""); }}
                compact
              />
              <KeyField
                id="stripe_publishable_key" label="Stripe Publishable Key" help="pk_test_… or pk_live_…"
                valueMasked={config?.stripe_publishable_key_masked} valueSet={config?.stripe_publishable_key_set}
                input={keys.stripe_publishable_key || ""} onChange={(v) => setKey("stripe_publishable_key", v)}
                onSave={() => { saveConfig({ stripe_publishable_key: keys.stripe_publishable_key }); setKey("stripe_publishable_key", ""); }}
                compact
              />
              <KeyField
                id="stripe_webhook_secret" label="Stripe Webhook Secret" help="whsec_…"
                valueMasked={config?.stripe_webhook_secret_masked} valueSet={config?.stripe_webhook_secret_set}
                input={keys.stripe_webhook_secret || ""} onChange={(v) => setKey("stripe_webhook_secret", v)}
                onSave={() => { saveConfig({ stripe_webhook_secret: keys.stripe_webhook_secret }); setKey("stripe_webhook_secret", ""); }}
                compact
              />
            </div>
          </div>

          {/* AI toggle */}
          <div className="border-t border-zinc-800 p-4 flex items-center justify-between">
            <div>
              <div className="panel-title mb-1">AI Analysis · Claude Sonnet 4.5</div>
              <p className="text-[11px] text-zinc-500">Emergent Universal Key · free included</p>
            </div>
            <div className="flex items-center gap-2">
              <span className={`font-mono text-xs font-bold ${config?.ai_enabled ? "text-[#00E676]" : "text-[#FF3B30]"}`}>
                {config?.ai_enabled ? "ENABLED" : "DISABLED"}
              </span>
              <button
                onClick={() => saveConfig({ ai_enabled: !config?.ai_enabled })}
                data-testid="admin-ai-toggle-button"
                className={`h-8 px-3 font-bold text-xs uppercase tracking-wider ${
                  config?.ai_enabled ? "bg-[#FF3B30] text-white" : "bg-[#00E676] text-black"
                }`}
              >
                {config?.ai_enabled ? "Disable" : "Enable"}
              </button>
            </div>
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

function KeyField({ id, label, help, valueMasked, valueSet, input, onChange, onSave, extra, compact }) {
  return (
    <div className={`border border-zinc-800 p-3 bg-[#0A0A0A] ${compact ? "" : ""}`} data-testid={`admin-keyfield-${id}`}>
      <div className="flex items-center justify-between mb-1">
        <span className="panel-title">{label}</span>
        <span className={`font-mono text-[10px] font-bold ${valueSet ? "text-[#00E676]" : "text-zinc-600"}`}>
          {valueSet ? `SET · ${valueMasked}` : "NOT SET"}
        </span>
      </div>
      {help && <p className="text-[10px] text-zinc-500 mb-2">{help}</p>}
      <div className="flex items-center gap-2">
        <input
          type="text"
          value={input}
          onChange={(e) => onChange(e.target.value)}
          placeholder="Paste value and save"
          data-testid={`admin-input-key-${id}`}
          className="flex-1 h-9 bg-black border border-zinc-800 px-2 font-mono text-xs focus:border-zinc-500 outline-none text-white"
        />
        <button
          onClick={onSave}
          disabled={!input}
          data-testid={`admin-save-key-${id}`}
          className="h-9 px-3 bg-[#00E676] disabled:opacity-30 text-black font-bold text-xs uppercase tracking-wider"
        >Save</button>
        {extra}
      </div>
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
