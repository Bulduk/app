import { useEffect, useState } from "react";
import { api, formatApiError } from "../../lib/api";
import { useAuth } from "../../context/AuthContext";
import { Brain, BookOpen, Stack, Receipt, Lightning } from "@phosphor-icons/react";
import { toast } from "sonner";

export default function RightPanel({ market, onOpenAuth, refreshKey }) {
  const [tab, setTab] = useState("ai");

  const tabs = [
    { id: "ai", label: "AI", icon: Brain },
    { id: "book", label: "Book", icon: BookOpen },
    { id: "positions", label: "Pos", icon: Stack },
    { id: "orders", label: "Orders", icon: Lightning },
    { id: "trades", label: "Tape", icon: Receipt },
  ];

  return (
    <div data-testid="right-panel" className="h-full flex flex-col bg-[#0A0A0A] border-l border-zinc-800">
      <div className="h-9 border-b border-zinc-800 flex items-center">
        {tabs.map((t) => {
          const Icon = t.icon;
          return (
            <button
              key={t.id}
              onClick={() => setTab(t.id)}
              data-testid={`right-tab-${t.id}`}
              className={`flex-1 h-full text-[10px] uppercase tracking-[0.15em] font-bold flex items-center justify-center gap-1.5 border-r border-zinc-800 last:border-r-0 ${
                tab === t.id ? "bg-zinc-900 text-white" : "text-zinc-500 hover:text-white"
              }`}
            >
              <Icon weight="bold" size={12} />
              <span className="hidden sm:inline">{t.label}</span>
            </button>
          );
        })}
      </div>

      <div className="flex-1 overflow-y-auto">
        {tab === "ai" && <AiTab market={market} />}
        {tab === "book" && <OrderBook market={market} />}
        {tab === "positions" && <PositionsTab onOpenAuth={onOpenAuth} refreshKey={refreshKey} />}
        {tab === "orders" && <OrdersTab onOpenAuth={onOpenAuth} refreshKey={refreshKey} />}
        {tab === "trades" && <TradesTab market={market} />}
      </div>
    </div>
  );
}

