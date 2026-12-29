import { createRouter } from "@tanstack/react-router";
import { rootRoute } from "@/routes/__root";
import { aboutRoute } from "@/routes/about";
import { askRoute } from "@/routes/ask";
import { movieDetailRoute } from "@/routes/movie-detail";
import { privacyRoute } from "@/routes/privacy";
import { searchRoute } from "@/routes/search";

const routeTree = rootRoute.addChildren([
  searchRoute,
  movieDetailRoute,
  askRoute,
  aboutRoute,
  privacyRoute,
]);

export const router = createRouter({ routeTree });

declare module "@tanstack/react-router" {
  interface Register {
    router: typeof router;
  }
}
