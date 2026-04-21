import { useEffect, useRef, useState } from "react";

/**
 * Lightweight WebSocket hook to receive live market tick updates.
 * Server pushes {type:'market_update', market_id, yes_price, no_price, ...}
 * Messages are mirrored into a ref so consumers can read without re-rendering.
 */
export function useTickSocket(onMessage) {
  const wsRef = useRef(null);
  const [connected, setConnected] = useState(false);

  useEffect(() => {
    const backend = process.env.REACT_APP_BACKEND_URL || "";
    const url = backend.replace(/^http/, "ws") + "/api/ws/ticks";

    let stopped = false;
    let attempts = 0;
    function open() {
      if (stopped) return;
      const ws = new WebSocket(url);
      wsRef.current = ws;
      ws.onopen = () => { setConnected(true); attempts = 0; };
      ws.onclose = () => {
        setConnected(false);
        if (stopped) return;
        attempts += 1;
        setTimeout(open, Math.min(1000 * attempts, 8000));
      };
      ws.onmessage = (ev) => {
        try {
          const data = JSON.parse(ev.data);
          onMessage?.(data);
        } catch {}
      };
      ws.onerror = () => { try { ws.close(); } catch {} };
    }
    open();
    // keep-alive ping every 25s
    const pingId = setInterval(() => {
      try { wsRef.current?.readyState === 1 && wsRef.current.send("ping"); } catch {}
    }, 25000);
    return () => { stopped = true; clearInterval(pingId); try { wsRef.current?.close(); } catch {} };
  }, []); // eslint-disable-line

  return { connected };
}
