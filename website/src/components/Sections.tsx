import { useEffect, useState, type ReactNode } from "react";
import { motion } from "motion/react";
import { REPO_URL, compact, type RepoStats } from "../lib/github";
import { Card, Count, Item, Reveal, Section, StarIcon, SubHeading, asset, fadeUp } from "./ui";

// ---------------------------------------------------------------- how it works

const STEPS = [
  { n: 1, tone: "bg-green-500/15 text-green-400", title: "It remembers your connection",
    body: "Your home internet or your VPN becomes a “safe place”. IPGuard checks it every few seconds and instantly when your network changes." },
  { n: 2, tone: "bg-red-500/15 text-red-400", title: "It notices a change",
    body: "If your internet address or country changes, it double-checks with a second server, so a glitch never fools it." },
  { n: 3, tone: "bg-sky-300/15 text-sky-300", title: "It pauses your chosen apps",
    body: "They freeze at once, then close a few seconds later. Websites you blocked stay blocked for every app. One click and everything comes back." },
];

export function HowItWorks() {
  return (
    <Section id="how" eyebrow="How it works" title="Three steps. No settings needed."
      sub="Install it, pick the apps that must never use the wrong connection, and forget about it. IPGuard does the rest, in under a second.">
      <Reveal className="grid gap-4 md:grid-cols-3">
        {STEPS.map((s) => (
          <Card key={s.n}>
            <div className={`mb-3 grid size-[38px] place-items-center rounded-xl font-extrabold ${s.tone}`}>{s.n}</div>
            <h3 className="mb-1.5 text-lg font-bold leading-snug">{s.title}</h3>
            <p className="text-[15px] text-dim">{s.body}</p>
          </Card>
        ))}
      </Reveal>
    </Section>
  );
}

// ---------------------------------------------------------------- see it

function Media({ children }: { children: ReactNode }) {
  return (
    <div className="overflow-hidden rounded-2xl border border-line bg-black shadow-[0_40px_120px_rgba(0,0,0,.5)]">{children}</div>
  );
}

export function SeeIt() {
  return (
    <Section id="see" eyebrow="See it" title="The real app on macOS"
      sub="The connection moves from Frankfurt to Amsterdam. The chat app is frozen at once and closed 4 seconds later. The demo uses example addresses.">
      <Reveal>
        <Item>
          <Media>
            <video className="block h-auto w-full" src={asset("demo-macos.mp4")} poster={asset("macos-frozen.jpg")} controls muted loop playsInline preload="metadata" />
          </Media>
        </Item>
      </Reveal>

      <Reveal className="mt-20">
        <Item>
          <h2 className="text-3xl font-extrabold leading-tight tracking-tight md:text-[42px]">On Windows &amp; Linux</h2>
          <p className="mt-3 max-w-2xl text-dim text-pretty">
            Made to be easy for everyone: one clear sentence about what's happening, big buttons, plain words, a short welcome guide, light and dark themes, and three text sizes.
          </p>
        </Item>
      </Reveal>
      <Reveal className="mt-9 grid gap-4 md:grid-cols-2">
        {[
          ["desktop-home.png", "IPGuard on Windows and Linux: You're protected", "Everything is fine"],
          ["desktop-paused-dark.png", "IPGuard on Windows and Linux: apps paused for your safety, dark mode", "Connection changed: apps paused (dark mode)"],
        ].map(([src, alt, caption]) => (
          <Item key={src}>
            <figure>
              <motion.div whileHover={{ scale: 1.015 }} transition={{ type: "spring", stiffness: 260, damping: 24 }}>
                <Media>
                  <img className="block h-auto w-full" src={asset(src)} alt={alt} loading="lazy" />
                </Media>
              </motion.div>
              <figcaption className="mt-2 text-sm text-dim">{caption}</figcaption>
            </figure>
          </Item>
        ))}
      </Reveal>
    </Section>
  );
}

// ---------------------------------------------------------------- features

const FEATURES = [
  ["⏸", "Pause on change", "Choose per app: always allow, pause when the connection changes, or never allow."],
  ["🌐", "Block websites", "Block a site, link or address for the whole computer, always or only after a change."],
  ["🔒", "Lockdown", "Optionally cut off the internet on a change, except your home network, your VPN and allowed sites."],
  ["🗺", "Who's online", "See which app talks to which country and company, and block it with one click."],
  ["📍", "Safe places", "Trust your VPN's exit addresses or whole countries. Everything else counts as a change."],
  ["🧾", "History", "A plain-language log of everything IPGuard noticed and did."],
];

export function Features() {
  return (
    <Section eyebrow="Everything inside" title="Small app, strong protection">
      <Reveal className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3" stagger={0.06}>
        {FEATURES.map(([icon, title, body]) => (
          <Card key={title}>
            <h3 className="mb-1.5 flex items-center gap-2 text-lg font-bold leading-snug">
              <span aria-hidden="true">{icon}</span>
              {title}
            </h3>
            <p className="text-[15px] text-dim">{body}</p>
          </Card>
        ))}
      </Reveal>
    </Section>
  );
}

