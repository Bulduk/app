import { useEffect, useMemo, useState } from "react";
import { api, timeUntil } from "../../lib/api";
import { MagnifyingGlass, Fire, Clock, ChartBar } from "@phosphor-icons/react";

export default function MarketsList({ selectedId, onSelect }) {
  const [markets, setMarkets] = useState([]);
  const [categories, setCategories] = useState([]);
  const [activeCat, setActiveCat] = useState("all");
  const [search, setSearch] = useState("");
  const [sort, setSort] = useState("volume");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api.get("/markets/categories").then(({ data }) => setCategories(data.categories || []));
  }, []);

  useEffect(() => {
    let alive = true;
    const load = async () => {
      try {
        const { data } = await api.get("/markets", {
          params: {
            category: activeCat === "all" ? undefined : activeCat,
            search: search || undefined,
            sort,
            limit: 60,
          },
        });
        if (!alive) return;
        setMarkets(data.markets || []);
        // auto-select first market if none selected
        if (!selectedId && data.markets && data.markets[0]) {
          onSelect(data.markets[0]);
        }
      } finally {
        if (alive) setLoading(false);
      }
    };
    load();
    const t = setInterval(load, 5000);
    return () => { alive = false; clearInterval(t); };
  }, [activeCat, search, sort]); // eslint-disable-line

  const cats = useMemo(
    () => [{ category: "all", count: markets.length, volume: 0 }, ...categories],
    [categories, markets.length]
  );

  return (
    <div data-testid="markets-list-panel" className="h-full flex flex-col bg-[#0A0A0A] border-r border-zinc-800">
      <div className="border-b border-zinc-800">
        <div className="flex items-center justify-between px-3 h-9 border-b border-zinc-800">
          <span className="panel-title">Markets</span>
          <span className="text-[10px] font-mono text-zinc-500" data-testid="markets-count">
            {markets.length}
          </span>
        </div>
        <div className="p-2 flex items-center gap-1.5 border-b border-zinc-800/60">
          <div className="flex-1 flex items-center gap-2 px-2 h-8 border border-zinc-800 bg-black focus-within:border-zinc-500">
            <MagnifyingGlass weight="bold" size={13} className="text-zinc-500" />
            <input
              data-testid="markets-search-input"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="search team, match…"
              className="flex-1 bg-transparent text-xs font-mono outline-none placeholder:text-zinc-700 text-white"
            />
          </div>
          <button
            onClick={() => setSort(sort === "volume" ? "starts_at" : sort === "starts_at" ? "trending" : "volume")}
            data-testid="markets-sort-button"
            title={`Sort: ${sort}`}
            className="w-8 h-8 border border-zinc-800 hover:border-zinc-600 flex items-center justify-center bg-black"
          >
            {sort === "volume" && <ChartBar weight="bold" size={13} className="text-[#00E676]" />}
            {sort === "starts_at" && <Clock weight="bold" size={13} className="text-[#3B82F6]" />}
            {sort === "trending" && <Fire weight="bold" size={13} className="text-[#F59E0B]" />}
          </button>
        </div>

        {/* category pills */}
        <div className="flex items-center gap-0 overflow-x-auto border-b border-zinc-800/60" data-testid="markets-category-tabs">
          {cats.map((c) => (
            <button
              key={c.category}
              onClick={() => setActiveCat(c.category)}
              data-testid={`markets-cat-${c.category}`}
              className={`shrink-0 px-3 h-8 text-[10px] uppercase tracking-[0.15em] font-bold border-r border-zinc-800/60 transition-colors ${
                activeCat === c.category
                  ? "bg-white text-black"
                  : "text-zinc-500 hover:text-white hover:bg-zinc-900"
              }`}
            >
              {c.category === "all" ? "All" : c.category}
              <span className="ml-1.5 font-mono opacity-60">{c.count}</span>
            </button>
          ))}
        </div>
      </div>

      {/* market rows */}
      <div className="flex-1 overflow-y-auto" data-testid="markets-list-scroll">
        {loading && <div className="p-4 text-xs text-zinc-600 font-mono">Loading…</div>}
        {!loading && markets.length === 0 && (
          <div className="p-4 text-xs text-zinc-600 font-mono">No markets match.</div>
        )}
        {markets.map((m) => {
          const isSel = m.id === selectedId;
          const yesPct = (m.yes_price * 100).toFixed(0);
          const noPct = (m.no_price * 100).toFixed(0);
          return (
            <button
              key={m.id}
              onClick={() => onSelect(m)}
              data-testid={`market-row-${m.id}`}
              className={`w-full text-left p-2.5 border-b border-zinc-800/60 transition-colors block ${
                isSel ? "bg-zinc-900 border-l-2 border-l-[#00E676]" : "hover:bg-zinc-900/50"
              }`}
            >
              <div className="flex items-start justify-between gap-2 mb-1.5">
                <div className="flex items-center gap-1.5 min-w-0">
                  <span className="text-sm">{m.icon}</span>
                  <span className="text-[9px] text-zinc-500 uppercase tracking-[0.15em] font-bold truncate">
                    {m.league}
                  </span>
                </div>
                <span className="text-[10px] font-mono text-zinc-400 shrink-0">{timeUntil(m.starts_at)}</span>
              </div>
              <div className="text-xs text-white leading-snug mb-2 line-clamp-2">{m.question}</div>
              <div className="flex items-center gap-2 mb-1.5 h-1.5 bg-zinc-900">
                <div className="h-full bg-[#00E676]" style={{ width: `${yesPct}%` }} />
                <div className="h-full bg-[#FF3B30]" style={{ width: `${noPct}%`, marginLeft: "-0.5rem" }} />
              </div>
              <div className="flex items-center justify-between text-[10px] font-mono">
                <span className="text-[#00E676]">YES {yesPct}¢</span>
                <span className="text-zinc-600">Vol ${(m.volume || 0).toFixed(0)}</span>
                <span className="text-[#FF3B30]">NO {noPct}¢</span>
              </div>
            </button>
          );
        })}
      </div>
    </div>
  );
}
