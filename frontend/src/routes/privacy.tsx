import { createRoute } from "@tanstack/react-router";
import { PageShell } from "@/components/PageShell";
import { rootRoute } from "@/routes/__root";

function PrivacyPage() {
  return (
    <PageShell mainClassName="max-w-2xl">
      <article className="space-y-8 text-base leading-relaxed [&_a]:underline [&_a]:underline-offset-4 [&_h2]:mb-2 [&_h2]:text-xl [&_h2]:font-semibold">
        <h1 className="text-4xl font-bold tracking-tight">Privacy</h1>
        <section>
          <h2>Search</h2>
          <p>
            MovieRAG works without an account. Search sends your description to
            the MovieRAG server to find matching films. The application has no
            server-side search history. Your browser can keep your last
            submitted search in the current tab’s navigation history so Back can
            restore the results.
          </p>
        </section>
        <section>
          <h2>Ask AI</h2>
          <p>
            When you submit a question, Cloudflare Turnstile checks the request
            for abuse. Groq receives the question and relevant catalogue
            excerpts to generate the answer. Avoid including private details in
            your questions.
          </p>
          <p className="mt-2">
            MovieRAG stores a fingerprint of a used verification token and the
            admission time window to enforce usage limits. Old admission rows
            are cleared when new requests are admitted.
          </p>
        </section>
        <section>
          <h2>Traffic and diagnostics</h2>
          <p>
            Search and Ask AI use separate per-IP limits in server memory. Ask
            AI also limits verified requests over a rolling hour. Inactive
            hourly counters are removed on the next verified request after
            expiry.
          </p>
          <p className="mt-2">
            When an AI stream ends, MovieRAG logs a random stream ID, the
            connection outcome, duration and whether the server freed the slot.
            These records exclude your question, answer and verification token.
          </p>
          <p className="mt-2">
            Cloudflare handles site traffic and delivers the catalogue images.
            Its traffic analytics can include source IP addresses. MovieRAG’s
            routine access logs record a request ID, path, method, status and
            duration. Application logs are rotated by size.
          </p>
        </section>
        <section>
          <h2>Contact</h2>
          <p>
            Szczepan Grela operates MovieRAG. For privacy questions or requests
            about your data, email{" "}
            <a href="mailto:contact@grela.dev">contact@grela.dev</a>.
          </p>
        </section>
      </article>
    </PageShell>
  );
}

export const privacyRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/privacy",
  component: PrivacyPage,
});
