import { lazy, Suspense } from "react";

/** The agent writes GitHub-flavored markdown (tables especially, for things like "how we'll scale
 * down dbt" comparisons) -- plain react-markdown doesn't parse GFM tables/strikethrough/task lists
 * without remark-gfm, and fenced code needs rehype-highlight/highlight.js to be coloured instead of
 * flat monochrome text. Used everywhere a block renders agent-written markdown, so no block forgets
 * it.
 *
 * Lazy: see MdContent.tsx for why. The fallback is the raw, unrendered text rather than nothing --
 * it shows for one request, the first time this chunk is ever fetched in a session, and raw markdown
 * is still readable, which a blank block is not. */
const MdContent = lazy(() => import("./MdContent"));

export function Md({ children }: { children: string }) {
  return (
    <Suspense fallback={<div className="md-loading">{children}</div>}>
      <MdContent>{children}</MdContent>
    </Suspense>
  );
}
