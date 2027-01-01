import { setRequestLocale } from 'next-intl/server';
import { GamePlay } from '@/components/play/GamePlay';

export default async function OneStrokePlayPage({ params, searchParams }: PageProps<'/[locale]/games/one-stroke/play'>) {
  const { locale } = await params;
  setRequestLocale(locale);
  return <GamePlay game="one-stroke" locale={locale} searchParams={searchParams} />;
}
