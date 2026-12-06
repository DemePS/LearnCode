/** A short plain-text taste of markdown, for a roadmap list's hover preview -- stripped of markdown
 * syntax (code fences dropped entirely, not just unfenced) rather than shown raw, since a hover
 * preview is meant to be read at a glance, not rendered. */
export function previewText(body: string | undefined, max = 140): string {
  if (!body) return "";
  const plain = body
    .replace(/```[\s\S]*?```/g, "")
    .replace(/[#*_`>]/g, "")
    .replace(/\s+/g, " ")
    .trim();
  return plain.length > max ? `${plain.slice(0, max).trim()}…` : plain;
}
