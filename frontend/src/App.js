import { useState, useEffect } from "react";
import { BrowserRouter, Routes, Route, useNavigate } from "react-router-dom";
import { Toaster, toast } from "sonner";
import "@/App.css";

import { AuthProvider, useAuth } from "@/context/AuthContext";
import Header from "@/components/terminal/Header";
import LiveTicker from "@/components/terminal/LiveTicker";
import Scoreboard from "@/components/terminal/Scoreboard";
import MarketsList from "@/components/terminal/MarketsList";
import MarketView from "@/components/terminal/MarketView";
import RightPanel from "@/components/terminal/RightPanel";
import AuthModal from "@/components/auth/AuthModal";
import WalletSheet from "@/components/wallet/WalletSheet";
import AdminPanel from "@/pages/AdminPanel";
import { api } from "@/lib/api";
import { useTickSocket } from "@/lib/websocket";

function Terminal() {
  const { user, refresh } = useAuth();
  const navigate = useNavigate();
  const [authOpen, setAuthOpen] = useState(false);
  const [authTab, setAuthTab] = useState("login");
  const [walletOpen, setWalletOpen] = useState(false);
  const [selected, setSelected] = useState(null);
  const [refreshKey, setRefreshKey] = useState(0);

  const openAuth = (tab = "login") => { setAuthTab(tab); setAuthOpen(true); };

  // Stripe return: poll /payments/v1/checkout/status/{session_id} until paid or timeout
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const sid = params.get("stripe_session_id");
    if (sid && user && user !== false) {
      setWalletOpen(true);
      let attempts = 0;
      const tick = async () => {
        try {
          const { data } = await api.get(`/payments/v1/checkout/status/${sid}`);
          if (data.payment_status === "paid") {
            toast.success(`Payment confirmed: +$${data.amount.toFixed(2)} credited.`);
            await refresh();
            window.history.replaceState({}, "", window.location.pathname);
            return;
          }
        } catch {}
        attempts += 1;
        if (attempts < 8) setTimeout(tick, 2000);
        else window.history.replaceState({}, "", window.location.pathname);
      };
      tick();
    }
    if (params.get("stripe_cancelled")) {
      toast.message("Payment cancelled.");
      window.history.replaceState({}, "", window.location.pathname);
    }
  }, [user]); // eslint-disable-line

  // keep selected market live-refreshed
  useEffect(() => {
    if (!selected) return;
    let alive = true;
    const int = setInterval(async () => {
      try {
        const { data } = await api.get(`/markets/${selected.id}`);
        if (alive) setSelected(data);
      } catch {}
    }, 3000);
    return () => { alive = false; clearInterval(int); };
  }, [selected?.id]);

  // WebSocket live tick updates — patch selected market instantly
  useTickSocket((msg) => {
    if (msg?.type === "market_update" && selected && msg.market_id === selected.id) {
      setSelected((prev) => prev ? { ...prev, yes_price: msg.yes_price, no_price: msg.no_price } : prev);
    }
    if (msg?.type === "orders_fired") {
      setRefreshKey((k) => k + 1);
    }
  });

  return (
    <div className="min-h-screen w-screen flex flex-col bg-black text-white lg:h-screen lg:overflow-hidden" data-testid="terminal-root">
      <Header
        onOpenAuth={openAuth}
        onOpenWallet={() => setWalletOpen(true)}
        onOpenAdmin={() => navigate("/admin")}
      />
      <LiveTicker />
      <Scoreboard />

      <main className="flex-1 flex min-h-[70vh] lg:min-h-0" data-testid="terminal-main">
        {/* left */}
        <div className="w-72 sm:w-80 shrink-0 hidden md:block">
          <MarketsList selectedId={selected?.id} onSelect={setSelected} />
        </div>
        {/* center */}
        <div className="flex-1 min-w-0">
          <MarketView
            market={selected}
            onOpenAuth={openAuth}
            onMarketUpdated={() => setRefreshKey((k) => k + 1)}
          />
        </div>
        {/* right */}
        <div className="w-80 sm:w-96 shrink-0 hidden lg:block">
          <RightPanel market={selected} onOpenAuth={openAuth} refreshKey={refreshKey} />
        </div>
      </main>

      {/* mobile fallback: show only markets list below chart (stacked) */}
      <div className="md:hidden h-48 border-t border-zinc-800 shrink-0">
        <MarketsList selectedId={selected?.id} onSelect={setSelected} />
      </div>

      <AuthModal open={authOpen} onOpenChange={setAuthOpen} defaultTab={authTab} />
      <WalletSheet open={walletOpen} onOpenChange={setWalletOpen} />
    </div>
  );
}

function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Toaster position="top-right" theme="dark" toastOptions={{
          style: {
            background: "#0A0A0A", border: "1px solid #27272A",
            borderRadius: 0, color: "#fff", fontFamily: "JetBrains Mono, monospace",
            fontSize: "12px"
          }
        }} />
        <Routes>
          <Route path="/" element={<Terminal />} />
          <Route path="/admin" element={<AdminPanel />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  );
}

export default App;
