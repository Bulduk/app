import { useEffect, useState } from "react";
import { api } from "../../lib/api";

export default function Scoreboard() {
  const [scores, setScores] = useState([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let alive = true;
    const load = async () => {
      try {
        const { data } = await api.get("/scores/live");
        if (alive) setScores(data.scores || []);
      } finally {
        if (alive) setLoading(false);
      }
    };
    load();
    const t = setInterval(load, 30000);
    return () => { alive = false; clearInterval(t); };
  }, []);

  if (loading) return null;
  if (!scores.length) return null;

  return (
    <div data-testid="scoreboard-strip" className="h-9 border-b border-zinc-800 bg-[#050505] flex items-center overflow-hidden">
      <div className="px-3 h-full flex items-center border-r border-zinc-800 shrink-0">
        <span className="text-[10px] font-bold uppercase tracking-[0.2em] text-[#FF3B30]">
          <span className="inline-block w-1.5 h-1.5 bg-[#FF3B30] rounded-full mr-1.5 animate-pulse" />
          LIVE
        </span>
      </div>
      <div className="flex-1 overflow-hidden relative">
        <div className="marquee-track">
          {[...scores, ...scores].map((s, i) => (
            <span key={i} className="inline-flex items-center gap-2 px-5 text-xs">
              <span className="text-zinc-500 uppercase tracking-wider text-[10px]">
                {s.sport.split("_").slice(-1)[0].toUpperCase()}
              </span>
              <span className="text-white truncate max-w-[180px]">{s.home}</span>
              <span className={`font-mono ${s.home_score != null ? "text-white font-bold" : "text-zinc-600"}`}>
                {s.home_score ?? "-"}
              </span>
              <span className="text-zinc-600 text-[10px]">:</span>
              <span className={`font-mono ${s.away_score != null ? "text-white font-bold" : "text-zinc-600"}`}>
                {s.away_score ?? "-"}
              </span>
              <span className="text-white truncate max-w-[180px]">{s.away}</span>
              {s.completed && (
                <span className="text-[9px] uppercase tracking-wider text-[#F59E0B] border border-[#F59E0B]/40 px-1">FT</span>
              )}
              <span className="text-zinc-700">|</span>
            </span>
          ))}
        </div>
      </div>
    </div>
  );
}
