import type { Metadata, Viewport } from "next";
import { GeistMono } from "geist/font/mono";
import { GeistSans } from "geist/font/sans";
import { Toaster } from "sonner";
import "./globals.css";

// The pixel K, inline: it needs no extra file, so the tab icon shows wherever the app runs.
const ICON = "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 16 16' shape-rendering='crispEdges'%3E%3Crect width='16' height='16' fill='%230d0d0d'/%3E%3Cpath fill='%23fff' d='M3 1h2v14H3zM5 7h2v2H5zM7 5h2v2H7zM7 9h2v2H7zM9 3h2v2H9zM9 11h2v2H9zM11 1h2v2h-2zM11 13h2v2h-2z'/%3E%3C/svg%3E";
export const metadata: Metadata = { title: "Kestrel", description: "Team browser accounts, with a Reddit outreach agent", icons: { icon: ICON } };
export const viewport: Viewport = { width: "device-width", initialScale: 1 };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${GeistSans.variable} ${GeistMono.variable}`} suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: "try{var t=localStorage.getItem('kestrel-theme');if(t==='light'||t==='dark')document.documentElement.dataset.theme=t}catch(e){}" }} />
      </head>
      <body>
        {children}
        <Toaster position="bottom-center" theme="system" style={{ pointerEvents: "auto" }} toastOptions={{ classNames: { toast: "!rounded-xl !border-line !shadow-pop !font-sans" } }} />
      </body>
    </html>
  );
}