// ---------------------------------------------------------------- download

type OS = "win" | "mac" | "linux";
const RELEASE = `${REPO_URL}/releases/latest/download`;
const DOWNLOADS: { os: OS; name: string; detail: string; cta: string; href: string; icon: ReactNode }[] = [
  { os: "win", name: "Windows", detail: "Windows 10 & 11 · 64-bit · .zip", cta: "Download for Windows", href: `${RELEASE}/ipguard-windows-x64.zip`,
    icon: <svg className="size-11" viewBox="0 0 48 48"><path fill="#38bdf8" d="M4 9l16-2v16H4zm18-2.3L44 4v19H22zM4 25h16v16L4 39zm18 0h22v19l-22-3z" /></svg> },
  { os: "mac", name: "macOS", detail: "macOS 15 or newer · Apple silicon · .zip", cta: "Download for Mac", href: `${RELEASE}/ipguard-macos.zip`,
    icon: <svg className="size-11" viewBox="0 0 48 48"><path fill="#e2e8f0" d="M33 25.5c0-4.6 3.8-6.8 4-6.9-2.2-3.2-5.6-3.6-6.8-3.7-2.9-.3-5.6 1.7-7.1 1.7-1.5 0-3.7-1.7-6.1-1.6-3.1 0-6 1.8-7.6 4.6-3.3 5.6-.8 14 2.3 18.6 1.6 2.2 3.4 4.7 5.8 4.6 2.3-.1 3.2-1.5 6-1.5s3.6 1.5 6.1 1.5c2.5 0 4.1-2.3 5.6-4.5 1.8-2.6 2.5-5.1 2.5-5.2-.1 0-4.8-1.8-4.7-7.6zM28.4 12c1.3-1.6 2.2-3.7 1.9-5.9-1.9.1-4.2 1.3-5.5 2.9-1.2 1.4-2.3 3.600-2 5.8 2.1.1 4.3-1.1 5.6-2.8z" /></svg> },
  { os: "linux", name: "Linux", detail: "64-bit · needs nftables · .tar.gz", cta: "Download for Linux", href: `${RELEASE}/ipguard-linux-x86_64.tar.gz`,
    icon: <svg className="size-11" viewBox="0 0 48 48"><ellipse cx="24" cy="26" rx="13" ry="17" fill="#e2e8f0" /><ellipse cx="24" cy="30" rx="8" ry="11" fill="#fff" /><circle cx="19.5" cy="18" r="2.2" fill="#0f172a" /><circle cx="28.5" cy="18" r="2.2" fill="#0f172a" /><path d="M20 23h8l-4 4z" fill="#f59e0b" /><ellipse cx="15" cy="43" rx="6" ry="3" fill="#f59e0b" /><ellipse cx="33" cy="43" rx="6" ry="3" fill="#f59e0b" /></svg> },
];

function detectOS(): OS | null {
  const ua = navigator.userAgent;
  return /Windows/.test(ua) ? "win" : /Mac/.test(ua) ? "mac" : /Linux|X11/.test(ua) && !/Android/.test(ua) ? "linux" : null;
}

export function Download({ stats }: { stats: RepoStats | null }) {
  const [mine, setMine] = useState<OS | null>(null);
  useEffect(() => setMine(detectOS()), []);
  // The visitor's system goes first.
  const list = mine ? [...DOWNLOADS].sort((a, b) => Number(b.os === mine) - Number(a.os === mine)) : DOWNLOADS;

  return (
    <Section id="download" eyebrow="Download" title="Free. For every computer." sub="Direct downloads of the latest version.">
      <Reveal className="grid gap-4 md:grid-cols-3">
        {list.map((d) => {
          const isMine = d.os === mine;
          return (
            <motion.a
              key={d.os}
              layout
              href={d.href}
              variants={fadeUp}
              whileHover={{ y: -4 }}
              transition={{ type: "spring", stiffness: 300, damping: 26 }}
              className={`relative flex h-full flex-col rounded-[20px] border p-6 text-slate-100 transition-colors hover:no-underline ${
                isMine
                  ? "border-green-500 shadow-[0_0_0_1px_#22c55e,0_20px_60px_rgba(34,197,94,.15)]"
                  : "border-line bg-card hover:border-slate-600"
              }`}
            >
              {isMine && <span className="absolute top-5 right-5 text-xs font-bold text-green-400">Your system</span>}
              <div className="mb-3.5">{d.icon}</div>
              <b className="text-xl">{d.name}</b>
              <small className="mt-0.5 mb-5 text-sm text-dim">{d.detail}</small>
              <span className={`mt-auto self-start rounded-xl px-4 py-2.5 text-[15px] font-bold ${isMine ? "bg-green-500 text-green-950" : "bg-white/8"}`}>
                {d.cta}
              </span>
            </motion.a>
          );
        })}
      </Reveal>

      <Reveal className="mt-4">
        <Item className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3.5 rounded-2xl border border-line bg-card px-5 py-4">
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-sm text-dim">
            {stats?.version && (
              <span className="text-slate-100">
                Latest <b className="font-extrabold">{stats.version}</b>
              </span>
            )}
            <a href={`${REPO_URL}/releases/latest`}>What's new</a>
            <a href={`${REPO_URL}/releases`}>All versions</a>
            <a href={REPO_URL}>Source code</a>
            {stats && (
              <span className="text-slate-100">
                <Count value={compact(stats.forks)} className="font-extrabold" /> forks
              </span>
            )}
          </div>
          <motion.a
            href={REPO_URL}
            whileHover={{ scale: 1.04 }}
            whileTap={{ scale: 0.96 }}
            className="flex h-10 items-center gap-2.5 rounded-xl border border-amber-400/35 bg-amber-400/12 pr-1.5 pl-3.5 text-[15px] font-bold text-slate-100 transition-colors hover:bg-amber-400/20 hover:no-underline"
          >
            <motion.span whileHover={{ rotate: 72 }} transition={{ type: "spring", stiffness: 300, damping: 12 }}>
              <StarIcon />
            </motion.span>
            Star on GitHub
            {stats ? (
              <span className="flex h-7 items-center rounded-lg bg-black/25 px-2.5 text-sm">
                <Count value={compact(stats.stars)} />
              </span>
            ) : (
              <span className="w-2" />
            )}
          </motion.a>
        </Item>
      </Reveal>
    </Section>
  );
}

