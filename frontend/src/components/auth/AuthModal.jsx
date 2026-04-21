import { useState } from "react";
import { useAuth } from "../../context/AuthContext";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "../ui/dialog";
import { Button } from "../ui/button";
import { Input } from "../ui/input";
import { Label } from "../ui/label";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "../ui/tabs";
import { toast } from "sonner";

export default function AuthModal({ open, onOpenChange, defaultTab = "login" }) {
  const { login, register, formatApiError } = useAuth();
  const [tab, setTab] = useState(defaultTab);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [username, setUsername] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  const submit = async (e) => {
    e.preventDefault();
    setErr("");
    setBusy(true);
    try {
      if (tab === "login") {
        await login(email, password);
        toast.success("Welcome back.");
      } else {
        await register(email, password, username || undefined);
        toast.success("Account created. $1,000 demo balance added.");
      }
      setEmail(""); setPassword(""); setUsername(""); setErr("");
      onOpenChange(false);
    } catch (e2) {
      setErr(formatApiError(e2?.response?.data?.detail) || e2.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent
        data-testid="auth-modal"
        className="sm:max-w-md bg-[#0A0A0A] border border-zinc-800 rounded-none text-white p-0"
      >
        <div className="p-6 border-b border-zinc-800">
          <DialogHeader>
            <DialogTitle className="font-heading text-2xl uppercase tracking-tight">
              BetYes Terminal
            </DialogTitle>
            <p className="text-xs text-zinc-400 mt-1 tracking-[0.15em] uppercase">
              Yes / No sports prediction markets
            </p>
          </DialogHeader>
        </div>
        <div className="p-6">
          <Tabs value={tab} onValueChange={setTab}>
            <TabsList className="w-full rounded-none bg-zinc-900 p-1 mb-5">
              <TabsTrigger
                value="login"
                data-testid="auth-tab-login"
                className="flex-1 rounded-none text-xs uppercase tracking-wider data-[state=active]:bg-zinc-800"
              >
                Sign In
              </TabsTrigger>
              <TabsTrigger
                value="register"
                data-testid="auth-tab-register"
                className="flex-1 rounded-none text-xs uppercase tracking-wider data-[state=active]:bg-zinc-800"
              >
                Create Account
              </TabsTrigger>
            </TabsList>

            <form onSubmit={submit} className="space-y-4">
              <TabsContent value="register" className="space-y-4 mt-0">
                <div>
                  <Label className="text-xs uppercase tracking-[0.15em] text-zinc-400">Handle</Label>
                  <Input
                    data-testid="auth-username-input"
                    value={username}
                    onChange={(e) => setUsername(e.target.value)}
                    placeholder="trader_01"
                    maxLength={24}
                    className="mt-1 bg-black border-zinc-800 rounded-none font-mono focus:border-zinc-500"
                  />
                </div>
              </TabsContent>

              <div>
                <Label className="text-xs uppercase tracking-[0.15em] text-zinc-400">Email</Label>
                <Input
                  data-testid="auth-email-input"
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  required
                  placeholder="you@domain.com"
                  className="mt-1 bg-black border-zinc-800 rounded-none font-mono focus:border-zinc-500"
                />
              </div>
              <div>
                <Label className="text-xs uppercase tracking-[0.15em] text-zinc-400">Password</Label>
                <Input
                  data-testid="auth-password-input"
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                  minLength={6}
                  placeholder="••••••••"
                  className="mt-1 bg-black border-zinc-800 rounded-none font-mono focus:border-zinc-500"
                />
              </div>

              {err && (
                <div data-testid="auth-error" className="text-xs text-[#FF3B30] font-mono border border-[#FF3B30]/30 bg-[#FF3B30]/10 p-2">
                  ! {err}
                </div>
              )}

              <Button
                type="submit"
                disabled={busy}
                data-testid="auth-submit-button"
                className="w-full rounded-none bg-[#00E676] hover:bg-[#00C853] text-black font-bold uppercase tracking-wider h-11"
              >
                {busy ? "..." : tab === "login" ? "Access Terminal" : "Create Account"}
              </Button>
              <p className="text-[11px] text-zinc-500 text-center">
                By continuing you agree to BetYes terms. Demo mode — no real money.
              </p>
            </form>
          </Tabs>
        </div>
      </DialogContent>
    </Dialog>
  );
}
