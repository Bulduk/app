import { useEffect, useMemo, useState } from "react";
import { api, formatApiError, timeUntil } from "../../lib/api";
import { useAuth } from "../../context/AuthContext";
import { Line, LineChart, ResponsiveContainer, Tooltip, YAxis, XAxis, ReferenceLine } from "recharts";
import { toast } from "sonner";
import { TrendUp, TrendDown } from "@phosphor-icons/react";

const TIMEFRAMES = [
  { id: "1h", label: "1H", points: 30 },
  { id: "6h", label: "6H", points: 100 },
  { id: "1d", label: "1D", points: 200 },
  { id: "all", label: "ALL", points: 500 },
];

export default function MarketView({ market, onOpenAuth, onMarketUpdated }) {
  const { user, refresh } = useAuth();
  const [chart, setChart] = useState([]);
  const [tf, setTf] = useState("6h");
  const [side, setSide] = useState("YES");
  const [orderType, setOrderType] = useState("market"); // market | limit
  const [mode, setMode] = useState("cash"); // cash | shares
  const [amount, setAmount] = useState(10);
  const [limitPrice, setLimitPrice] = useState(0.5);
  const [quote, setQuote] = useState(null);
  const [busy, setBusy] = useState(false);
  const [prevYes, setPrevYes] = useState(market?.yes_price || 0.5);
  const [flash, setFlash] = useState("");

  // fetch chart
  useEffect(() => {
    if (!market) return;
    let alive = true;
    const load = async () => {
      try {
        const tfConf = TIMEFRAMES.find((t) => t.id === tf);
        const { data } = await api.get(`/markets/${market.id}/chart`, { params: { limit: tfConf.points } });
        if (!alive) return;
        setChart(
          (data.points || []).map((p) => ({
            t: new Date(p.timestamp).getTime(),
            yes: Math.round(p.yes_price * 100),
          }))
        );
      } catch {}
    };
    load();
    const int = setInterval(load, 4000);
    return () => { alive = false; clearInterval(int); };
  }, [market?.id, tf]);

  // detect price change → flash
  useEffect(() => {
    if (!market) return;
    if (market.yes_price > prevYes) setFlash("up");
    else if (market.yes_price < prevYes) setFlash("down");
    setPrevYes(market.yes_price);
    const t = setTimeout(() => setFlash(""), 600);
    return () => clearTimeout(t);
  }, [market?.yes_price]); // eslint-disable-line

  // quote
  useEffect(() => {
    if (!market || !user || user === false || !amount || amount <= 0) {
      setQuote(null);
      return;
    }
    let alive = true;
    const id = setTimeout(async () => {
      try {
        const { data } = await api.post("/trade/quote", {
          market_id: market.id,
          side,
          mode,
          amount: Number(amount),
        });
        if (alive) setQuote(data);
      } catch (e) {
        if (alive) setQuote(null);
      }
    }, 150);
    return () => { alive = false; clearTimeout(id); };
  }, [market?.id, market?.yes_price, side, mode, amount, user]); // eslint-disable-line

  const placeTrade = async () => {
    if (!user || user === false) return onOpenAuth("login");
    if (market.status !== "open") return toast.error("Market closed");
    setBusy(true);
    try {
      if (orderType === "limit") {
        const budget = mode === "cash" ? Number(amount) : Number(amount) * Number(limitPrice);
        const { data } = await api.post("/orders/limit", {
          market_id: market.id,
          side,
          trigger_price: Number(limitPrice),
          budget,
        });
        toast.success(`Limit ${side} placed @ ${(data.trigger_price * 100).toFixed(1)}¢`);
      } else {
        const { data } = await api.post("/trade", {
          market_id: market.id,
          side,
          mode,
          amount: Number(amount),
        });
        toast.success(`Bought ${data.trade.shares} ${side} shares for $${data.trade.cost}`);
      }
      await refresh();
      onMarketUpdated?.();
    } catch (e) {
      toast.error(formatApiError(e?.response?.data?.detail) || "Trade failed");
    } finally {
      setBusy(false);
    }
  };

  if (!market) {
    return (
      <div className="h-full flex items-center justify-center bg-black text-zinc-600 text-sm uppercase tracking-[0.3em]">
        ← Select a market
      </div>
    );
  }

  const yesPct = (market.yes_price * 100).toFixed(1);
  const noPct = (market.no_price * 100).toFixed(1);
  const flashCls = flash === "up" ? "tick-up" : flash === "down" ? "tick-down" : "";

  return (
    <div data-testid="market-view" className="h-full flex flex-col bg-black">
      {/* market header */}
      <div className="border-b border-zinc-800 p-4">
        <div className="flex items-start justify-between gap-4">
          <div className="min-w-0">
            <div className="flex items-center gap-2 mb-1.5">
              <span className="text-base">{market.icon}</span>
              <span className="text-[10px] uppercase tracking-[0.2em] font-bold text-zinc-500">
                {market.league}
              </span>
              <span className="text-[10px] font-mono text-zinc-600">·</span>
              <span className="text-[10px] font-mono text-zinc-400">{timeUntil(market.starts_at)}</span>
              {market.status === "resolved" && (
                <span className="text-[10px] font-mono text-[#F59E0B] ml-2 border border-[#F59E0B]/40 px-1.5 py-0.5">
                  RESOLVED · {market.outcome}
                </span>
              )}
            </div>
            <h1 className="font-heading text-xl sm:text-2xl font-black tracking-tight text-white leading-tight" data-testid="market-question">
              {market.question}
            </h1>
            <div className="flex items-center gap-4 mt-2 text-[11px] font-mono text-zinc-500">
              <span>VOL <span className="text-white">${(market.volume || 0).toFixed(2)}</span></span>
              <span>TRADES <span className="text-white">{market.trades_count}</span></span>
              <span>LIQ <span className="text-white">1000</span></span>
            </div>
          </div>
          <div className={`shrink-0 flex flex-col items-end px-3 py-2 border border-zinc-800 ${flashCls}`} data-testid="market-price-box">
            <div className="text-[9px] uppercase tracking-[0.2em] text-zinc-500 mb-0.5">Current YES</div>
            <div className="font-mono text-3xl font-bold text-[#00E676] leading-none">{yesPct}¢</div>
            <div className="font-mono text-[10px] text-zinc-400 mt-0.5">NO {noPct}¢</div>
          </div>
        </div>
      </div>

      {/* chart */}
      <div className="border-b border-zinc-800 flex-1 min-h-[240px] flex flex-col">
        <div className="flex items-center justify-between h-8 px-3 border-b border-zinc-800/60">
          <span className="panel-title">YES Price · Last 100 ticks</span>
          <div className="flex items-center gap-0.5">
            {TIMEFRAMES.map((t) => (
              <button
                key={t.id}
                onClick={() => setTf(t.id)}
                data-testid={`chart-tf-${t.id}`}
                className={`h-6 px-2 text-[10px] font-mono font-bold border border-zinc-800 ${
                  tf === t.id ? "bg-white text-black" : "text-zinc-500 hover:text-white"
                }`}
              >
                {t.label}
              </button>
            ))}
          </div>
        </div>
        <div className="flex-1 terminal-grid p-2" data-testid="market-chart">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={chart} margin={{ top: 10, right: 12, left: -20, bottom: 0 }}>
              <YAxis
                domain={[0, 100]}
                tick={{ fill: "#52525b", fontSize: 10, fontFamily: "JetBrains Mono" }}
                axisLine={false}
                tickLine={false}
                ticks={[0, 25, 50, 75, 100]}
                tickFormatter={(v) => `${v}¢`}
              />
              <XAxis dataKey="t" hide />
              <ReferenceLine y={50} stroke="#3f3f46" strokeDasharray="2 4" />
              <Tooltip
                content={({ active, payload }) => {
                  if (!active || !payload?.length) return null;
                  return (
                    <div className="bg-black border border-zinc-700 p-2 text-xs font-mono">
                      <div className="text-[#00E676]">YES: {payload[0].value}¢</div>
                      <div className="text-zinc-500 text-[10px]">
                        {new Date(payload[0].payload.t).toLocaleTimeString()}
                      </div>
                    </div>
                  );
                }}
              />
              <Line
                type="monotone"
                dataKey="yes"
                stroke="#00E676"
                strokeWidth={2}
                dot={false}
                isAnimationActive={false}
              />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </div>

      {/* order ticket */}
      <div className="border-t border-zinc-800 p-4 shrink-0" data-testid="order-ticket">
        {/* market / limit switch */}
        <div className="flex items-center border border-zinc-800 bg-zinc-950 h-8 mb-2">
          <button
            onClick={() => setOrderType("market")}
            data-testid="ticket-type-market"
            className={`flex-1 h-full text-[10px] uppercase tracking-wider font-bold ${
              orderType === "market" ? "bg-zinc-800 text-white" : "text-zinc-500"
            }`}
          >Market</button>
          <button
            onClick={() => setOrderType("limit")}
            data-testid="ticket-type-limit"
            className={`flex-1 h-full text-[10px] uppercase tracking-wider font-bold ${
              orderType === "limit" ? "bg-zinc-800 text-[#F59E0B]" : "text-zinc-500"
            }`}
          >Limit</button>
        </div>

        <div className="grid grid-cols-2 gap-2 mb-3">
          <button
            onClick={() => setSide("YES")}
            data-testid="ticket-side-yes"
            className={`h-12 font-heading uppercase tracking-wider text-sm font-bold border transition-all ${
              side === "YES"
                ? "bg-[#00E676] text-black border-[#00E676]"
                : "bg-transparent text-[#00E676] border-[#00E676]/40 hover:border-[#00E676]"
            }`}
          >
            <div className="flex items-center justify-center gap-2">
              <TrendUp weight="bold" size={16} />
              <span>YES · {yesPct}¢</span>
            </div>
          </button>
          <button
            onClick={() => setSide("NO")}
            data-testid="ticket-side-no"
            className={`h-12 font-heading uppercase tracking-wider text-sm font-bold border transition-all ${
              side === "NO"
                ? "bg-[#FF3B30] text-white border-[#FF3B30]"
                : "bg-transparent text-[#FF3B30] border-[#FF3B30]/40 hover:border-[#FF3B30]"
            }`}
          >
            <div className="flex items-center justify-center gap-2">
              <TrendDown weight="bold" size={16} />
              <span>NO · {noPct}¢</span>
            </div>
          </button>
        </div>

        <div className="grid grid-cols-2 gap-2 mb-3">
          <div className="flex items-center border border-zinc-800 bg-zinc-950 h-9">
            <button
              onClick={() => setMode("cash")}
              data-testid="ticket-mode-cash"
              className={`flex-1 h-full text-[10px] uppercase tracking-wider font-bold ${
                mode === "cash" ? "bg-zinc-800 text-white" : "text-zinc-500"
              }`}
            >
              $ Budget
            </button>
            <button
              onClick={() => setMode("shares")}
              data-testid="ticket-mode-shares"
              className={`flex-1 h-full text-[10px] uppercase tracking-wider font-bold ${
                mode === "shares" ? "bg-zinc-800 text-white" : "text-zinc-500"
              }`}
            >
              # Shares
            </button>
          </div>
          <div className="flex items-center border border-zinc-800 bg-black h-9">
            <span className="px-2 text-zinc-500 text-xs font-mono">{mode === "cash" ? "$" : "x"}</span>
            <input
              type="number"
              step="any"
              value={amount}
              onChange={(e) => setAmount(e.target.value)}
              data-testid="ticket-amount-input"
              className="flex-1 bg-transparent outline-none font-mono text-sm text-white h-full"
            />
          </div>
        </div>
        <div className="flex items-center gap-1 mb-3">
          {[5, 10, 25, 50, 100].map((v) => (
            <button
              key={v}
              onClick={() => { setMode("cash"); setAmount(v); }}
              data-testid={`ticket-quick-${v}`}
              className="flex-1 h-7 border border-zinc-800 hover:border-zinc-500 text-[10px] font-mono text-zinc-400 hover:text-white"
            >
              ${v}
            </button>
          ))}
        </div>

        {/* quote preview */}
        {orderType === "limit" && (
          <div className="border border-[#F59E0B]/40 bg-[#F59E0B]/5 p-2 mb-3" data-testid="ticket-limit-row">
            <div className="text-[9px] uppercase tracking-[0.15em] text-[#F59E0B] mb-1 font-bold">
              Fire when {side} price ≤
            </div>
            <div className="flex items-center gap-2">
              <input
                type="range"
                min="2"
                max="98"
                step="1"
                value={Math.round(limitPrice * 100)}
                onChange={(e) => setLimitPrice(Number(e.target.value) / 100)}
                data-testid="ticket-limit-slider"
                className="flex-1 accent-[#F59E0B]"
              />
              <span className="font-mono text-sm text-[#F59E0B] w-12 text-right">
                {(limitPrice * 100).toFixed(0)}¢
              </span>
            </div>
          </div>
        )}
        <div className="grid grid-cols-3 gap-0 border border-zinc-800 mb-3" data-testid="ticket-quote">
          <div className="p-2 border-r border-zinc-800">
            <div className="text-[9px] uppercase tracking-[0.15em] text-zinc-500">Shares</div>
            <div className="font-mono text-sm text-white">{quote ? quote.shares.toFixed(2) : "—"}</div>
          </div>
          <div className="p-2 border-r border-zinc-800">
            <div className="text-[9px] uppercase tracking-[0.15em] text-zinc-500">Cost</div>
            <div className="font-mono text-sm text-white">${quote ? quote.cost.toFixed(2) : "—"}</div>
          </div>
          <div className="p-2">
            <div className="text-[9px] uppercase tracking-[0.15em] text-zinc-500">If Wins</div>
            <div className="font-mono text-sm text-[#00E676]">+${quote ? quote.potential_profit.toFixed(2) : "—"}</div>
          </div>
        </div>

        <button
          onClick={placeTrade}
          disabled={busy || market.status !== "open"}
          data-testid="ticket-submit-button"
          className={`w-full h-12 font-heading uppercase tracking-wider text-sm font-black disabled:opacity-40 transition-all ${
            side === "YES"
              ? "bg-[#00E676] hover:bg-[#00C853] text-black"
              : "bg-[#FF3B30] hover:bg-[#D32F2F] text-white"
          }`}
        >
          {busy ? "Executing…" : !user || user === false ? "Sign In To Trade" :
            orderType === "limit" ? `Place Limit ${side}` : `Buy ${side}`}
        </button>
      </div>
    </div>
  );
}
