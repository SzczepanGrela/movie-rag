import { Film } from "lucide-react";
import { useState } from "react";
import { Blurhash } from "react-blurhash";
import type { PosterData } from "@/lib/api";
import { cn } from "@/lib/utils";

type PosterProps = {
  poster: PosterData | null;
  size: "thumb" | "full";
  alt: string;
  className?: string;
  sizes?: string;
};

const imgLayer =
  "absolute inset-0 size-full object-cover transition-opacity motion-reduce:transition-none";

export function Poster({ poster, size, alt, className, sizes }: PosterProps) {
  const [mainStatus, setMainStatus] = useState<"pending" | "loaded" | "failed">(
    "pending",
  );
  const [thumbLoaded, setThumbLoaded] = useState(false);
  const base = "relative aspect-[2/3] overflow-hidden rounded-lg bg-card";

  // On the detail (full), layer the smaller thumb under the full image: it is
  // already cached from the list, so it paints instantly and the full poster
  // sharpens in on top. Blurhash stays as the base for direct navigation.
  const isFull = size === "full";
  const mainSrc = isFull ? poster?.url : poster?.thumb_url;
  const placeholder = !poster || (mainStatus === "failed" && !thumbLoaded);

  return (
    <div className={cn(base, className)}>
      {placeholder && (
        <div
          className="absolute inset-0 grid place-items-center"
          aria-hidden="true"
        >
          <Film className="h-1/3 w-1/3 text-muted-foreground/35" />
        </div>
      )}
      {poster?.blurhash && !placeholder && (
        <Blurhash
          hash={poster.blurhash}
          width="100%"
          height="100%"
          resolutionX={32}
          resolutionY={48}
          punch={1}
          className="absolute inset-0"
        />
      )}
      {isFull && poster && (
        <img
          src={poster.thumb_url}
          alt=""
          aria-hidden="true"
          onLoad={() => setThumbLoaded(true)}
          className={cn(
            imgLayer,
            "duration-200",
            thumbLoaded ? "opacity-100" : "opacity-0",
          )}
        />
      )}
      {mainSrc && (
        <img
          src={mainSrc}
          srcSet={
            sizes && poster
              ? `${poster.thumb_url} 154w, ${poster.url} 500w`
              : undefined
          }
          sizes={sizes}
          alt={alt}
          loading={isFull ? "eager" : "lazy"}
          fetchPriority={isFull ? "high" : "auto"}
          onLoad={() => setMainStatus("loaded")}
          onError={() => setMainStatus("failed")}
          className={cn(
            imgLayer,
            "duration-500",
            mainStatus === "loaded" ? "opacity-100" : "opacity-0",
          )}
        />
      )}
    </div>
  );
}
