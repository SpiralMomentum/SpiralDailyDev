import type { Metadata } from 'next';
import { getTranslations, setRequestLocale } from 'next-intl/server';
import { use } from 'react';
import { PrivacyContent } from '@/components/site/PrivacyContent';
import { localeAlternates } from '@/lib/site';

export async function generateMetadata({ params }: PageProps<'/[locale]/privacy'>): Promise<Metadata> {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: 'Privacy' });
  return { title: t('metaTitle'), alternates: localeAlternates(locale, '/privacy') };
}

export default function PrivacyPage({ params }: PageProps<'/[locale]/privacy'>) {
  const { locale } = use(params);
  setRequestLocale(locale);
  return <PrivacyContent />;
}
