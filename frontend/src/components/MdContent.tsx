import ReactMarkdown from "react-markdown";
import rehypeHighlight from "rehype-highlight";
import remarkGfm from "remark-gfm";

/** The actual markdown renderer -- split out of Md.tsx so react-markdown/remark-gfm/rehype-highlight
 * (which pulls in highlight.js, by far the heaviest thing this app ships) load as their own chunk
 * instead of sitting in the bundle every screen has to download first, including the ones that never
 * render a line of markdown (sign-in, the objective screen, the project list). See Md.tsx. */
export default function MdContent({ children }: { children: string }) {
  return (
    <ReactMarkdown
      remarkPlugins={[remarkGfm]}
      rehypePlugins={[[rehypeHighlight, { detect: false, ignoreMissing: true }]]}
    >
      {children}
    </ReactMarkdown>
  );
}
