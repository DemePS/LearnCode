import { useRef, useState, type ComponentPropsWithoutRef } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import rehypeHighlight from "rehype-highlight";
import remarkGfm from "remark-gfm";

/** A fenced code block's own copy button, reading the rendered text at click time (not the raw
 * markdown source) so it copies exactly what's on screen, syntax highlighting included. */
function CodeBlock({ children, ...props }: ComponentPropsWithoutRef<"pre">) {
  const ref = useRef<HTMLPreElement>(null);
  const [copied, setCopied] = useState(false);

  function handleCopy() {
    // textContent on the <pre> itself would also pick up the button's own label ("Copy"/"Copied"),
    // since the button lives inside it -- read the <code> child's text instead.
    const text = ref.current?.querySelector("code")?.textContent ?? ref.current?.textContent ?? "";
    navigator.clipboard?.writeText(text).then(
      () => {
        setCopied(true);
        setTimeout(() => setCopied(false), 1500);
      },
      () => {
        // Older desktop apps and some embedded webviews refuse the clipboard call -- nothing to
        // show for that beyond just not flipping to "Copied".
      },
    );
  }

  return (
    <pre {...props} ref={ref}>
      <button type="button" className={`md-copy-btn${copied ? " copied" : ""}`} onClick={handleCopy}>
        {copied ? "Copied" : "Copy"}
      </button>
      {children}
    </pre>
  );
}

const components: Components = { pre: CodeBlock };

/** The actual markdown renderer -- split out of Md.tsx so react-markdown/remark-gfm/rehype-highlight
 * (which pulls in highlight.js, by far the heaviest thing this app ships) load as their own chunk
 * instead of sitting in the bundle every screen has to download first, including the ones that never
 * render a line of markdown (sign-in, the objective screen, the project list). See Md.tsx. */
export default function MdContent({ children }: { children: string }) {
  return (
    <ReactMarkdown
      remarkPlugins={[remarkGfm]}
      rehypePlugins={[[rehypeHighlight, { detect: false, ignoreMissing: true }]]}
      components={components}
    >
      {children}
    </ReactMarkdown>
  );
}
