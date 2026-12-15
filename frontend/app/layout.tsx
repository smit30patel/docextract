import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import "./globals.css";
import { SiteHeader } from "@/components/site-header";
import { Toaster } from "@/components/ui/sonner";
import { TooltipProvider } from "@/components/ui/tooltip";
import { WakeBanner } from "@/components/wake-banner";

const sans = Geist({ variable: "--font-sans", subsets: ["latin"] });
const mono = Geist_Mono({ variable: "--font-mono", subsets: ["latin"] });

export const metadata: Metadata = {
  title: "DocExtract: messy documents to clean data",
  description:
    "Upload an invoice, receipt or lab report and get validated JSON, with a confidence score on every field and a human review step.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={`${sans.variable} ${mono.variable} h-full antialiased`}>
      <body className="flex min-h-full flex-col">
        <TooltipProvider delay={150}>
          <SiteHeader />
          <WakeBanner />
          <main className="flex flex-1 flex-col">{children}</main>
          <footer className="border-t py-6 text-center text-xs text-muted-foreground">
            DocExtract is a portfolio demo. All documents are synthetic. Built with FastAPI,
            Next.js and Claude.
          </footer>
          <Toaster theme="light" position="bottom-right" />
        </TooltipProvider>
      </body>
    </html>
  );
}
