import { idbClearStore, idbGet, idbSet } from '#lib/stores/idb.js';
import { CACHE_TTL } from './ttl';
import type { GetBatchPriceHistoryResponse } from '#lib/api/types/index.js';

export async function getCachedBatchPriceHistory(
  key: string,
): Promise<GetBatchPriceHistoryResponse | null> {
  return idbGet<GetBatchPriceHistoryResponse>('price_history', key);
}

export async function setCachedBatchPriceHistory(
  key: string,
  data: GetBatchPriceHistoryResponse,
): Promise<void> {
  return idbSet('price_history', key, data, CACHE_TTL.PRICE_HISTORY);
}

export async function invalidateBatchPriceHistory(): Promise<void> {
  return idbClearStore('price_history');
}

export function buildBatchPriceHistoryKey(
  tickers: string[],
  startDate: string,
  endDate: string,
): string {
  return `batch_v2_${[...tickers].sort().join(',')}_${startDate}_${endDate}`;
}
