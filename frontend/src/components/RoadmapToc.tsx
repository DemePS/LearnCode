import type { ExerciseIndex } from "./actionLabel";

/** A sticky quick-jump list of every stage in this project, shown beside an exercise (never beside
 * the roadmap itself, which already lists them as its own main content -- see App.tsx). Built from
 * the same ExerciseIndex the "Exercise 6: ..." button labels already use, so it costs nothing extra
 * to fetch: it is exactly the roadmap's own items, remembered since the roadmap was last on screen.
 *
 * There is no "done" or "locked" state here on purpose: the data model has no record of which
 * exercises a learner has actually opened (see components.md in .superdesign/init -- the roadmap's
 * own `Roadmap` block renders every item identically for the same reason), so this only highlights
 * the one page currently open, not a progress trail it cannot actually back up. */
export function RoadmapToc({
  index,
  currentAction,
  onAction,
}: {
  index: ExerciseIndex;
  currentAction?: string | null;
  onAction: (action: string) => void;
}) {
  const items = Object.entries(index.byAction).sort(([, a], [, b]) => a.number - b.number);
  if (items.length === 0) return null;
  return (
    <nav className="roadmap-toc" aria-label="Project roadmap">
      <div className="roadmap-toc-label">Project roadmap</div>
      <ol>
        {items.map(([action, exercise]) => (
          <li key={action}>
            <button
              type="button"
              className={`roadmap-toc-item${action === currentAction ? " current" : ""}`}
              onClick={() => onAction(action)}
            >
              <span className="roadmap-toc-num">{String(exercise.number).padStart(2, "0")}</span>
              <span className="roadmap-toc-title">{exercise.title}</span>
            </button>
          </li>
        ))}
      </ol>
    </nav>
  );
}