function AiTab({ market }) {
  const { user } = useAuth();
  const [insight, setInsight] = useState(null);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState("");

  const load = async (force = false) => {
    if (!market) return;
    if (!user || user === false) {
      setErr("Sign in to unlock AI analysis");
      return;
    }
    setLoading(true); setErr("");
    try {
      const { data } = await api.get(`/markets/${market.id}/ai`, { params: { force } });
      setInsight(data);
    } catch (e) {
      setErr(formatApiError(e?.response?.data?.detail) || "AI unavailable");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { load(false); /* eslint-disable-next-line */ }, [market?.id, user?.id]);

  return (
    <div className="p-3 space-y-3" data-testid="ai-tab">
      <div className="flex items-center justify-between">
        <span className="panel-title">Claude 4.5 Analysis</span>
        <button
          onClick={() => load(true)}
          disabled={loading || !user || user === false}
          data-testid="ai-regenerate-button"
          className="text-[10px] uppercase tracking-wider font-bold text-[#F59E0B] hover:text-white disabled:opacity-30"
        >
          {loading ? "…" : "Regenerate"}
        </button>
      </div>
      {err && <div className="text-xs text-zinc-500 font-mono border border-zinc-800 p-3">{err}</div>}
      {!insight && !err && loading && (
        <div className="text-xs text-zinc-500 font-mono">Analyzing match…</div>
      )}
      {insight?.text && (
        <div className="text-xs text-zinc-300 font-mono whitespace-pre-wrap leading-relaxed border border-zinc-800 p-3 bg-black" data-testid="ai-insight-text">
          {insight.text}
        </div>
      )}
      {insight?.generated_at && (
        <div className="text-[9px] uppercase tracking-wider text-zinc-600 font-mono">
          generated {new Date(insight.generated_at).toLocaleTimeString()} · {insight.model}
        </div>
      )}
    </div>
  );
}

function OrderBook({ market }) {
  const [book, setBook] = useState(null);
  useEffect(() => {
    if (!market) return;
    let alive = true;
    const load = async () => {
      try {
        const { data } = await api.get(`/markets/${market.id}/orderbook`);
        if (alive) setBook(data);
      } catch {}
    };
    load();
    const t = setInterval(load, 4000);
    return () => { alive = false; clearInterval(t); };
  }, [market?.id]);

  if (!book) return <div className="p-3 text-xs text-zinc-600 font-mono">Loading book…</div>;

  return (
    <div className="p-0" data-testid="orderbook-tab">
      <div className="px-3 py-2 border-b border-zinc-800 flex justify-between">
        <span className="panel-title">Yes Book</span>
        <span className="text-[10px] font-mono text-zinc-500">spread {(book.spread * 100).toFixed(1)}¢</span>
      </div>
      <div className="grid grid-cols-3 text-[10px] uppercase tracking-[0.15em] text-zinc-500 font-bold border-b border-zinc-800 px-3 py-1">
        <span>Size</span>
        <span className="text-center">Ask</span>
        <span className="text-right">Cost</span>
      </div>
      {book.yes_asks.slice().reverse().map((r, i) => (
        <div key={`a${i}`} className="grid grid-cols-3 font-mono text-xs px-3 py-1 border-b border-zinc-800/30 bg-[#FF3B30]/5">
          <span className="text-zinc-400">{r.size}</span>
          <span className="text-center text-[#FF3B30]">{(r.price * 100).toFixed(1)}¢</span>
          <span className="text-right text-zinc-400">${r.total_cost}</span>
        </div>
      ))}
      <div className="h-px bg-zinc-700 my-0.5" />
      <div className="grid grid-cols-3 text-[10px] uppercase tracking-[0.15em] text-zinc-500 font-bold border-b border-zinc-800 px-3 py-1">
        <span>Size</span>
        <span className="text-center">Bid</span>
        <span className="text-right">Cost</span>
      </div>
      {book.yes_bids.map((r, i) => (
        <div key={`b${i}`} className="grid grid-cols-3 font-mono text-xs px-3 py-1 border-b border-zinc-800/30 bg-[#00E676]/5">
          <span className="text-zinc-400">{r.size}</span>
          <span className="text-center text-[#00E676]">{(r.price * 100).toFixed(1)}¢</span>
          <span className="text-right text-zinc-400">${r.total_cost}</span>
        </div>
      ))}
    </div>
  );
}

function PositionsTab({ onOpenAuth, refreshKey }) {
  const { user, refresh } = useAuth();
  const [positions, setPositions] = useState([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (!user || user === false) { setLoading(false); return; }
    let alive = true;
    const load = async () => {
      try {
        const { data } = await api.get("/positions");
        if (alive) setPositions(data.positions || []);
      } catch {}
      finally { if (alive) setLoading(false); }
    };
    load();
    const t = setInterval(load, 5000);
    return () => { alive = false; clearInterval(t); };
  }, [user, refreshKey]);

  const close = async (id) => {
    try {
      await api.post(`/positions/${id}/close`);
      toast.success("Position closed");
      await refresh();
      const { data } = await api.get("/positions");
      setPositions(data.positions || []);
    } catch (e) {
      toast.error(formatApiError(e?.response?.data?.detail));
    }
  };

  if (!user || user === false) {
    return (
      <div className="p-6 text-center" data-testid="positions-empty">
        <p className="text-xs text-zinc-400 mb-3">Sign in to see open positions.</p>
        <button
          onClick={() => onOpenAuth("login")}
          className="h-8 px-4 bg-[#00E676] text-black font-bold text-xs uppercase tracking-wider"
        >
          Sign In
        </button>
      </div>
    );
  }
  if (loading) return <div className="p-3 text-xs text-zinc-600 font-mono">Loading…</div>;
  if (positions.length === 0) return <div className="p-3 text-xs text-zinc-600 font-mono" data-testid="positions-empty">No open positions.</div>;

  const totalPnl = positions.reduce((s, p) => s + p.pnl, 0);

  return (
    <div data-testid="positions-tab">
      <div className="px-3 py-2 border-b border-zinc-800 flex justify-between items-center">
        <span className="panel-title">Open Positions</span>
        <span className={`font-mono text-xs font-bold ${totalPnl >= 0 ? "text-[#00E676]" : "text-[#FF3B30]"}`}>
          {totalPnl >= 0 ? "+" : ""}${totalPnl.toFixed(2)}
        </span>
      </div>
      {positions.map((p) => (
        <div key={p.id} className="p-2.5 border-b border-zinc-800/50 hover:bg-zinc-900/50" data-testid={`position-${p.id}`}>
          <div className="flex items-start justify-between gap-2 mb-1.5">
            <div className="min-w-0">
              <div className="text-xs text-white line-clamp-1">{p.market_icon} {p.market_question}</div>
              <div className={`text-[10px] uppercase tracking-wider font-bold mt-0.5 ${p.side === "YES" ? "text-[#00E676]" : "text-[#FF3B30]"}`}>
                {p.side} · {p.shares.toFixed(2)} sh
              </div>
            </div>
            <div className="text-right shrink-0">
              <div className={`font-mono text-xs font-bold ${p.pnl >= 0 ? "text-[#00E676]" : "text-[#FF3B30]"}`}>
                {p.pnl >= 0 ? "+" : ""}${p.pnl.toFixed(2)}
              </div>
              <div className={`font-mono text-[10px] ${p.pnl >= 0 ? "text-[#00E676]/70" : "text-[#FF3B30]/70"}`}>
                {p.pnl_pct >= 0 ? "+" : ""}{p.pnl_pct.toFixed(1)}%
              </div>
            </div>
          </div>
          <div className="flex items-center justify-between text-[10px] font-mono text-zinc-500 mb-1.5">
            <span>Avg {(p.avg_price * 100).toFixed(1)}¢</span>
            <span>Now {(p.current_price * 100).toFixed(1)}¢</span>
            <span>Val ${p.value.toFixed(2)}</span>
          </div>
          {p.market_status === "open" && (
            <div className="flex items-center gap-1">
              <button
                onClick={() => close(p.id)}
                data-testid={`position-close-${p.id}`}
                className="flex-1 h-6 border border-zinc-800 hover:border-[#FF3B30] text-[10px] uppercase tracking-wider text-zinc-400 hover:text-[#FF3B30] transition-colors"
              >
                Close
              </button>
              <StopLossButton position={p} />
            </div>
          )}
          {p.market_status === "resolved" && (
            <div className={`w-full h-6 flex items-center justify-center text-[10px] uppercase tracking-wider font-bold ${p.market_outcome === p.side ? "text-[#00E676] border border-[#00E676]/40" : "text-[#FF3B30] border border-[#FF3B30]/40"}`}>
              {p.market_outcome === p.side ? "Won" : "Lost"} · {p.market_outcome}
            </div>
          )}
        </div>
      ))}
    </div>
  );
}

function TradesTab({ market }) {
  const [trades, setTrades] = useState([]);
  useEffect(() => {
    if (!market) return;
    let alive = true;
    const load = async () => {
      try {
        const { data } = await api.get(`/markets/${market.id}/trades`, { params: { limit: 50 } });
        if (alive) setTrades(data.trades || []);
      } catch {}
    };
    load();
    const t = setInterval(load, 4000);
    return () => { alive = false; clearInterval(t); };
  }, [market?.id]);

  if (!trades.length) return <div className="p-3 text-xs text-zinc-600 font-mono" data-testid="trades-empty">No trades yet. Be first.</div>;

  return (
    <div data-testid="trades-tab">
      <div className="px-3 py-2 border-b border-zinc-800 flex justify-between">
        <span className="panel-title">Recent Trades</span>
        <span className="text-[10px] font-mono text-zinc-500">{trades.length}</span>
      </div>
      <div className="grid grid-cols-4 text-[10px] uppercase tracking-[0.15em] text-zinc-500 font-bold border-b border-zinc-800 px-3 py-1">
        <span>User</span>
        <span>Side</span>
        <span className="text-right">Shares</span>
        <span className="text-right">Px</span>
      </div>
      {trades.map((t) => (
        <div key={t.id} className="grid grid-cols-4 font-mono text-[11px] px-3 py-1 border-b border-zinc-800/30 hover:bg-zinc-900/30">
          <span className="text-zinc-400 truncate">{t.username || "anon"}</span>
          <span className={t.side.includes("YES") ? "text-[#00E676]" : "text-[#FF3B30]"}>
            {t.side}
          </span>
          <span className="text-right text-zinc-300">{Number(t.shares).toFixed(1)}</span>
          <span className="text-right text-zinc-300">{(t.avg_price * 100).toFixed(1)}¢</span>
        </div>
      ))}
    </div>
  );
}



function StopLossButton({ position }) {
  const [open, setOpen] = useState(false);
  const [price, setPrice] = useState(
    Math.max(2, Math.round((position.current_price - 0.05) * 100))
  );
  const submit = async () => {
    try {
      await api.post("/orders/stop-loss", {
        position_id: position.id,
        trigger_price: price / 100,
      });
      toast.success(`Stop-loss set @ ${price}¢`);
      setOpen(false);
    } catch (e) {
      toast.error(formatApiError(e?.response?.data?.detail));
    }
  };
  if (!open) {
    return (
      <button
        onClick={() => setOpen(true)}
        data-testid={`position-stoploss-${position.id}`}
        className="flex-1 h-6 border border-zinc-800 hover:border-[#F59E0B] text-[10px] uppercase tracking-wider text-zinc-400 hover:text-[#F59E0B] transition-colors"
      >
        Stop-Loss
      </button>
    );
  }
  return (
    <div className="flex-1 flex items-center gap-1 border border-[#F59E0B] bg-[#F59E0B]/10 h-6 px-1" data-testid={`position-stoploss-form-${position.id}`}>
      <input
        type="number"
        min="2"
        max="98"
        value={price}
        onChange={(e) => setPrice(Number(e.target.value))}
        className="w-10 bg-transparent font-mono text-[10px] text-white outline-none"
      />
      <span className="text-[9px] text-[#F59E0B]">¢</span>
      <button onClick={submit} className="text-[9px] uppercase tracking-wider font-bold text-[#F59E0B] ml-auto">
        Set
      </button>
      <button onClick={() => setOpen(false)} className="text-[9px] uppercase text-zinc-500">
        ✕
      </button>
    </div>
  );
}

function OrdersTab({ onOpenAuth, refreshKey }) {
  const { user } = useAuth();
  const [orders, setOrders] = useState([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (!user || user === false) { setLoading(false); return; }
    let alive = true;
    const load = async () => {
      try {
        const { data } = await api.get("/orders");
        if (alive) setOrders(data.orders || []);
      } catch {}
      finally { if (alive) setLoading(false); }
    };
    load();
    const t = setInterval(load, 4000);
    return () => { alive = false; clearInterval(t); };
  }, [user, refreshKey]);

  const cancel = async (id) => {
    try {
      await api.post(`/orders/${id}/cancel`);
      toast.success("Order cancelled");
      const { data } = await api.get("/orders");
      setOrders(data.orders || []);
    } catch (e) {
      toast.error(formatApiError(e?.response?.data?.detail));
    }
  };

  if (!user || user === false) {
    return (
      <div className="p-6 text-center">
        <p className="text-xs text-zinc-400 mb-3">Sign in to see open orders.</p>
        <button onClick={() => onOpenAuth("login")} className="h-8 px-4 bg-[#00E676] text-black font-bold text-xs uppercase tracking-wider">Sign In</button>
      </div>
    );
  }
  if (loading) return <div className="p-3 text-xs text-zinc-600 font-mono">Loading…</div>;

  const active = orders.filter((o) => o.status === "active");
  const history = orders.filter((o) => o.status !== "active").slice(0, 15);

  return (
    <div data-testid="orders-tab">
      <div className="px-3 py-2 border-b border-zinc-800 flex justify-between">
        <span className="panel-title">Active Orders</span>
        <span className="text-[10px] font-mono text-zinc-500">{active.length}</span>
      </div>
      {active.length === 0 && <div className="p-3 text-xs text-zinc-600 font-mono">No active orders.</div>}
      {active.map((o) => (
        <div key={o.id} className="p-2.5 border-b border-zinc-800/50" data-testid={`order-${o.id}`}>
          <div className="flex items-center justify-between mb-1">
            <span className={`text-[10px] uppercase tracking-wider font-bold ${o.type === "limit_buy" ? "text-[#F59E0B]" : "text-[#FF3B30]"}`}>
              {o.type === "limit_buy" ? `LIMIT ${o.side}` : `STOP ${o.side}`}
            </span>
            <span className="text-[10px] font-mono text-white">
              @ {(o.trigger_price * 100).toFixed(1)}¢
            </span>
          </div>
          <div className="flex items-center justify-between text-[10px] font-mono text-zinc-500 mb-1.5">
            {o.type === "limit_buy" ? <span>Budget ${o.budget.toFixed(2)}</span> : <span>pos {o.position_id?.slice(0, 6)}</span>}
            <span>{new Date(o.created_at).toLocaleTimeString()}</span>
          </div>
          <button
            onClick={() => cancel(o.id)}
            data-testid={`order-cancel-${o.id}`}
            className="w-full h-6 border border-zinc-800 hover:border-[#FF3B30] text-[10px] uppercase tracking-wider text-zinc-400 hover:text-[#FF3B30]"
          >
            Cancel
          </button>
        </div>
      ))}
      {history.length > 0 && (
        <>
          <div className="px-3 py-2 border-b border-zinc-800 mt-2">
            <span className="panel-title">History</span>
          </div>
          {history.map((o) => (
            <div key={o.id} className="p-2 border-b border-zinc-800/30 text-[10px] font-mono">
              <div className="flex items-center justify-between">
                <span className={o.status === "filled" ? "text-[#00E676]" : "text-zinc-500"}>
                  {o.status.toUpperCase()} · {o.type === "limit_buy" ? `LIMIT ${o.side}` : `STOP ${o.side}`}
                </span>
                <span className="text-zinc-500">{(o.trigger_price * 100).toFixed(1)}¢</span>
              </div>
            </div>
          ))}
        </>
      )}
    </div>
  );
}
