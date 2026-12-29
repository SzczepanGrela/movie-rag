import { useQuery } from "@tanstack/react-query";
import { createRoute, useParams } from "@tanstack/react-router";
import { ArrowUpRight } from "lucide-react";
import type { ReactNode } from "react";
import { ErrorState } from "@/components/ErrorState";
import { PageShell } from "@/components/PageShell";
import { Poster } from "@/components/Poster";
import { SectionHeading } from "@/components/SectionHeading";
import { Skeleton } from "@/components/ui/skeleton";
import {
  type CrewMemberOut,
  getMovie,
  type MovieDetail,
  NotFoundError,
} from "@/lib/api";
import { rootRoute } from "@/routes/__root";

export const movieDetailRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/movies/$id",
  component: MovieDetailPage,
});

function MovieDetailPage() {
  const { id } = useParams({ from: movieDetailRoute.id });
  const movieId = Number(id);

  const { data, isLoading, isError, error, refetch } = useQuery<
    MovieDetail,
    Error
  >({
    queryKey: ["movie", movieId],
    queryFn: () => getMovie(movieId),
    retry: (count, error) => !(error instanceof NotFoundError) && count < 1,
  });

  if (isError && !data) {
    return error instanceof NotFoundError ? (
      <ErrorState
        title="Movie not found"
        message="This film is unavailable. Try searching by its title or a scene you remember."
      />
    ) : (
      <ErrorState
        title="Movie details unavailable"
        message="We couldn’t load this film. You can try again or go back to search."
        action={{ label: "Try again", onClick: () => void refetch() }}
      />
    );
  }

  return (
    <PageShell>
      {isLoading && <DetailSkeleton />}
      {data && <DetailBody movie={data} />}
    </PageShell>
  );
}

function DetailSkeleton() {
  return (
    <div className="space-y-8">
      <Skeleton className="h-10 w-3/4" />
      <Skeleton className="h-4 w-1/2" />
      <div className="space-y-3">
        <Skeleton className="h-3 w-full" />
        <Skeleton className="h-3 w-full" />
        <Skeleton className="h-3 w-4/5" />
      </div>
      <div className="space-y-3">
        <Skeleton className="h-3 w-full" />
        <Skeleton className="h-3 w-full" />
        <Skeleton className="h-3 w-3/5" />
      </div>
    </div>
  );
}

function DetailBody({ movie }: { movie: MovieDetail }) {
  const hasSchemaC = movie.schema_c_status === "done";
  const directorAndWriters = movie.crew.filter(
    (c) => c.job === "Director" || c.job === "Writer",
  );
  const topCast = movie.cast.slice(0, 6);
  const topQuotes = movie.quotes.slice(0, 5);

  return (
    <article className="space-y-10">
      <Hero movie={movie} />
      {movie.overview && (
        <Section label="Overview">
          <p className="text-base text-foreground/85 leading-relaxed">
            {movie.overview}
          </p>
        </Section>
      )}
      {topCast.length > 0 && (
        <Section label="Cast">
          <ul className="grid gap-x-6 gap-y-3 sm:grid-cols-2">
            {topCast.map((c) => (
              <li
                key={c.tmdb_url}
                className="min-w-0 break-words border-t py-2 text-sm"
              >
                <a
                  href={c.tmdb_url}
                  aria-label={`${c.name} on TMDB`}
                  className="inline-flex items-center gap-1 font-semibold underline decoration-border underline-offset-4 hover:text-primary focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
                >
                  {c.name}
                  <ArrowUpRight
                    className="size-3.5 shrink-0"
                    aria-hidden="true"
                  />
                </a>
                {c.character && (
                  <span className="mt-1 block text-muted-foreground">
                    {c.character}
                  </span>
                )}
              </li>
            ))}
          </ul>
        </Section>
      )}
      {hasSchemaC && movie.plot_summary && (
        <Section label="Plot summary">
          <p className="text-base text-foreground/85 leading-relaxed whitespace-pre-line">
            {movie.plot_summary}
          </p>
        </Section>
      )}
      {hasSchemaC && movie.atmosphere && (
        <Section label="Atmosphere">
          <p className="text-base text-foreground/85 leading-relaxed italic">
            {movie.atmosphere}
          </p>
        </Section>
      )}
      {hasSchemaC && movie.themes.length > 0 && (
        <Section label="Themes">
          <ChipList items={movie.themes} />
        </Section>
      )}
      {hasSchemaC && topQuotes.length > 0 && (
        <Section label="Quotes">
          <ul className="space-y-3">
            {topQuotes.map((q) => (
              <li key={q.quote_text} className="text-sm text-foreground/85">
                <span className="italic">"{q.quote_text}"</span>
                {q.attributed_to && (
                  <span className="text-muted-foreground">
                    {" "}
                    — {q.attributed_to}
                  </span>
                )}
              </li>
            ))}
          </ul>
        </Section>
      )}
      {directorAndWriters.length > 0 && (
        <Section label="Crew">
          <ul className="space-y-1.5 text-sm">
            {directorAndWriters.map((c) => (
              <CrewRow key={`${c.job}-${c.name}`} member={c} />
            ))}
          </ul>
        </Section>
      )}
      <FilmSources movie={movie} />
    </article>
  );
}

