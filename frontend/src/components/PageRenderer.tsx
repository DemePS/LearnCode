import type { ActionsBlock, Block, MarkdownBlock, Page, RoadmapBlock, StatRowBlock } from "../types";
import { Actions } from "./blocks/Actions";
import { Markdown } from "./blocks/Markdown";
import { Roadmap } from "./blocks/Roadmap";
import { StatRow } from "./blocks/StatRow";
import { EMPTY_INDEX, type ExerciseIndex } from "./actionLabel";

type OnAction = (action: string, payload?: Record<string, unknown>) => void;

/** The entire UI, past the objective form, is this one switch: whatever block types the agent's
 * page JSON contains get rendered, in order. There is no per-screen React component -- a "roadmap
 * page" and an "exercise page" are the same component rendering different blocks. An unrecognized
 * block type (a future addition the agent starts using before this file knows about it) is skipped
 * rather than crashing the page. The casts below are the loose/strict boundary: `block.type`
 * decided the shape at runtime (this is JSON from the model, not a statically-checked value), so
 * each case trusts it rather than re-deriving a narrowing TypeScript can't express for a mixed
 * literal/non-literal discriminated union. */
function renderBlock(block: Block, key: number, onAction: OnAction, submitting: boolean, index: ExerciseIndex) {
  switch (block.type) {
    case "markdown":
      return <Markdown key={key} block={block as MarkdownBlock} />;
    case "stat_row":
      return <StatRow key={key} block={block as StatRowBlock} />;
    case "roadmap":
      return <Roadmap key={key} block={block as RoadmapBlock} onAction={onAction} />;
    case "actions":
      return <Actions key={key} block={block as ActionsBlock} index={index} onAction={onAction}
                      submitting={submitting} />;
    default:
      return null;
  }
}

export function PageRenderer({
  page,
  onAction,
  submitting,
  index = EMPTY_INDEX,
}: {
  page: Page;
  onAction: OnAction;
  submitting: boolean;
  /** The roadmap's exercises, so a button can be labelled "Retry exercise 6" when the current page
   * carries no roadmap of its own. Defaults to empty, which falls back to wording derived from the
   * action id alone. */
  index?: ExerciseIndex;
}) {
  return (
    <div className="page">
      <h1>{page.title}</h1>
      {page.subtitle && <p className="page-subtitle">{page.subtitle}</p>}
      {page.blocks.map((block, i) => renderBlock(block, i, onAction, submitting, index))}
    </div>
  );
}
