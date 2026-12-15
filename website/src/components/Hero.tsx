import { useEffect, useRef, useState } from "react";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import type { SceneHandle } from "../lib/scene";
import { AWAY, HOME, type Phase } from "../lib/story";
import { asset } from "./ui";

const STEPS: { phase: Phase; label: string }[] = [
  { phase: "watch", label: "1 · Watching" },
  { phase: "change", label: "2 · Change spotted" },
  { phase: "paused", label: "3 · Apps paused" },
  { phase: "closed", label: "4 · Closed" },
  { phase: "trust", label: "5 · You decide" },
];

function statusFor(phase: Phase, countdown: number) {
  switch (phase) {
    case "watch": return { icon: "✓", alert: false, title: "You're protected", text: `${HOME.city} · ${HOME.ip}` };
    case "change": return { icon: "!", alert: true, title: "Your connection changed", text: `VPN dropped · now ${AWAY.city} · ${AWAY.ip}` };
    case "paused": return { icon: "❚❚", alert: true, title: "Apps paused for your safety", text: `Closing chosen apps in ${countdown}…` };
    case "closed": return { icon: "❚❚", alert: true, title: "Chosen apps closed", text: "They can't start again until you say it's OK" };
    case "trust": return { icon: "✓", alert: false, title: "“It's OK — trust this connection”", text: "Amsterdam is now a safe place · apps can run again" };
  }
}

const ease = [0.22, 1, 0.36, 1] as const;

