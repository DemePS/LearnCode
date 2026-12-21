import { isValidElement, useEffect, useRef, useState, type ComponentPropsWithoutRef, type ReactNode } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import rehypeHighlight from "rehype-highlight";
import remarkGfm from "remark-gfm";
import mermaid from "mermaid";

type MermaidTheme = "light" | "dark";

// Mirrors styles.css's own light ("Confident Journal") and dark tokens, since mermaid.render bakes
// plain hex colors into the SVG it returns rather than CSS custom properties -- there is no way to
// point a diagram at var(--text) and have it follow the app's theme toggle for free.
const LIGHT_THEME_VARS = {
  background: "#f3f1ec", // --panel-2
  primaryColor: "#ffffff", // --panel
  primaryTextColor: "#1a1a1a", // --text
  primaryBorderColor: "#1a4332", // --accent
  secondaryColor: "#f3f1ec", // --panel-2
  tertiaryColor: "#fcfaf7", // --bg
  lineColor: "#1a4332", // --accent
  textColor: "#1a1a1a", // --text
  fontFamily: "-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif",
};

const DARK_THEME_VARS = {
  background: "#0b0d12",
  primaryColor: "#171a21",
  primaryTextColor: "#e6e8eb",
  primaryBorderColor: "#2a2e38",
  secondaryColor: "#1b2030",
  tertiaryColor: "#0f1115",
  lineColor: "#5b8cff",
  fontFamily: "-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif",
};

function currentMermaidTheme(): MermaidTheme {
  return document.documentElement.getAttribute("data-theme") === "dark" ? "dark" : "light";
}

// mermaid.initialize is global, mutable config read at render time, not a per-call argument --
// every diagram on the page shares it, so this has to be re-applied whenever the app's own theme
// toggle changes (see MermaidBlock's effect below), not just once at import time. "base" rather than
// mermaid's own "default" theme for light: "default" is tuned for mermaid's usual white-on-white
// defaults and ignores several of the variables below, where "base" actually applies them.
function applyMermaidTheme(theme: MermaidTheme): void {
  mermaid.initialize({
    startOnLoad: false,
    theme: theme === "dark" ? "dark" : "base",
    themeVariables: theme === "dark" ? DARK_THEME_VARS : LIGHT_THEME_VARS,
  });
}

applyMermaidTheme(currentMermaidTheme());

let mermaidSeq = 0;

/** One ```mermaid fenced block, rendered to real SVG -- mermaid.render needs a fresh id per call
 * (module-scope counter, so two diagrams on the same page never collide), and is async, so this
 * starts in a "rendering" state rather than blocking the rest of the page on it. Falls back to the
 * raw source as plain text on a parse failure (a model mistake, or syntax this mermaid version
 * doesn't support) -- a bad diagram must never crash the page around it. */
function MermaidBlock({ source }: { source: string }) {
  const [svg, setSvg] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const [theme, setTheme] = useState<MermaidTheme>(currentMermaidTheme);

  // App.tsx's theme toggle sets data-theme on <html>; this is the only way an already-rendered
  // diagram learns about it, since its colors are baked into the SVG rather than live CSS (see
  // applyMermaidTheme above).
  useEffect(() => {
    const observer = new MutationObserver(() => setTheme(currentMermaidTheme()));
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    let cancelled = false;
    setSvg(null);
    setFailed(false);
    applyMermaidTheme(theme);
    mermaidSeq += 1;
    mermaid.render(`mermaid-${mermaidSeq}`, source).then(
      (result) => {
        if (!cancelled) setSvg(result.svg);
      },
      () => {
        if (!cancelled) setFailed(true);
      },
    );
    return () => {
      cancelled = true;
    };
  }, [source, theme]);

  if (failed) {
    return (
      <pre>
        <code>{source}</code>
      </pre>
    );
  }
  if (!svg) {
    return <div className="mermaid-loading">Rendering diagram…</div>;
  }
  // eslint-disable-next-line react/no-danger -- mermaid's own SVG output, not user/model markup
  return <div className="mermaid-diagram" dangerouslySetInnerHTML={{ __html: svg }} />;
}

/** The source text of a ```mermaid fenced block, if `children` (pre's content, before it decides how
 * to render) is exactly one <code className="language-mermaid"> -- react-markdown's own shape for a
 * fenced block with that language tag. Anything else (plain prose code, a different language) returns
 * null, so the caller falls through to the normal copy-button code block. */
function mermaidSource(children: ReactNode): string | null {
  const only = Array.isArray(children) ? children[0] : children;
  if (!isValidElement<{ className?: string; children?: ReactNode }>(only)) return null;
  if (!only.props.className?.split(/\s+/).includes("language-mermaid")) return null;
  const raw = only.props.children;
  return Array.isArray(raw) ? raw.join("") : String(raw ?? "");
}

/** A fenced code block's own copy button, reading the rendered text at click time (not the raw
 * markdown source) so it copies exactly what's on screen, syntax highlighting included. A
 * ```mermaid block renders as a diagram instead -- it was never code to copy. */
function CodeBlock({ children, ...props }: ComponentPropsWithoutRef<"pre">) {
  const ref = useRef<HTMLPreElement>(null);
  const [copied, setCopied] = useState(false);

  const diagram = mermaidSource(children);
  if (diagram !== null) return <MermaidBlock source={diagram} />;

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
