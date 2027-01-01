import { setRequestLocale } from 'next-intl/server';
import { GamePlay } from '@/components/play/GamePlay';

export default async function IceCreamStackPlayPage({ params, searchParams }: PageProps<'/[locale]/games/ice-cream-stack/play'>) {
  const { locale } = await params;
  setRequestLocale(locale);
  return <GamePlay game="ice-cream-stack" locale={locale} searchParams={searchParams} />;
}
