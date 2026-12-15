import type { ReactNode } from "react";
import { HeadContent, Outlet, Scripts, createRootRoute } from "@tanstack/react-router";
import { MotionConfig } from "motion/react";
import appCss from "../styles.css?url";

const DESCRIPTION =
  "IPGuard watches your internet connection. If your VPN drops or your country changes, it pauses the apps you chose at once, closes them, and blocks websites. Free for Windows, macOS and Linux.";
const ICON =
  "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E%3Cpath d='M32 3 58 12 56 36 32 61 8 36 6 12Z' fill='%2322c55e'/%3E%3Cpath d='M20 33l9 9 16-19' stroke='%23fff' stroke-width='6' fill='none' stroke-linecap='round' stroke-linejoin='round'/%3E%3C/svg%3E";

export const Route = createRootRoute({
  head: () => ({
    meta: [
      { charSet: "utf-8" },
      { name: "viewport", content: "width=device-width, initial-scale=1" },
      { title: "IPGuard — pauses your apps the moment your VPN drops" },
      { name: "description", content: DESCRIPTION },
      { name: "theme-color", content: "#070b14" },
      { property: "og:title", content: "IPGuard" },
      { property: "og:description", content: "Pauses your apps the moment your VPN drops. Windows, macOS, Linux." },
      { property: "og:image", content: `${import.meta.env.BASE_URL}macos-frozen.jpg` },
    ],
    links: [
      { rel: "stylesheet", href: appCss },
      { rel: "icon", href: ICON },
    ],
  }),
  component: () => (
    <RootDocument>
      <Outlet />
    </RootDocument>
  ),
});

function RootDocument({ children }: Readonly<{ children: ReactNode }>) {
  return (
    <html lang="en">
      <head>
        <HeadContent />
      </head>
      <body>
        <MotionConfig reducedMotion="user">{children}</MotionConfig>
        <Scripts />
      </body>
    </html>
  );
}
