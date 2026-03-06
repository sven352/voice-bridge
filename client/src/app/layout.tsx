import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Voice Bridge",
  description: "Real-time audio chat that feels like a human conversation",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en">
      <body className="antialiased">{children}</body>
    </html>
  );
}
