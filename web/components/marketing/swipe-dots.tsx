export function SwipeDots({ labels, active, onPick, dark = false, controls }: {
  labels: string[];
  active: number;
  onPick: (index: number) => void;
  dark?: boolean;
  controls?: string;
}) {
  return (
    <div className="mt-4 flex justify-center md:hidden">
      {labels.map((label, index) => (
        <button key={label} type="button" aria-label={label} aria-current={index === active} aria-controls={controls}
          onClick={() => onPick(index)} className="grid size-8 place-items-center rounded-full focus-visible:outline-2 focus-visible:outline-ring">
          <span aria-hidden="true" className={`h-2 rounded-full transition-opacity motion-reduce:transition-none ${index === active
            ? `w-6 ${dark ? 'bg-accent' : 'bg-primary'}`
            : `w-2 ${dark ? 'bg-white/30' : 'bg-foreground/20'}`}`} />
        </button>
      ))}
    </div>
  );
}
