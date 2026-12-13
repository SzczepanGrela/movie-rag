export {};

declare global {
  interface TurnstileRenderOptions {
    sitekey: string;
    action?: string;
    callback?: (token: string) => void;
    "error-callback"?: () => void;
    "expired-callback"?: () => void;
    "timeout-callback"?: () => void;
    retry?: "auto" | "never";
    size?: "normal" | "flexible" | "compact";
    appearance?: "always" | "execute" | "interaction-only";
    execution?: "render" | "execute";
  }
  interface Turnstile {
    render: (el: HTMLElement, opts: TurnstileRenderOptions) => string;
    execute: (
      container: string | HTMLElement,
      opts?: Partial<TurnstileRenderOptions>,
    ) => void;
    remove: (widgetId?: string) => void;
  }
  interface Window {
    turnstile?: Turnstile;
  }
}
