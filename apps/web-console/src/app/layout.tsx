import type { Metadata } from "next";
import { Inter, JetBrains_Mono } from "next/font/google";
import "./globals.css";

const inter = Inter({ subsets: ["latin"], variable: "--font-sans", display: "swap" });
const mono = JetBrains_Mono({ subsets: ["latin"], variable: "--font-mono", display: "swap" });

export const metadata: Metadata = {
  title: "SentinelSCADA — PUMP-101",
  description:
    "Virtual industrial SCADA (Modbus TCP + FUXA) with real-time ML condition monitoring, ISA-18.2 alarm management and CMMS work orders.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`dark ${inter.variable} ${mono.variable}`}>
      <body className="min-h-screen bg-canvas font-sans text-[13px] text-ink antialiased">
        {children}
      </body>
    </html>
  );
}