export function Hero() {
  const canvas = useRef<HTMLCanvasElement>(null);
  const scene = useRef<SceneHandle | null>(null);
  const reduce = useReducedMotion() ?? false;
  const [phase, setPhase] = useState<Phase>("watch");
  const [countdown, setCountdown] = useState(4);
  const [playing, setPlaying] = useState(true);
  const [webgl, setWebgl] = useState(true);

  useEffect(() => {
    // ?t=7 jumps to a moment of the story (handy for sharing or testing); ?still freezes it there.
    const q = new URLSearchParams(location.search);
    const startPlaying = !reduce && !q.has("still");
    setPlaying(startPlaying);
    let disposed = false;
    // three.js is heavy: load it after the page is interactive.
    import("../lib/scene").then(({ createScene }) => {
      if (disposed || !canvas.current) return;
      try {
        scene.current = createScene(canvas.current, {
          onPhase: setPhase,
          onCountdown: setCountdown,
          startAt: q.has("t") ? Math.max(0, Number(q.get("t")) || 0) : 0,
          playing: startPlaying,
          reduceMotion: reduce,
        });
      } catch {
        setWebgl(false);
      }
    });
    return () => {
      disposed = true;
      scene.current?.dispose();
      scene.current = null;
    };
  }, [reduce]);

  const togglePlay = () => {
    const next = !playing;
    setPlaying(next);
    scene.current?.setPlaying(next);
  };

  const s = statusFor(phase, countdown);

  return (
    <header
      id="top"
      className="relative h-svh max-h-[980px] min-h-[680px] overflow-hidden bg-[radial-gradient(1200px_600px_at_50%_45%,#10203d_0%,var(--color-ink)_70%)]"
    >
      <motion.canvas
        ref={canvas}
        aria-label="Animation: IPGuard pauses apps when the internet connection changes"
        initial={{ opacity: 0, scale: 1.04 }}
        animate={{ opacity: 1, scale: 1 }}
        transition={{ duration: 1.4, ease }}
        className="absolute inset-0 block size-full cursor-grab touch-pan-y active:cursor-grabbing"
      />
      {!webgl && (
        <div
          className="absolute inset-0 bg-contain bg-center bg-no-repeat opacity-25"
          style={{ backgroundImage: `url(${asset("macos-frozen.jpg")})` }}
        />
      )}

      {/* headline */}
      <div className="pointer-events-none absolute inset-x-0 top-24 px-5 text-center">
        <motion.h1
          initial={{ opacity: 0, y: 30 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.9, ease, delay: 0.1 }}
          className="text-[clamp(34px,5.4vw,64px)] leading-[1.05] font-black tracking-[-0.03em]"
        >
          Your VPN drops.
          <br />
          <span className="bg-linear-to-r from-green-400 to-cyan-400 bg-clip-text text-transparent">Your apps stop instantly.</span>
        </motion.h1>
        <motion.p
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.9, ease, delay: 0.25 }}
          className="mx-auto mt-4 max-w-2xl text-[clamp(16px,2vw,20px)] text-slate-300/90 text-pretty"
        >
          IPGuard watches your internet connection. The second it changes, it pauses the apps you chose, so nothing slips out without you knowing.
        </motion.p>
      </div>

      {/* status, steps and controls: one aligned column */}
      <motion.div
        initial={{ opacity: 0, y: 30 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.9, ease, delay: 0.45 }}
        className="pointer-events-none absolute inset-x-0 bottom-5 flex flex-col items-center gap-3.5 px-5 md:bottom-6"
      >
        <motion.div
          role="status"
          aria-live="polite"
          layout
          animate={{
            borderColor: s.alert ? "rgba(239,68,68,.55)" : "rgba(255,255,255,.09)",
            boxShadow: s.alert ? "0 0 50px rgba(239,68,68,.25)" : "0 0 0 rgba(0,0,0,0)",
          }}
          transition={{ duration: 0.4 }}
          className="pointer-events-auto flex w-full max-w-[440px] items-center gap-3.5 rounded-2xl border bg-slate-950/70 py-3 pr-5 pl-3.5 backdrop-blur-md"
        >
          <motion.div
            animate={{ backgroundColor: s.alert ? "#ef4444" : "#22c55e", scale: phase === "change" ? [1, 1.15, 1] : 1 }}
            transition={{ duration: 0.4 }}
            className="grid size-[38px] shrink-0 place-items-center rounded-xl text-lg font-extrabold text-white"
          >
            <AnimatePresence mode="wait" initial={false}>
              <motion.span key={s.icon} initial={{ opacity: 0, scale: 0.5 }} animate={{ opacity: 1, scale: 1 }} exit={{ opacity: 0, scale: 0.5 }} transition={{ duration: 0.18 }}>
                {s.icon}
              </motion.span>
            </AnimatePresence>
          </motion.div>
          <div className="min-w-0 flex-1">
            <AnimatePresence mode="wait" initial={false}>
              <motion.div key={phase} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -8 }} transition={{ duration: 0.22 }}>
                <b className="block text-[17px] leading-snug">{s.title}</b>
                <span className="block truncate text-sm text-dim">{s.text}</span>
              </motion.div>
            </AnimatePresence>
          </div>
        </motion.div>

        <ol className="pointer-events-auto flex flex-wrap justify-center gap-2">
          {STEPS.map((st) => {
            const on = st.phase === phase;
            return (
              <li key={st.phase} className="relative">
                {on && (
                  <motion.span
                    layoutId="step-highlight"
                    transition={{ type: "spring", stiffness: 420, damping: 34 }}
                    className="absolute inset-0 rounded-full bg-blue-500"
                  />
                )}
                <span
                  className={`relative block rounded-full border px-3 py-2 text-[11px] leading-none whitespace-nowrap transition-colors sm:text-[13px] ${
                    on ? "border-blue-500 text-white" : "border-line bg-slate-950/55 text-dim"
                  }`}
                >
                  {st.label}
                </span>
              </li>
            );
          })}
        </ol>

        <div className="mt-1.5 flex w-full max-w-[1076px] items-center justify-center gap-3 md:justify-between">
          <p className="hidden text-[13px] text-slate-500 md:block">Drag to turn · it's the real logic of the app</p>
          <div className="pointer-events-auto flex gap-2">
            <motion.button
              whileHover={{ scale: 1.04 }}
              whileTap={{ scale: 0.95 }}
              onClick={() => scene.current?.drop()}
              className="h-[38px] cursor-pointer rounded-xl bg-red-500 px-3.5 text-sm font-bold text-white shadow-[0_8px_30px_rgba(239,68,68,.35)]"
            >
              ⚡ Simulate a VPN drop
            </motion.button>
            <motion.button
              whileHover={{ scale: 1.04 }}
              whileTap={{ scale: 0.95 }}
              onClick={togglePlay}
              className="h-[38px] cursor-pointer rounded-xl border border-line bg-slate-950/70 px-3.5 text-sm text-slate-100 hover:border-slate-500"
            >
              {playing ? "❚❚ Pause" : "▶ Play"}
            </motion.button>
          </div>
        </div>
      </motion.div>
    </header>
  );
}
