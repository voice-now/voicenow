import Link from 'next/link';
import { Button } from '@/components/ui/button';
import { MarketingNavbar } from '@/components/marketing/navbar';
import { MarketingFooter } from '@/components/marketing/footer';
import { DemoStartButton } from '@/components/marketing/demo-start-button';
import type { ComparisonContent } from '@/lib/marketing/editorial';
import type { IndexCopy } from '@/lib/marketing/editorial-index';

/**
 * Kerangka halaman perbandingan (server-rendered).
 *
 * Sengaja server component: isi perbandingan harus ada di HTML pertama yang
 * dibaca crawler dan AI, bukan setelah hidrasi. Gaya mengikuti /compare yang
 * sudah ada (tipografi font-display, border-border/60, tabel bisa di-scroll).
 */
export function ComparisonArticle({ content, related }: { content: ComparisonContent; related: IndexCopy }) {
  return (
    <div className="min-h-screen overflow-x-clip text-foreground">
      <MarketingNavbar />

      <header className="mx-auto max-w-4xl px-4 pb-10 pt-16 md:pt-20">
        <h1 className="max-w-[24ch] font-display text-[34px] font-semibold leading-[1.02] tracking-[-0.03em] md:text-[50px]">
          {content.title}
        </h1>
        <p className="mt-5 max-w-[62ch] text-base leading-relaxed text-muted-foreground">{content.subtitle}</p>
        <p className="mt-4 text-xs text-muted-foreground">{content.accessed}</p>
      </header>

      <section className="mx-auto max-w-4xl px-4 pb-4">
        <div className="space-y-4">
          {content.summary.map((paragraph) => (
            <p key={paragraph.slice(0, 40)} className="max-w-[68ch] text-[15px] leading-relaxed text-foreground/90">
              {paragraph}
            </p>
          ))}
        </div>
      </section>

      <section className="mx-auto max-w-6xl px-4 py-10 md:py-14">
        <h2 className="font-display text-2xl font-semibold tracking-[-0.02em] md:text-3xl">{content.fitTitle}</h2>
        <div className="mt-6 grid gap-4 md:grid-cols-2">
          {[content.fitThem, content.fitUs].map((box) => (
            <div key={box.title} className="rounded-2xl border border-border/60 bg-card/40 p-5">
              <h3 className="text-sm font-semibold">{box.title}</h3>
              <ul className="mt-3 space-y-2.5">
                {box.points.map((point) => (
                  <li key={point.slice(0, 40)} className="flex gap-2.5 text-sm leading-relaxed text-muted-foreground">
                    <span aria-hidden="true" className="mt-[7px] h-1.5 w-1.5 shrink-0 rounded-full bg-primary/70" />
                    <span>{point}</span>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      </section>

      <section className="mx-auto max-w-6xl px-4 py-8 md:py-12">
        <h2 className="font-display text-2xl font-semibold tracking-[-0.02em] md:text-3xl">{content.tableTitle}</h2>
        <p className="mt-2 max-w-[68ch] text-sm leading-relaxed text-muted-foreground">{content.tableNote}</p>
        <div className="mt-6 overflow-x-auto rounded-2xl border border-border/60">
          <table className="w-full min-w-[720px] border-collapse text-sm">
            <thead>
              <tr className="border-b border-border/60 bg-secondary/50 text-left">
                <th scope="col" className="px-4 py-3 font-semibold">
                  <span className="sr-only">{content.tableTitle}</span>
                </th>
                <th scope="col" className="px-4 py-3 font-semibold text-primary">{content.columnUs}</th>
                <th scope="col" className="px-4 py-3 font-semibold">{content.columnThem}</th>
              </tr>
            </thead>
            <tbody>
              {content.rows.map((row) => (
                <tr key={row.label} className="border-b border-border/40 last:border-0">
                  <th scope="row" className="w-[24%] px-4 py-3 text-left align-top font-normal text-muted-foreground">
                    {row.label}
                  </th>
                  <td className="bg-primary/5 px-4 py-3 align-top font-medium">{row.us}</td>
                  <td className="px-4 py-3 align-top">{row.them}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="border-y border-border/60 bg-card/20">
        <div className="mx-auto max-w-4xl px-4 py-12 md:py-16">
          <h2 className="font-display text-2xl font-semibold tracking-[-0.02em] md:text-3xl">{content.unknownTitle}</h2>
          <ul className="mt-5 space-y-3">
            {content.unknowns.map((item) => (
              <li key={item.slice(0, 40)} className="rounded-xl border border-amber-500/25 bg-amber-500/[0.06] px-4 py-3 text-sm leading-relaxed">
                {item}
              </li>
            ))}
          </ul>
        </div>
      </section>

      <section className="mx-auto max-w-4xl px-4 py-12 md:py-16">
        <h2 className="font-display text-2xl font-semibold tracking-[-0.02em] md:text-3xl">{content.verifyTitle}</h2>
        <ol className="mt-5 space-y-3">
          {content.verify.map((item, index) => (
            <li key={item.slice(0, 40)} className="flex gap-3 text-sm leading-relaxed">
              <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-primary/10 text-xs font-semibold text-primary">
                {index + 1}
              </span>
              <span className="pt-0.5">{item}</span>
            </li>
          ))}
        </ol>
      </section>

      <section id="cta" className="mx-auto max-w-4xl px-4 pb-14">
        <div className="rounded-2xl border border-primary/20 bg-primary/5 p-6 md:p-8">
          <h2 className="font-display text-xl font-semibold md:text-2xl">{content.ctaTitle}</h2>
          <p className="mt-2 max-w-[60ch] text-sm leading-relaxed text-muted-foreground">{content.ctaDesc}</p>
          <div className="mt-5 flex flex-wrap gap-3">
            <DemoStartButton />
            <Button asChild variant="outline" className="min-h-11 rounded-lg px-6">
              <Link href="/pricing">{content.ctaSecondary}</Link>
            </Button>
          </div>
        </div>
      </section>

      <section className="mx-auto max-w-4xl px-4 pb-10">
        <h2 className="text-sm font-semibold">{related.relatedHeading}</h2>
        <ul className="mt-3 flex flex-col gap-2 text-sm sm:flex-row sm:flex-wrap sm:gap-x-6">
          {[
            { href: '/use-case/restoran', label: related.relatedRestoran },
            { href: '/guide/evaluasi-agen-suara-whatsapp', label: related.relatedGuide },
            { href: '/pricing', label: related.relatedPricing },
          ].map((item) => (
            <li key={item.href}>
              <Link href={item.href} className="text-primary underline underline-offset-4 hover:no-underline">
                {item.label}
              </Link>
            </li>
          ))}
        </ul>
      </section>

      <section className="mx-auto max-w-4xl px-4 pb-16">
        <h2 className="text-sm font-semibold">{content.sourcesTitle}</h2>
        <ul className="mt-3 space-y-2">
          {content.sources.map((source) => (
            <li key={source.url} className="text-sm text-muted-foreground">
              <a
                href={source.url}
                rel="noopener noreferrer nofollow"
                className="underline underline-offset-4 hover:text-foreground"
              >
                {source.label}
              </a>
              <span className="ml-2 text-xs">{content.accessed}</span>
            </li>
          ))}
        </ul>
      </section>

      <MarketingFooter />
    </div>
  );
}