function FilmSources({ movie }: { movie: MovieDetail }) {
  const wikipedia = movie.sources.find(
    (source) =>
      source.source === "wikipedia" &&
      source.source_url?.startsWith("https://en.wikipedia.org/wiki/"),
  )?.source_url;
  const imdb =
    movie.imdb_id && /^tt\d+$/.test(movie.imdb_id)
      ? `https://www.imdb.com/title/${movie.imdb_id}/`
      : null;

  return (
    <Section label="Sources">
      <ul className="space-y-2 text-sm text-muted-foreground [&_a]:text-foreground [&_a]:underline [&_a]:underline-offset-4">
        <li>
          <a href={`https://www.themoviedb.org/movie/${movie.tmdb_id}`}>TMDB</a>
          {" for film metadata, cast and artwork."}
        </li>
        {imdb && (
          <li>
            <a href={imdb}>IMDb</a>
            {" for the title record."}
          </li>
        )}
        {wikipedia && (
          <li>
            Plot text adapted from the <a href={wikipedia}>Wikipedia article</a>
            {" under "}
            <a href="https://creativecommons.org/licenses/by-sa/4.0/">
              CC BY-SA 4.0
            </a>
            .
          </li>
        )}
        {movie.schema_c_status === "done" && (
          <li>Plot summaries and scene descriptions were generated with AI.</li>
        )}
      </ul>
    </Section>
  );
}

function Hero({ movie }: { movie: MovieDetail }) {
  const metaParts = [
    movie.year?.toString(),
    movie.runtime ? `${movie.runtime} min` : null,
    movie.original_language?.toUpperCase(),
  ].filter(Boolean);

  return (
    <header className="flex flex-col gap-6 sm:flex-row">
      <Poster
        key={movie.id}
        poster={movie.poster}
        size="full"
        alt={`${movie.title} poster`}
        className="w-40 shrink-0 self-center sm:w-48 sm:self-start"
      />
      <div className="min-w-0 flex-1 space-y-3">
        <div className="flex items-start justify-between gap-4">
          <h1 className="break-words text-4xl font-bold tracking-tight leading-tight">
            {movie.title}
          </h1>
          {movie.vote_average !== null && (
            <span className="shrink-0 rounded-full bg-primary text-primary-foreground px-3 py-1 text-sm font-bold tracking-tight">
              {movie.vote_average.toFixed(1)}★
            </span>
          )}
        </div>
        <div className="flex items-center gap-3 flex-wrap text-sm text-muted-foreground">
          {metaParts.length > 0 && (
            <span className="font-mono">{metaParts.join(" · ")}</span>
          )}
          {movie.genres.length > 0 && (
            <span className="flex items-center gap-1.5 flex-wrap">
              {movie.genres.map((g) => (
                <span
                  key={g.name}
                  className="rounded-full bg-primary/15 text-primary px-2 py-0.5 text-[11px] font-medium"
                >
                  {g.name}
                </span>
              ))}
            </span>
          )}
        </div>
        {movie.tagline && (
          <p className="italic text-muted-foreground text-base">
            "{movie.tagline}"
          </p>
        )}
      </div>
    </header>
  );
}

function Section({ label, children }: { label: string; children: ReactNode }) {
  return (
    <section className="space-y-3">
      <SectionHeading>{label}</SectionHeading>
      {children}
    </section>
  );
}

function ChipList({ items }: { items: string[] }) {
  return (
    <div className="flex flex-wrap gap-2">
      {items.map((item) => (
        <span
          key={item}
          className="rounded-full bg-primary/15 text-primary px-2.5 py-1 text-xs font-medium"
        >
          {item}
        </span>
      ))}
    </div>
  );
}

function CrewRow({ member }: { member: CrewMemberOut }) {
  return (
    <li className="text-foreground/85">
      <span className="text-muted-foreground">{member.job}: </span>
      <span className="font-medium">{member.name}</span>
    </li>
  );
}
