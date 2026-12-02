import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";

import { Suspense } from "react";

import { ApiStatus } from "@/components/api-status";
import { SessionsSidebar } from "@/components/sessions-sidebar";
import "./globals.css";

// globals.css reads --font-sans and --font-geist-mono for Tailwind's font-sans/mono.
const geistSans = Geist({ variable: "--font-sans", subsets: ["latin"] });
const geistMono = Geist_Mono({ variable: "--font-geist-mono", subsets: ["latin"] });

export const metadata: Metadata = {
  title: "Text-to-SQL Agent",
  description: "Ask questions about the Pagila DVD-rental database in plain English.",
};

// The app shell: header on top, this browser's conversations on the left, and the
// page (the chat) in the main area. Only the main area scrolls.
export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={`${geistSans.variable} ${geistMono.variable} h-full antialiased`}>
      <body className="flex h-full flex-col">
        <header className="flex h-14 shrink-0 items-center justify-between border-b px-4">
          <span className="font-semibold tracking-tight">Text-to-SQL Agent</span>
          <ApiStatus />
        </header>
        <div className="flex min-h-0 flex-1">
          <aside className="hidden w-64 shrink-0 flex-col gap-2 border-r p-4 md:flex">
            {/* Reads the URL (?s=), which is only known in the browser: Suspense lets
                the rest of the page render on the server without it. */}
            <Suspense>
              <SessionsSidebar />
            </Suspense>
          </aside>
          <main className="flex min-w-0 flex-1 flex-col overflow-y-auto">{children}</main>
        </div>
      </body>
    </html>
  );
}
