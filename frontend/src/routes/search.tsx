import { useQuery } from "@tanstack/react-query";
import { createRoute, Link, useRouterState } from "@tanstack/react-router";
import { ArrowUpRight, Search, Sparkles } from "lucide-react";
import { type FormEvent, useEffect, useRef } from "react";
import { PageShell } from "@/components/PageShell";
import { Poster } from "@/components/Poster";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import {
  MAX_QUERY_LENGTH,
  SearchRequestError,
  type SearchResponse,
  searchMovies,
} from "@/lib/api";
import { useAskAvailability } from "@/lib/askAvailability";
import { rootRoute } from "@/routes/__root";

declare module "@tanstack/react-router" {
  interface HistoryState {
    movieQuery?: string;
  }
}

const POSTER_BASE = "https://movierag-assets.grela.dev/posters";

const EXAMPLES = [
  {
    title: "Robot & Frank",
    posterId: 84329,
    query: "a lonely robot finds friendship",
  },
  {
    title: "Jurassic Park",
    posterId: 329,
    query: "children hide from raptors in a kitchen",
  },
  {
    title: "Whiplash",
    posterId: 244786,
    query: "a music teacher throws a chair at his drummer",
  },
  {
    title: "Inception",
    posterId: 27205,
    query: "a thief enters people’s dreams to steal secrets",
  },
];

