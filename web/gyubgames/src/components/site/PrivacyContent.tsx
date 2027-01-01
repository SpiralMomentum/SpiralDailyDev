import { useTranslations } from 'next-intl';
import { SITE_CONTACT_EMAIL } from '@/lib/site';

const SECTIONS = ['noAccount', 'onDevice', 'cookie', 'noAds', 'hosting', 'changes', 'contact'] as const;

export function PrivacyContent() {
  const t = useTranslations('Privacy');
  return (
    <main className="mx-auto w-full max-w-3xl p-6 [overflow-wrap:anywhere]">
      <h1 className="mb-4 text-3xl font-bold text-ink-soft">{t('title')}</h1>
      <p className="mb-6 text-xl">{t('intro')}</p>
      <div className="flex flex-col gap-4">
        {SECTIONS.map((key) => (
          <section key={key} className="card p-4">
            <h2 className="mb-2 text-2xl font-semibold text-ink-soft">{t(`${key}.title`)}</h2>
            <p className="text-xl">{t(`${key}.body`)}</p>
            {key === 'contact' && (
              <a
                href={`mailto:${SITE_CONTACT_EMAIL}`}
                className="mt-2 inline-flex min-h-12 items-center text-xl font-semibold text-ink-soft underline"
              >
                {SITE_CONTACT_EMAIL}
              </a>
            )}
          </section>
        ))}
      </div>
    </main>
  );
}
