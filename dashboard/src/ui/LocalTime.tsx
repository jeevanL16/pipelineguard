import React from "react";
import {
  formatIsoDate,
  formatIsoDateTime,
  formatRelativeTimeAgo,
  formatShortAge,
  formatUtcIso,
} from "../features/findings/utils";

export function LocalTime({
  iso,
  mode = "datetime",
  prefix = "",
  suffix = "",
  fallback = "—",
  className = "",
}: {
  iso?: string | null;
  mode?: "relative" | "datetime" | "date" | "short-age";
  prefix?: string;
  suffix?: string;
  fallback?: string;
  className?: string;
}) {
  if (!iso) {
    return <span className={className}>{fallback}</span>;
  }

  let label: string;
  if (mode === "relative") {
    label = formatRelativeTimeAgo(iso);
  } else if (mode === "date") {
    label = formatIsoDate(iso);
  } else if (mode === "short-age") {
    label = formatShortAge(iso);
  } else {
    label = formatIsoDateTime(iso);
  }

  const utcTooltip = formatUtcIso(iso);
  const parsed = Date.parse(iso);
  const dateTimeAttr = Number.isNaN(parsed) ? undefined : new Date(parsed).toISOString();

  return (
    <time
      dateTime={dateTimeAttr}
      title={utcTooltip}
      className={className}
    >
      {prefix}
      {label}
      {suffix}
    </time>
  );
}
