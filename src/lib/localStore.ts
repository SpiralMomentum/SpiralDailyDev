import { isDifficultyLevel, type DifficultyLevel } from '@/game/difficulty';

export const STORE_KEY = 'mgp.v1';

export interface LocalData {
  version: 1;
  anonId: string;
  bestByLevel: Partial<Record<DifficultyLevel, number>>;
  nickname: string | null;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function createDefault(anonId?: string): LocalData {
  return {
    version: 1,
    anonId: anonId ?? crypto.randomUUID(),
    bestByLevel: {},
    nickname: null,
  };
}

function parseLocal(raw: unknown): LocalData {
  if (!isRecord(raw) || raw.version !== 1) return createDefault();
  const anonId = typeof raw.anonId === 'string' && raw.anonId !== '' ? raw.anonId : undefined;
  const data = createDefault(anonId);
  if (isRecord(raw.bestByLevel)) {
    for (const [key, score] of Object.entries(raw.bestByLevel)) {
      const level = Number(key);
      if (isDifficultyLevel(level) && typeof score === 'number' && Number.isFinite(score) && score >= 0) {
        data.bestByLevel[level] = score;
      }
    }
  }
  if (typeof raw.nickname === 'string') data.nickname = raw.nickname;
  return data;
}

export function loadLocal(storage: Storage | null): LocalData {
  if (!storage) return createDefault();
  try {
    const text = storage.getItem(STORE_KEY);
    if (text === null) return createDefault();
    return parseLocal(JSON.parse(text));
  } catch {
    return createDefault();
  }
}

export function saveLocal(storage: Storage | null, data: LocalData): void {
  if (!storage) return;
  try {
    storage.setItem(STORE_KEY, JSON.stringify(data));
  } catch {
    // 저장 공간 부족이나 접근 거부는 무시한다.
  }
}

export function recordBest(data: LocalData, level: DifficultyLevel, score: number): LocalData {
  const current = data.bestByLevel[level];
  if (current !== undefined && current >= score) return data;
  return { ...data, bestByLevel: { ...data.bestByLevel, [level]: score } };
}

export function getBrowserStorage(): Storage | null {
  try {
    return typeof window === 'undefined' ? null : window.localStorage;
  } catch {
    return null;
  }
}
