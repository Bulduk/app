import { useEffect, useState } from "react";
import { api } from "../../lib/api";

export default function LiveTicker() {
  const [items, setItems] = useState([]);

  useEffect(() => {
    let alive = true;
    const load = async () => {
      try {
        const { data } = await api.get("/markets", { params: { limit: 25 } });
        if (alive) setItems(data.markets || []);
      } catch {}
    };
    load();
    const t = setInterval(load, 8000);
    return () => { alive = false; clearInterval(t); };
  }, []);

  if (!items.length) return (
    <div data-testid="live-ticker" className="h-8 border-b border-zinc-800 bg-black flex items-center px-4 text-xs text-zinc-600 uppercase tracking-wider">
      Loading live markets…
    </div>
  );

  const row = items.map((m) => (
    <span key={m.id} className="inline-flex items-center gap-2 px-5 text-xs">
      <span className="text-zinc-600 uppercase tracking-wider">{m.category}</span>
      <span className="text-white truncate max-w-[220px]">{m.home_team} vs {m.away_team}</span>
      <span className="font-mono text-[#00E676]">YES {(m.yes_price * 100).toFixed(0)}¢</span>
      <span className="font-mono text-[#FF3B30]">NO {(m.no_price * 100).toFixed(0)}¢</span>
      <span className="text-zinc-700">|</span>
    </span>
  ));

  return (
    <div data-testid="live-ticker" className="h-8 border-b border-zinc-800 bg-black flex items-center overflow-hidden relative">
      <div className="absolute left-0 top-0 bottom-0 w-24 bg-gradient-to-r from-black to-transparent z-10 pointer-events-none" />
      <div className="absolute right-0 top-0 bottom-0 w-24 bg-gradient-to-l from-black to-transparent z-10 pointer-events-none" />
      <div className="marquee-track">
        {row}
        {row}
      </div>
    </div>
  );
}
