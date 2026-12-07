import { cn } from '@/lib/utils';

// Latar halaman auth/onboarding. OPS-05 (21 Nov 2026): wash teal Operational
// menggantikan aurora hijau lama (#8ff0a8/#7fe3d3/#bef5cb). Warnanya diambil
// dari token scope .vn-onboard supaya admin/marketing tidak terpengaruh, dan
// opasitasnya rendah agar kartu putih tetap menjadi fokus.
export function AuthBackdrop({ className }: { className?: string }) {
  return (
    <div
      aria-hidden
      className={cn('pointer-events-none absolute inset-0 overflow-hidden', className)}
    >
      <div className="auth-aurora-grid absolute inset-0" />
      <div className="animate-aurora-1 absolute -left-[12%] -top-[18%] h-[60%] w-[55%] rounded-full bg-[hsl(var(--primary))] opacity-[0.12] blur-[90px]" />
      <div className="animate-aurora-2 absolute -right-[14%] top-[8%] h-[55%] w-[50%] rounded-full bg-[hsl(var(--primary))] opacity-[0.08] blur-[90px]" />
      <div className="animate-aurora-1 absolute -bottom-[22%] left-[10%] h-[45%] w-[60%] rounded-full bg-[hsl(var(--info))] opacity-[0.06] blur-[90px] [animation-direction:alternate-reverse] [animation-duration:24s]" />
    </div>
  );
}
