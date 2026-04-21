import { useAuth } from "../../context/AuthContext";
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "../ui/sheet";
import { QRCodeCanvas } from "qrcode.react";
import { Copy } from "@phosphor-icons/react";
import { toast } from "sonner";
import { formatMoney } from "../../lib/api";

const CHAIN_INFO = {
  polygon: { label: "Polygon", color: "#8247E5", symbol: "MATIC" },
  base:    { label: "Base",    color: "#0052FF", symbol: "ETH"   },
  solana:  { label: "Solana",  color: "#14F195", symbol: "SOL"   },
};

export default function WalletSheet({ open, onOpenChange }) {
  const { user } = useAuth();
  if (!user || user === false) return null;

  const copy = (s) => {
    navigator.clipboard.writeText(s);
    toast.success("Address copied");
  };

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent
        data-testid="wallet-sheet"
        side="right"
        className="bg-[#0A0A0A] border-l border-zinc-800 text-white w-full sm:max-w-md p-0 rounded-none"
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

        <div className="p-5 space-y-4 overflow-y-auto">
          <div>
            <div className="panel-title mb-2">Deposit Addresses</div>
            <p className="text-[11px] text-zinc-500 leading-relaxed mb-4">
              Send USDC or native tokens to any of these auto-generated addresses. Deposits credit your
              balance once confirmed on-chain. <span className="text-[#F59E0B]">Testnet demo mode — do NOT send real funds.</span>
            </p>
          </div>

          {Object.entries(user.wallets || {}).map(([chain, w]) => {
            const info = CHAIN_INFO[chain] || { label: chain, color: "#71717a", symbol: "?" };
            return (
              <div key={chain} className="border border-zinc-800 p-3" data-testid={`wallet-chain-${chain}`}>
                <div className="flex items-center justify-between mb-3">
                  <div className="flex items-center gap-2">
                    <div className="w-2 h-2" style={{ background: info.color }} />
                    <span className="font-heading font-bold uppercase tracking-wider text-sm">{info.label}</span>
                    <span className="text-[10px] font-mono text-zinc-500">{info.symbol}</span>
                  </div>
                  <span className="text-[10px] font-mono text-zinc-600">chain: {w.chain_id}</span>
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

          <div className="border border-zinc-800 p-3 bg-black">
            <div className="panel-title mb-2">Stripe (Card)</div>
            <p className="text-[11px] text-zinc-500">
              Card payments are <span className="text-[#F59E0B] font-bold">disabled</span>. Admin can enable them
              in the admin panel. When enabled, you'll see a "Add funds with card" option here.
            </p>
          </div>
        </div>
      </SheetContent>
    </Sheet>
  );
}
