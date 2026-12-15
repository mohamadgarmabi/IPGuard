import type { ReactNode } from "react";
import { motion, type Variants } from "motion/react";

export const asset = (name: string) => `${import.meta.env.BASE_URL}${name}`;

const ease = [0.22, 1, 0.36, 1] as const;

export const fadeUp: Variants = {
  hidden: { opacity: 0, y: 24 },
  show: { opacity: 1, y: 0, transition: { duration: 0.7, ease } },
};

/** Fades its children up once, when scrolled into view; staggers direct `<Item>` children. */
export function Reveal({ children, className, stagger = 0.08 }: { children: ReactNode; className?: string; stagger?: number }) {
  return (
    <motion.div
      className={className}
      initial="hidden"
      whileInView="show"
      viewport={{ once: true, amount: 0.15 }}
      variants={{ hidden: {}, show: { transition: { staggerChildren: stagger } } }}
    >
      {children}
    </motion.div>
  );
}

export function Item({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <motion.div className={className} variants={fadeUp}>
      {children}
    </motion.div>
  );
}

export function Section({ id, eyebrow, title, sub, children }: {
  id?: string; eyebrow: string; title: ReactNode; sub?: ReactNode; children: ReactNode;
}) {
  return (
    <section id={id} className="pt-24 md:pt-32">
      <Reveal>
        <Item>
          <p className="text-sm font-bold uppercase tracking-[0.12em] text-green-400">{eyebrow}</p>
          <h2 className="mt-2 text-3xl font-extrabold leading-tight tracking-tight text-balance md:text-[42px]">{title}</h2>
          {sub && <p className="mt-3 max-w-2xl text-dim text-pretty">{sub}</p>}
        </Item>
      </Reveal>
      <div className="mt-9">{children}</div>
    </section>
  );
}

export function SubHeading({ children }: { children: ReactNode }) {
  return <h3 className="mt-16 mb-5 text-2xl font-extrabold tracking-tight">{children}</h3>;
}

/** A card that lifts slightly on hover. */
export function Card({ children, className = "" }: { children: ReactNode; className?: string }) {
  return (
    <motion.div
      variants={fadeUp}
      whileHover={{ y: -4 }}
      transition={{ type: "spring", stiffness: 300, damping: 24 }}
      className={`h-full rounded-2xl border border-line bg-card p-6 transition-colors hover:border-slate-600 ${className}`}
    >
      {children}
    </motion.div>
  );
}

export function StarIcon({ className = "size-3.5" }: { className?: string }) {
  return (
    <svg className={`${className} shrink-0 fill-amber-400`} viewBox="0 0 24 24" aria-hidden="true">
      <path d="M12 2.5l2.9 6.1 6.6.8-4.9 4.6 1.3 6.6L12 17.3l-5.9 3.3 1.3-6.6L2.5 9.4l6.6-.8z" />
    </svg>
  );
}

export function Logo({ className = "size-6.5" }: { className?: string }) {
  return (
    <svg className={className} viewBox="0 0 64 64" aria-hidden="true">
      <path d="M32 3 58 12 56 36 32 61 8 36 6 12Z" fill="#22c55e" />
      <path d="M20 33l9 9 16-19" stroke="#fff" strokeWidth="6" fill="none" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

/** A number that animates in when it first becomes known. */
export function Count({ value, className = "" }: { value: string; className?: string }) {
  return (
    <motion.span
      key={value}
      initial={{ opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.4, ease }}
      className={`tabular-nums ${className}`}
    >
      {value}
    </motion.span>
  );
}
