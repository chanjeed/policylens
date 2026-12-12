import type { Metadata } from "next";
import type { ReactNode } from "react";
import Providers from "@/components/providers/providers";
import { GeistSans } from "geist/font/sans";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "Review Queue · PolicyLens", template: "%s · PolicyLens" },
  description: "Prior authorization review workbench",
  robots: { index: false, follow: false },
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" className={GeistSans.variable}>
      <body>
        <a className="skip-link" href="#main-content">Skip to content</a>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