// ---------------------------------------------------------------- help

const START = [
  ["Windows", <>Unzip and open <code>IPGuard.exe</code>, then click <i>Yes</i> when Windows asks for permission. If a blue SmartScreen box appears, click <i>More info → Run anyway</i>.</>],
  ["macOS", <>Unzip and move <code>IPGuard.app</code> to Applications. The first time, right-click it and choose <i>Open</i>. Enter your password once to allow website blocking.</>],
  ["Linux", <>Install <code>nftables</code>, extract the file and run <code>./ipguard/ipguard</code>. Enter your password once to allow website blocking.</>],
] as const;

const HOOD = [
  ["Pause apps", "SIGSTOP → SIGKILL", "SIGSTOP → SIGKILL", "Suspend → Terminate"],
  ["Block addresses", "pf anchor", <>nftables <code>inet ipguard</code></>, "Windows Firewall rules"],
  ["Block websites", "/etc/hosts", "/etc/hosts", "drivers\\etc\\hosts"],
] as const;

export function Help() {
  return (
    <Section id="help" eyebrow="Help" title="Getting started">
      <Reveal className="grid gap-4 md:grid-cols-3">
        {START.map(([name, body]) => (
          <Card key={name}>
            <h3 className="mb-1.5 text-lg font-bold">{name}</h3>
            <p className="text-[15px] text-dim">{body}</p>
          </Card>
        ))}
      </Reveal>

      <Reveal>
        <Item>
          <SubHeading>Under the hood</SubHeading>
          <div className="overflow-x-auto rounded-2xl border border-line bg-card">
            <table className="w-full min-w-[560px] border-collapse text-left text-[15px]">
              <thead>
                <tr className="border-b border-line text-dim">
                  <th className="px-4 py-3 font-semibold" />
                  {["macOS", "Linux", "Windows"].map((h) => <th key={h} className="px-4 py-3 font-semibold">{h}</th>)}
                </tr>
              </thead>
              <tbody>
                {HOOD.map(([row, ...cells]) => (
                  <tr key={row} className="border-b border-line last:border-0">
                    <td className="px-4 py-3">{row}</td>
                    {cells.map((c, i) => <td key={i} className="px-4 py-3">{c}</td>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Item>
      </Reveal>

      <Reveal>
        <Item>
          <SubHeading>Undo everything</SubHeading>
          <p className="mb-5 text-dim">If you ever need every rule removed at once:</p>
          <pre className="overflow-x-auto rounded-2xl border border-line bg-[#0b1220] px-5 py-4 font-mono text-sm leading-relaxed">
{`# Linux / macOS
sudo /usr/local/libexec/ipguard-helper clear

# Windows (as administrator)
IPGuard.exe --clear`}
          </pre>
        </Item>
      </Reveal>
    </Section>
  );
}

// ---------------------------------------------------------------- footer

export function Footer({ stats }: { stats: RepoStats | null }) {
  return (
    <footer className="mx-auto mt-28 mb-12 max-w-6xl px-5 text-sm text-dim">
      <div className="flex flex-wrap items-center justify-center gap-x-2.5 gap-y-1.5">
      <span>IPGuard · free and open source</span>
      <span aria-hidden="true">·</span>
      <a href={REPO_URL}>GitHub</a>
      {stats && (
        <>
          <span aria-hidden="true">·</span>
          <span className="flex items-center gap-1.5 text-slate-100">
            <StarIcon /> <Count value={compact(stats.stars)} className="font-bold" /> stars
          </span>
        </>
      )}
      </div>
      <p className="mt-3 text-center text-xs text-slate-500">
        Earth textures by <a href="https://www.solarsystemscope.com/textures/">Solar System Scope</a>, licensed{" "}
        <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>.
      </p>
    </footer>
  );
}
