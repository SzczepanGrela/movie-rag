import { Link } from "@tanstack/react-router";
import { ExternalLink } from "lucide-react";

const REPO_URL = "https://github.com/SzczepanGrela/movie-rag";

export function Footer() {
  return (
    <footer className="mx-auto max-w-3xl px-4 pb-10">
      <div className="flex flex-wrap items-center justify-center gap-x-5 gap-y-2 border-t border-border/60 pt-6 text-sm text-muted-foreground">
        <Link
          to="/privacy"
          className="underline underline-offset-4 hover:text-primary"
        >
          Privacy
        </Link>
        <Link
          to="/about"
          hash="terms"
          className="underline underline-offset-4 hover:text-primary"
        >
          Model terms
        </Link>
        <a
          href={REPO_URL}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex items-center gap-1 hover:text-primary transition-colors"
        >
          GitHub
          <ExternalLink className="size-3" aria-hidden="true" />
        </a>
      </div>
    </footer>
  );
}
