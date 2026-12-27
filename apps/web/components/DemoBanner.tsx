export function DemoBanner() {
  return (
    <span
      role="status"
      className="inline-flex items-center gap-1.5 rounded-full border border-amber-300 bg-amber-50 px-3 py-1 text-xs font-semibold text-amber-900"
    >
      <span className="h-2 w-2 rounded-full bg-amber-500" aria-hidden="true" />
      Demo with synthetic data
    </span>
  );
}
