import { useEffect, useState } from "react";
import { useAuth } from "../../context/AuthContext";
import { Button } from "../ui/button";
import { Wallet, SignOut, ShieldCheck, ChartLineUp, User } from "@phosphor-icons/react";
import { formatMoney } from "../../lib/api";

export default function Header({ onOpenAuth, onOpenWallet, onOpenAdmin }) {
  const { user, logout } = useAuth();
  const [clock, setClock] = useState("");

  useEffect(() => {
    const tick = () => {
      const d = new Date();
      setClock(
        d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", second: "2-digit" }) + " UTC" +
        (-d.getTimezoneOffset() / 60 >= 0 ? "+" : "") + (-d.getTimezoneOffset() / 60)
      );
    };
    tick();
    const t = setInterval(tick, 1000);
    return () => clearInterval(t);
  }, []);

  return (
    <header data-testid="app-header" className="h-14 border-b border-zinc-800 bg-black flex items-center justify-between px-4 shrink-0">
      <div className="flex items-center gap-6">
        <div className="flex items-center gap-2">
          <div className="w-7 h-7 bg-[#00E676] flex items-center justify-center">
            <ChartLineUp weight="bold" size={18} className="text-black" />
          </div>
          <div>
            <div className="font-heading font-black text-lg uppercase tracking-tight leading-none">
              BetYes<span className="text-[#00E676]">.</span>
            </div>
            <div className="text-[9px] text-zinc-500 uppercase tracking-[0.25em] leading-none mt-0.5">
              Sports · Yes/No · LMSR
            </div>
          </div>
        </div>
        <div className="hidden md:flex items-center gap-4 text-[11px] text-zinc-500 uppercase tracking-[0.15em] font-mono">
          <span>v1.0</span>
          <span className="text-[#00E676]">● LIVE</span>
          <span data-testid="header-clock">{clock}</span>
        </div>
      </div>

      <div className="flex items-center gap-2">
        {user && user !== false && (
          <>
            <button
              data-testid="header-wallet-button"
              onClick={onOpenWallet}
              className="flex items-center gap-2 px-3 h-9 border border-zinc-800 hover:border-zinc-600 bg-zinc-950 hover:bg-zinc-900 transition-colors"
            >
              <Wallet weight="bold" size={16} className="text-[#00E676]" />
              <div className="flex flex-col items-start leading-none">
                <span className="text-[9px] text-zinc-500 uppercase tracking-[0.15em]">Balance</span>
                <span className="font-mono text-sm font-bold text-white" data-testid="header-balance">
                  ${formatMoney(user.balance)}
                </span>
              </div>
            </button>
            {user.role === "admin" && (
              <button
                data-testid="header-admin-button"
                onClick={onOpenAdmin}
                className="flex items-center gap-2 px-3 h-9 border border-zinc-800 hover:border-[#F59E0B] bg-zinc-950 hover:bg-[#F59E0B]/10 transition-colors"
              >
                <ShieldCheck weight="bold" size={16} className="text-[#F59E0B]" />
                <span className="text-xs uppercase tracking-wider text-[#F59E0B] font-bold hidden sm:inline">Admin</span>
              </button>
            )}
            <div className="flex items-center gap-2 px-3 h-9 border border-zinc-800 bg-zinc-950">
              <User weight="bold" size={14} className="text-zinc-400" />
              <span className="text-xs font-mono text-zinc-300 hidden sm:inline" data-testid="header-username">
                {user.username}
              </span>
            </div>
            <button
              data-testid="header-logout-button"
              onClick={logout}
              title="Logout"
              className="w-9 h-9 border border-zinc-800 hover:border-[#FF3B30] bg-zinc-950 hover:bg-[#FF3B30]/10 flex items-center justify-center transition-colors"
            >
              <SignOut weight="bold" size={15} className="text-zinc-400 hover:text-[#FF3B30]" />
            </button>
          </>
        )}
        {(!user || user === false) && (
          <>
            <Button
              data-testid="header-signin-button"
              onClick={() => onOpenAuth("login")}
              variant="outline"
              className="rounded-none border-zinc-800 bg-zinc-950 hover:bg-zinc-900 text-white h-9 uppercase tracking-wider text-xs"
            >
              Sign In
            </Button>
            <Button
              data-testid="header-signup-button"
              onClick={() => onOpenAuth("register")}
              className="rounded-none bg-[#00E676] hover:bg-[#00C853] text-black font-bold h-9 uppercase tracking-wider text-xs"
            >
              Get $1,000
            </Button>
          </>
        )}
      </div>
    </header>
  );
}
