import { useEffect, useState } from "react";
import { useAuth } from "../../context/AuthContext";
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "../ui/sheet";
import { QRCodeCanvas } from "qrcode.react";
import { Copy, ArrowsClockwise, CreditCard, Coins } from "@phosphor-icons/react";
import { toast } from "sonner";
import { api, formatMoney, formatApiError } from "../../lib/api";

const CHAIN_INFO = {
  polygon: { label: "Polygon", color: "#8247E5", symbol: "MATIC" },
  base:    { label: "Base",    color: "#0052FF", symbol: "ETH"   },
  solana:  { label: "Solana",  color: "#14F195", symbol: "SOL"   },
};

export default function WalletSheet({ open, onOpenChange }) {
  const { user, refresh } = useAuth();
  const [tab, setTab] = useState("crypto");
  const [refreshing, setRefreshing] = useState(false);
  const [deposits, setDeposits] = useState([]);
  const [stripeCfg, setStripeCfg] = useState({ stripe_enabled: false });
  const [packages, setPackages] = useState([]);
  const [creating, setCreating] = useState(false);

  useEffect(() => {
    if (!open) return;
    api.get("/public/config").then(({ data }) => setStripeCfg(data)).catch(() => {});
    if (user) {
      api.get("/wallet/deposits").then(({ data }) => setDeposits(data.deposits || [])).catch(() => {});
    }
    api.get("/payments/packages").then(({ data }) => setPackages(data.packages || [])).catch(() => {});
  }, [open, user?.id]);

  if (!user || user === false) return null;

  const copy = (s) => { navigator.clipboard.writeText(s); toast.success("Address copied"); };

  const refreshDeposits = async () => {
    setRefreshing(true);
    try {
      const { data } = await api.post("/wallet/refresh");
      if (data.credited_usd > 0) {
        toast.success(`+$${data.credited_usd.toFixed(2)} credited from on-chain deposits`);
      } else {
        toast.message("No new deposits found.");
      }
      await refresh();
      const { data: dh } = await api.get("/wallet/deposits");
      setDeposits(dh.deposits || []);
    } catch (e) {
      toast.error(formatApiError(e?.response?.data?.detail) || "Refresh failed");
    } finally {
      setRefreshing(false);
    }
  };

  const startCheckout = async (packageId) => {
    setCreating(true);
    try {
      const { data } = await api.post("/payments/v1/checkout/session", {
        package_id: packageId,
        origin_url: window.location.origin,
      });
      window.location.href = data.url;
    } catch (e) {
      toast.error(formatApiError(e?.response?.data?.detail) || "Checkout failed");
      setCreating(false);
    }
  };

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent
        data-testid="wallet-sheet"
        side="right"
        className="bg-[#0A0A0A] border-l border-zinc-800 text-white w-full sm:max-w-md p-0 rounded-none overflow-y-auto"
      >
        <SheetHeader className="p-5 border-b border-zinc-800">
          <SheetTitle className="font-heading text-2xl uppercase tracking-tight text-white">
            Wallet
          </SheetTitle>
          <div className="flex items-end justify-between">
            <div>
              <div className="text-[10px] uppercase tracking-[0.2em] text-zinc-500">Trading Balance</div>
              <div className="font-mono text-4xl font-black text-[#00E676]" data-testid="wallet-balance">
                ${formatMoney(user.balance)}
              </div>
            </div>
            <div className="text-[10px] uppercase tracking-wider font-bold text-zinc-500 text-right">
              <div>{user.username}</div>
              <div className="text-zinc-700">{user.email}</div>
            </div>
          </div>
        </SheetHeader>

        {/* tabs */}
        <div className="grid grid-cols-2 border-b border-zinc-800">
          <button
            onClick={() => setTab("crypto")}
            data-testid="wallet-tab-crypto"
            className={`h-10 text-[11px] uppercase tracking-[0.15em] font-bold flex items-center justify-center gap-1.5 ${
              tab === "crypto" ? "bg-zinc-900 text-white" : "text-zinc-500 hover:text-white"
            }`}
          >
            <Coins weight="bold" size={13} /> Crypto
          </button>
          <button
            onClick={() => setTab("card")}
            data-testid="wallet-tab-card"
            className={`h-10 text-[11px] uppercase tracking-[0.15em] font-bold flex items-center justify-center gap-1.5 ${
              tab === "card" ? "bg-zinc-900 text-white" : "text-zinc-500 hover:text-white"
            }`}
          >
            <CreditCard weight="bold" size={13} /> Card
          </button>
        </div>

        {tab === "crypto" && (
          <div className="p-5 space-y-4">
            <div className="flex items-center justify-between">
              <div>
                <div className="panel-title">Deposit Addresses</div>
                <p className="text-[11px] text-zinc-500 mt-1">
                  Send native tokens (MATIC/ETH/SOL). Click <span className="text-[#00E676] font-bold">Refresh</span> to sweep on-chain deposits.
                </p>
              </div>
              <button
                onClick={refreshDeposits}
                disabled={refreshing}
                data-testid="wallet-refresh-button"
                className="h-9 px-3 bg-[#00E676] hover:bg-[#00C853] text-black font-bold text-xs uppercase tracking-wider flex items-center gap-1.5 disabled:opacity-40"
              >
                <ArrowsClockwise size={12} weight="bold" className={refreshing ? "spin-slow" : ""} />
                {refreshing ? "Sweeping…" : "Refresh"}
              </button>
            </div>

            {Object.entries(user.wallets || {}).map(([chain, w]) => {
              const info = CHAIN_INFO[chain] || { label: chain, color: "#71717a", symbol: "?" };
              const rpcReady = stripeCfg?.chains?.[`${chain}_rpc`];
              return (
                <div key={chain} className="border border-zinc-800 p-3" data-testid={`wallet-chain-${chain}`}>
                  <div className="flex items-center justify-between mb-3">
                    <div className="flex items-center gap-2">
                      <div className="w-2 h-2" style={{ background: info.color }} />
                      <span className="font-heading font-bold uppercase tracking-wider text-sm">{info.label}</span>
                      <span className="text-[10px] font-mono text-zinc-500">{info.symbol}</span>
                    </div>
                    <span className={`text-[10px] font-mono font-bold ${rpcReady ? "text-[#00E676]" : "text-zinc-600"}`}>
                      {rpcReady ? "● LISTENER ON" : "○ NO RPC"}
                    </span>
                  </div>
                  <div className="flex items-start gap-3">
                    <div className="bg-white p-1.5 shrink-0">
                      <QRCodeCanvas value={w.address} size={72} level="M" />
                    </div>
                    <div className="min-w-0 flex-1">
                      <div className="text-[9px] uppercase tracking-wider text-zinc-500 mb-1">Address</div>
                      <div className="font-mono text-[11px] text-white break-all leading-snug" data-testid={`wallet-address-${chain}`}>
                        {w.address}
                      </div>
                      <button
                        onClick={() => copy(w.address)}
                        data-testid={`wallet-copy-${chain}`}
                        className="mt-2 flex items-center gap-1.5 h-6 px-2 border border-zinc-800 hover:border-zinc-500 text-[10px] uppercase tracking-wider text-zinc-400 hover:text-white"
                      >
                        <Copy size={10} weight="bold" /> Copy
                      </button>
                    </div>
                  </div>
                </div>
              );
            })}

            {deposits.length > 0 && (
              <div className="border border-zinc-800">
                <div className="px-3 py-2 border-b border-zinc-800">
                  <span className="panel-title">Recent Deposits</span>
                </div>
                {deposits.map((d, i) => (
                  <div key={i} className="grid grid-cols-3 px-3 py-1.5 border-b border-zinc-800/30 font-mono text-xs">
                    <span className="uppercase text-zinc-400">{d.chain}</span>
                    <span className="text-zinc-300">{d.native_amount.toFixed(4)}</span>
                    <span className="text-right text-[#00E676]">+${d.usd_credited.toFixed(2)}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {tab === "card" && (
          <div className="p-5 space-y-4" data-testid="wallet-card-tab">
            {!stripeCfg.stripe_enabled ? (
              <div className="border border-zinc-800 p-4 bg-black text-center">
                <CreditCard weight="duotone" size={28} className="text-zinc-600 mx-auto mb-2" />
                <p className="text-xs text-zinc-400">
                  Card payments are <span className="text-[#F59E0B] font-bold">disabled</span>.
                </p>
                <p className="text-[10px] text-zinc-600 mt-2">
                  Admin can enable Stripe in <code className="text-zinc-400">/admin</code>.
                </p>
              </div>
            ) : (
              <>
                <div>
                  <div className="panel-title">Add Funds (Stripe)</div>
                  <p className="text-[11px] text-zinc-500 mt-1">
                    One-tap card top-up. Funds credit instantly on success.
                  </p>
                </div>
                <div className="grid grid-cols-2 gap-2">
                  {packages.map((p) => (
                    <button
                      key={p.id}
                      onClick={() => startCheckout(p.id)}
                      disabled={creating}
                      data-testid={`wallet-pkg-${p.id}`}
                      className="border border-zinc-800 hover:border-[#00E676] bg-[#0A0A0A] hover:bg-[#00E676]/5 p-4 text-left transition-colors disabled:opacity-40"
                    >
                      <div className="text-[10px] uppercase tracking-[0.15em] text-zinc-500 mb-1">{p.label}</div>
                      <div className="font-mono text-2xl font-black text-white">${p.amount.toFixed(0)}</div>
                      <div className="text-[10px] text-[#00E676] uppercase tracking-wider mt-1">Buy</div>
                    </button>
                  ))}
                </div>
                <p className="text-[10px] text-zinc-600 leading-relaxed">
                  Stripe Checkout opens in a new flow. After payment you return here and balance updates automatically.
                </p>
              </>
            )}
          </div>
        )}
      </SheetContent>
    </Sheet>
  );
}
