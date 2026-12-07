import { AuthGate } from '@/components/auth/auth-gate';
import { AdminGate } from '@/components/auth/admin-gate';
import { AccountQueryScope } from '@/components/providers';
import { AntdRegistry } from '@ant-design/nextjs-registry';
import { ConsoleTheme } from '@/components/antd/console-theme';
import { ConsoleShell } from '@/components/app-shell/console-shell';

export default function AppLayout({ children }: { children: React.ReactNode }) {
  return (
    <AntdRegistry>
      <ConsoleTheme>
        <AccountQueryScope><AuthGate>
          <AdminGate>
            {/* F2/K2: gerbang onboarding dihapus. Draft boleh memakai console; yang
                belum lengkap ditandai checklist di dashboard, bukan dikunci di wizard. */}
            {/* Shell antd: rail + drawer + topbar. Cetak: rail disembunyikan, kanvas putih. */}
              <ConsoleShell>
                {process.env.NODE_ENV !== 'production' && process.env.NEXT_PUBLIC_SYNTHETIC_AUTH === '1' && (
                  <div role="status" className="mb-3 rounded-lg border border-[hsl(var(--warning))] bg-[hsl(var(--warning-soft))] px-4 py-2 text-sm">
                    Mode uji lokal · Data contoh. Pesan tidak dikirim ke WhatsApp.
                  </div>
                )}
                {children}
              </ConsoleShell>

          </AdminGate>
        </AuthGate></AccountQueryScope>
      </ConsoleTheme>
    </AntdRegistry>
  );
}
