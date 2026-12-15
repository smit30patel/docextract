import Link from "next/link";
import { FileText } from "lucide-react";
import { API_URL } from "@/lib/api";

export function SiteHeader() {
  return (
    <header className="sticky top-0 z-20 border-b bg-background/90 backdrop-blur">
      <div className="mx-auto flex h-14 max-w-7xl items-center justify-between px-6">
        <Link href="/" className="flex items-center gap-2 font-semibold tracking-tight">
          <span className="flex size-7 items-center justify-center rounded-md bg-primary text-primary-foreground">
            <FileText className="size-4" />
          </span>
          DocExtract
        </Link>
        <nav className="flex items-center gap-6 text-sm text-muted-foreground">
          <Link href="/" className="hover:text-foreground">
            Try it
          </Link>
          <Link href="/evals" className="hover:text-foreground">
            Evals
          </Link>
          <a
            href={`${API_URL}/docs`}
            target="_blank"
            rel="noreferrer"
            className="hover:text-foreground"
          >
            API docs
          </a>
        </nav>
      </div>
    </header>
  );
}
