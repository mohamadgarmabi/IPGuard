import { createFileRoute } from "@tanstack/react-router";
import { Hero } from "../components/Hero";
import { Nav } from "../components/Nav";
import { Download, Features, Footer, Help, HowItWorks, SeeIt } from "../components/Sections";
import { useRepoStats } from "../lib/github";

export const Route = createFileRoute("/")({
  component: Home,
});

function Home() {
  const stats = useRepoStats();
  return (
    <>
      <Nav stats={stats} />
      <Hero />
      <main className="mx-auto max-w-6xl px-5 md:px-6">
        <HowItWorks />
        <SeeIt />
        <Features />
        <Download stats={stats} />
        <Help />
      </main>
      <Footer stats={stats} />
    </>
  );
}
