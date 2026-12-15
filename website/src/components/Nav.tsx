import { useState } from "react";
import { AnimatePresence, motion, useMotionValueEvent, useScroll } from "motion/react";
import { REPO_URL, compact, type RepoStats } from "../lib/github";
import { Count, Logo, StarIcon } from "./ui";

const LINKS = [
  ["#how", "How it works"],
  ["#see", "See it"],
  ["#download", "Download"],
  ["#help", "Help"],
] as const;

export function Nav({ stats }: { stats: RepoStats | null }) {
  const { scrollY } = useScroll();
  const [scrolled, setScrolled] = useState(false);
  useMotionValueEvent(scrollY, "change", (y) => setScrolled(y > 24));

  return (
    <motion.nav
      initial={{ y: -64, opacity: 0 }}
      animate={{ y: 0, opacity: 1 }}
      transition={{ duration: 0.6, ease: [0.22, 1, 0.36, 1] }}
      className={`fixed inset-x-0 top-0 z-30 border-b backdrop-blur-xl transition-colors duration-300 ${
        scrolled ? "border-line bg-ink/75" : "border-transparent bg-ink/30"
      }`}
    >
      <div className="mx-auto flex h-16 max-w-6xl items-center gap-6 px-5 md:px-6">
        <a href="#top" className="flex items-center gap-2.5 text-[19px] font-extrabold text-slate-100 hover:no-underline">
          <Logo />
          IPGuard
        </a>
        <div className="ml-auto flex items-center gap-6 text-[15px]">
          {LINKS.map(([href, label]) => (
            <a key={href} href={href} className="hidden text-dim transition-colors hover:text-slate-100 hover:no-underline md:block">
              {label}
            </a>
          ))}
          <motion.a
            href={REPO_URL}
            aria-label="IPGuard on GitHub"
            whileHover={{ scale: 1.03 }}
            whileTap={{ scale: 0.97 }}
            className="flex h-9 items-center gap-2 rounded-[10px] border border-line pr-1.5 pl-3.5 text-slate-100 transition-colors hover:border-slate-500 hover:no-underline"
          >
            <GitHubMark />
            GitHub
            <AnimatePresence initial={false}>
              {stats ? (
                <motion.span
                  key="stars"
                  title={`${stats.stars.toLocaleString()} stars on GitHub`}
                  initial={{ opacity: 0, width: 0 }}
                  animate={{ opacity: 1, width: "auto" }}
                  className="flex h-6 items-center gap-1.5 overflow-hidden rounded-md bg-white/8 px-2 text-[13px] font-bold"
                >
                  <StarIcon />
                  <Count value={compact(stats.stars)} />
                </motion.span>
              ) : (
                <span className="w-2" />
              )}
            </AnimatePresence>
          </motion.a>
        </div>
      </div>
    </motion.nav>
  );
}

function GitHubMark() {
  return (
    <svg className="size-4 fill-current" viewBox="0 0 16 16" aria-hidden="true">
      <path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27s1.36.09 2 .27c1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.01 8.01 0 0 0 16 8c0-4.42-3.58-8-8-8z" />
    </svg>
  );
}
