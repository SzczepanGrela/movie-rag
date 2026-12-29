import { useImperativeHandle, useRef } from "react";

const SITE_KEY = import.meta.env.VITE_TURNSTILE_SITE_KEY;
const SDK_URL =
  "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";
const SDK_WAIT_MS = 8_000;
const CHALLENGE_WAIT_MS = 120_000;

export type TurnstileHandle = {
  execute: (signal: AbortSignal) => Promise<string | null>;
};

type Props = { ref?: React.Ref<TurnstileHandle> };

function loadSdk() {
  if (window.turnstile || document.querySelector(`script[src="${SDK_URL}"]`))
    return;

  const script = document.createElement("script");
  script.src = SDK_URL;
  script.async = true;
  script.addEventListener("error", () => script.remove(), { once: true });
  document.head.append(script);
}

export function Turnstile({ ref }: Props) {
  const containerRef = useRef<HTMLDivElement | null>(null);

  useImperativeHandle(ref, () => ({
    execute: (signal) =>
      new Promise<string | null>((resolve, reject) => {
        if (!SITE_KEY) {
          resolve(null);
          return;
        }
        const el = containerRef.current;
        if (!el || signal.aborted) {
          reject(new Error("turnstile_unavailable"));
          return;
        }

        let sdk: Window["turnstile"];
        let widgetId: string | undefined;
        let timer: number | undefined;
        let settled = false;
        const sdkDeadline = performance.now() + SDK_WAIT_MS;

        const finish = (error: Error | null, token?: string) => {
          if (settled) return;
          settled = true;
          window.clearTimeout(timer);
          signal.removeEventListener("abort", cancel);
          try {
            if (widgetId) sdk?.remove(widgetId);
          } finally {
            if (error) reject(error);
            else resolve(token ?? null);
          }
        };
        const cancel = () => finish(new DOMException("Aborted", "AbortError"));
        const fail = () => finish(new Error("turnstile_failed"));

        const start = () => {
          sdk = window.turnstile;
          if (!sdk) {
            if (performance.now() >= sdkDeadline) fail();
            else timer = window.setTimeout(start, 100);
            return;
          }
          timer = window.setTimeout(fail, CHALLENGE_WAIT_MS);
          try {
            widgetId = sdk.render(el, {
              sitekey: SITE_KEY,
              action: "ask_ai",
              execution: "execute",
              appearance: "interaction-only",
              retry: "never",
              callback: (token) => finish(null, token),
              "error-callback": fail,
              "expired-callback": fail,
              "timeout-callback": fail,
            });
            if (settled) sdk.remove(widgetId);
            else sdk.execute(el);
          } catch {
            fail();
          }
        };

        signal.addEventListener("abort", cancel, { once: true });
        loadSdk();
        start();
      }),
  }));

  if (!SITE_KEY) return null;
  return <div ref={containerRef} />;
}
