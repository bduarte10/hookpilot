import type { Metadata } from "next";
import type { ReactNode } from "react";
import "./globals.css";

export const metadata: Metadata = {
  title: "HookPilot — Customer Integration & Webhook Control Plane",
  description:
    "Inspect webhooks, catch schema drift, enforce idempotency, and replay failed deliveries with confidence.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-screen antialiased selection:bg-sky-500/30">
        {children}
      </body>
    </html>
  );
}
