import { useQuery } from "@tanstack/react-query";

export function useAskAvailability() {
  return useQuery({
    queryKey: ["ask-availability"],
    queryFn: async () => {
      const response = await fetch("/health", { cache: "no-store" });
      if (!response.ok) return false;
      const health = await response.json();
      return health.ask_ai_enabled === true;
    },
    retry: false,
    staleTime: 30_000,
  });
}