export function SearchPage() {
  const submitted = useRouterState({
    select: (state) => state.location.state.movieQuery ?? "",
  });
  const navigate = searchRoute.useNavigate();
  const searchInput = useRef<HTMLInputElement>(null);
  const { data: askAvailable } = useAskAvailability();

  const { data, isFetching, isError, error, refetch } = useQuery<
    SearchResponse,
    Error
  >({
    queryKey: ["search", submitted],
    queryFn: ({ signal }) => searchMovies(submitted, 10, signal),
    enabled: !!submitted,
    retry: false,
  });

  useEffect(() => {
    if (searchInput.current) searchInput.current.value = submitted;
  }, [submitted]);

  function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const query = String(
      new FormData(e.currentTarget).get("query") ?? "",
    ).trim();
    if (!query || isFetching) return;
    searchInput.current?.focus();
    if (query === submitted) {
      void refetch();
    } else {
      submitSearch(query);
    }
  }

  function submitSearch(q: string) {
    void navigate({ state: (previous) => ({ ...previous, movieQuery: q }) });
  }

  const showSkeleton = isFetching && !data;
  const hasResults = data && !isFetching && data.results.length > 0;
  const noResults = data && !isFetching && data.results.length === 0;

  return (
    <PageShell mainClassName="max-w-5xl py-10 sm:py-16">
      <header className="mb-6 space-y-3">
        <h1 className="max-w-2xl text-4xl font-bold leading-[1.05] tracking-tight sm:text-6xl">
          What’s that film?
        </h1>
        <p className="max-w-xl text-base text-muted-foreground sm:text-lg">
          Describe a scene, plot or mood you remember. MovieRAG will find films
          that match and show the passages that led to them.
        </p>
      </header>

      <form
        onSubmit={handleSubmit}
        className="flex max-w-3xl gap-2 rounded-xl border border-input bg-card p-1.5 focus-within:border-primary/60"
      >
        <Input
          ref={searchInput}
          type="text"
          name="query"
          aria-label="Describe a film"
          required
          maxLength={MAX_QUERY_LENGTH}
          placeholder="a lonely robot finds friendship…"
          defaultValue={submitted}
          className="min-w-0 border-0 bg-transparent text-base shadow-none placeholder:text-muted-foreground focus-visible:ring-0"
        />
        <Button
          type="submit"
          disabled={isFetching}
          className="gap-1.5 px-3 font-semibold sm:px-5"
        >
          <Search className="size-4" aria-hidden="true" />
          Search
        </Button>
      </form>

      {askAvailable && (
        <div className="mt-3">
          <Link
            to="/ask"
            className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-primary transition-colors"
          >
            <Sparkles className="size-4" aria-hidden="true" />
            Ask AI for help identifying a film
          </Link>
        </div>
      )}

      {!submitted && (
        <section
          className="mt-10 border-t pt-6"
          aria-labelledby="examples-heading"
        >
          <h2 id="examples-heading" className="mb-4 text-xl font-semibold">
            Try a search
          </h2>
          <ul className="grid grid-cols-2 gap-3 sm:grid-cols-4 sm:gap-4">
            {EXAMPLES.map(({ title, posterId, query }) => (
              <li key={posterId}>
                <button
                  type="button"
                  onClick={() => {
                    searchInput.current?.focus();
                    submitSearch(query);
                  }}
                  className="group flex h-full w-full flex-col rounded-lg border bg-card text-left hover:border-primary/50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
                >
                  <Poster
                    poster={{
                      thumb_url: `${POSTER_BASE}/w154/${posterId}.jpg`,
                      url: `${POSTER_BASE}/w500/${posterId}.jpg`,
                      blurhash: null,
                    }}
                    size="thumb"
                    alt=""
                    className="w-full rounded-b-none"
                    sizes="(min-width: 64rem) 236px, (min-width: 40rem) 22vw, 46vw"
                  />
                  <span className="block w-full p-3">
                    <span className="flex items-start justify-between gap-1 text-sm font-semibold group-hover:text-primary">
                      {title}
                      <ArrowUpRight
                        className="size-4 shrink-0"
                        aria-hidden="true"
                      />
                    </span>
                    <span className="mt-1 block text-sm text-muted-foreground">
                      {query}
                    </span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}

      {showSkeleton && (
        <div
          className="mt-8 space-y-3"
          role="status"
          aria-label="Searching films"
        >
          {[0, 1, 2].map((i) => (
            <Card key={i} className="overflow-hidden">
              <CardHeader>
                <Skeleton className="h-5 w-3/5" />
              </CardHeader>
              <CardContent className="space-y-2">
                <Skeleton className="h-3 w-1/3" />
                <Skeleton className="h-3 w-full" />
                <Skeleton className="h-3 w-4/5" />
              </CardContent>
            </Card>
          ))}
        </div>
      )}

      {isError && (
        <Card className="mt-8 border-destructive/60 bg-destructive/10">
          <CardContent className="space-y-3 py-6">
            <p className="text-destructive font-medium text-sm" role="alert">
              {error instanceof SearchRequestError && error.status === 429
                ? "Too many searches. Wait a moment before trying again."
                : "Search is unavailable. Try again in a moment."}
            </p>
            <Button
              type="button"
              variant="outline"
              aria-disabled={isFetching}
              onClick={() => {
                if (!isFetching) void refetch();
              }}
            >
              Try again
            </Button>
          </CardContent>
        </Card>
      )}

      {noResults && (
        <Card className="mt-8">
          <CardContent
            className="break-words py-12 text-center text-muted-foreground"
            role="status"
          >
            <p>
              No results for “{submitted}”. Try describing a different scene or
              detail.
            </p>
          </CardContent>
        </Card>
      )}

      {hasResults && (
        <section className="mt-8 space-y-3" aria-label="Search results">
          <p
            className="text-sm font-medium text-muted-foreground"
            role="status"
          >
            <span>
              {data.results.length}{" "}
              {data.results.length === 1 ? "result" : "results"}
            </span>
          </p>
          {data.results.map((r) => {
            const matchPct = Math.round(r.score * 100);
            return (
              <Link
                key={r.movie_id}
                to="/movies/$id"
                params={{ id: String(r.movie_id) }}
                className="block rounded-lg focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
              >
                <Card className="group cursor-pointer gap-0 border-border/80 py-0 hover:border-primary/50">
                  <div className="flex gap-3 p-3 sm:gap-5 sm:p-4">
                    <Poster
                      poster={r.poster}
                      size="thumb"
                      alt=""
                      className="w-20 shrink-0 self-start sm:w-28"
                    />
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
                        <h3 className="text-lg font-semibold leading-tight tracking-tight group-hover:text-primary sm:text-xl">
                          {r.title}
                        </h3>
                        <div className="flex items-baseline gap-2 shrink-0">
                          {r.year ? (
                            <span className="font-mono text-[11px] text-muted-foreground tracking-wider">
                              {r.year}
                            </span>
                          ) : null}
                          <span className="text-xs font-medium text-primary">
                            {matchPct}% similarity
                          </span>
                        </div>
                      </div>
                      <p className="mt-2 text-xs font-medium text-muted-foreground">
                        Matching passage
                      </p>
                      <p className="mt-1 line-clamp-3 text-sm text-foreground/85 leading-relaxed sm:line-clamp-4">
                        {r.best_chunk.text}
                      </p>
                    </div>
                  </div>
                </Card>
              </Link>
            );
          })}
        </section>
      )}
    </PageShell>
  );
}

export const searchRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/",
  component: SearchPage,
});
