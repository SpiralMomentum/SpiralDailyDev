import { isDifficultyLevel, type DifficultyLevel } from '@/game/difficulty';
import { GAME_IDS, type GameId } from '@/game/games';

export const STORE_KEY = 'mgp.v2';

export interface GameScores {
  bestByLevel: Partial<Record<DifficultyLevel, number>>;
  lastByLevel: Partial<Record<DifficultyLevel, number>>;
}

const FIRST_GAME = 'brain-puzzle';
type OtherGameId = Exclude<GameId, typeof FIRST_GAME>;

/** 맨 위의 bestByLevel/lastByLevel은 첫 게임(두뇌 퍼즐) 기록이다. 기존 기록을 지키려고 그대로 둔다. */
export interface LocalData extends GameScores {
  version: 2;
  anonId: string;
  otherGames: Partial<Record<OtherGameId, GameScores>>;
  nickname: string | null;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function hexToUuidV4(bytes: ArrayLike<number>): string {
  const b = Array.from(bytes, (n) => n & 0xff);
  b[6] = (b[6] & 0x0f) | 0x40;
  b[8] = (b[8] & 0x3f) | 0x80;
  const hex = b.map((n) => n.toString(16).padStart(2, '0')).join('');
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

// 비보안 컨텍스트(http LAN)에서는 crypto.randomUUID가 없으므로 단계적으로 대체한다.
function generateId(): string {
  try {
    if (typeof crypto.randomUUID === 'function') return crypto.randomUUID();
  } catch {
    // 다음 방법으로 넘어간다.
  }
  try {
    return hexToUuidV4(crypto.getRandomValues(new Uint8Array(16)));
  } catch {
    // 다음 방법으로 넘어간다.
  }
  return hexToUuidV4(Array.from({ length: 16 }, () => Math.floor(Math.random() * 256)));
}

function createDefault(anonId?: string): LocalData {
  return {
    version: 2,
    anonId: anonId ?? generateId(),
    bestByLevel: {},
    lastByLevel: {},
    otherGames: {},
    nickname: null,
  };
}

function copyScores(source: unknown, target: Partial<Record<DifficultyLevel, number>>): void {
  if (!isRecord(source)) return;
  for (const [key, score] of Object.entries(source)) {
    const level = Number(key);
    if (String(level) === key && isDifficultyLevel(level) && typeof score === 'number' && Number.isFinite(score) && score >= 0) {
      target[level] = score;
    }
  }
}

function parseLocal(raw: unknown): LocalData {
  if (!isRecord(raw) || raw.version !== 2) return createDefault();
  const anonId = typeof raw.anonId === 'string' && raw.anonId !== '' ? raw.anonId : undefined;
  const data = createDefault(anonId);
  copyScores(raw.bestByLevel, data.bestByLevel);
  copyScores(raw.lastByLevel, data.lastByLevel);
  if (isRecord(raw.otherGames)) {
    for (const id of GAME_IDS) {
      const source = id === FIRST_GAME ? undefined : raw.otherGames[id];
      if (id === FIRST_GAME || !isRecord(source)) continue;
      const scores: GameScores = { bestByLevel: {}, lastByLevel: {} };
      copyScores(source.bestByLevel, scores.bestByLevel);
      copyScores(source.lastByLevel, scores.lastByLevel);
      data.otherGames[id] = scores;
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

export function scoresOf(data: LocalData, game: GameId = FIRST_GAME): GameScores {
  return game === FIRST_GAME ? data : (data.otherGames[game] ?? { bestByLevel: {}, lastByLevel: {} });
}

function withScores(data: LocalData, game: GameId, patch: Partial<GameScores>): LocalData {
  if (game === FIRST_GAME) return { ...data, ...patch };
  return { ...data, otherGames: { ...data.otherGames, [game]: { ...scoresOf(data, game), ...patch } } };
}

export function recordBest(data: LocalData, level: DifficultyLevel, score: number, game: GameId = FIRST_GAME): LocalData {
  const { bestByLevel } = scoresOf(data, game);
  const current = bestByLevel[level];
  if (current !== undefined && current >= score) return data;
  return withScores(data, game, { bestByLevel: { ...bestByLevel, [level]: score } });
}

export function recordLast(data: LocalData, level: DifficultyLevel, score: number, game: GameId = FIRST_GAME): LocalData {
  return withScores(data, game, { lastByLevel: { ...scoresOf(data, game).lastByLevel, [level]: score } });
}

export function getBrowserStorage(): Storage | null {
  try {
    return typeof window === 'undefined' ? null : window.localStorage;
  } catch {
    return null;
  }
}
