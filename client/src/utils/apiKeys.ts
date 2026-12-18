import axios from 'axios';
import { getApiUrl } from './apiUrl';

export interface UserApiKeys {
  groqApiKey: string;
  geminiApiKey: string;
  openaiApiKey: string;
  anthropicApiKey: string;
  qwenApiKey: string;
}

export type ApiProviderKey = 'groq' | 'gemini' | 'openai' | 'anthropic' | 'qwen';

export interface ProviderTokenStats {
  provider: ApiProviderKey;
  label: string;
  defaultModel: string;
  configured: boolean;
  initialTokens: number;
  usedTokens: number;
  promptTokens: number;
  completionTokens: number;
  remainingTokens: number;
  percentUsed: number;
  remainingPercent: number;
  quotaSource?: string;
  quotaWindow?: 'daily' | 'minute' | 'account_grant' | 'prepaid';
  liveLimitTokens?: number | null;
  liveRemainingTokens?: number | null;
  lastSyncedAt?: string | null;
  healthStatus: 'ready' | 'low' | 'exhausted' | 'unconfigured';
  lastOperation: string;
  lastModel: string;
  lastStatus: string;
  updatedAt: string;
}

export interface TokenOperationLog {
  operation: string;
  provider: ApiProviderKey;
  model: string;
  promptTokens: number;
  completionTokens: number;
  totalTokens: number;
  status: 'completed' | 'exhausted' | 'error';
  projectId?: string;
  timestamp: string;
}

export interface TokenUsageResponse {
  success: boolean;
  providers: ProviderTokenStats[];
  history: TokenOperationLog[];
  summary: {
    totalInitial: number;
    totalUsed: number;
    totalRemaining: number;
    overallStatus: 'ready' | 'warning' | 'blocked';
    canProceed: boolean;
    recommendation: string;
  };
}

export const hasRequiredApiKeys = (keys?: UserApiKeys | null): boolean => {
  if (!keys) return false;
  return Boolean(
    keys.groqApiKey && keys.groqApiKey.trim().length > 5 &&
    keys.geminiApiKey && keys.geminiApiKey.trim().length > 5 &&
    keys.openaiApiKey && keys.openaiApiKey.trim().length > 5 &&
    keys.anthropicApiKey && keys.anthropicApiKey.trim().length > 5 &&
    keys.qwenApiKey && keys.qwenApiKey.trim().length > 5
  );
};

const STORAGE_KEY = 'researchergpt_user_api_keys';

export const getLocalApiKeys = (): UserApiKeys => {
  const empty: UserApiKeys = {
    groqApiKey: '',
    geminiApiKey: '',
    openaiApiKey: '',
    anthropicApiKey: '',
    qwenApiKey: '',
  };
  if (typeof window === 'undefined') {
    return empty;
  }
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (raw) {
      return { ...empty, ...JSON.parse(raw) };
    }
  } catch (err) {
    console.warn('[getLocalApiKeys] Error reading localStorage:', err);
  }
  return empty;
};

export const setLocalApiKeys = (keys: UserApiKeys): void => {
  if (typeof window === 'undefined') return;
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(keys));
  } catch (err) {
    console.warn('[setLocalApiKeys] Error saving to localStorage:', err);
  }
};

export const fetchRemoteApiKeys = async (): Promise<{
  hasConfiguredKeys: boolean;
  isOwner: boolean;
  keys: { groq: string; gemini: string; openai: string; anthropic: string; qwen: string };
  masked: { groq: string; gemini: string; openai: string; anthropic: string; qwen: string };
}> => {
  const apiBase = getApiUrl();
  const res = await axios.get(`${apiBase}/api/user/api-keys`, {
    params: { _t: Date.now() },
  });
  const data = res.data;
  if (data?.keys) {
    // Sync to local storage
    setLocalApiKeys({
      groqApiKey: data.keys.groq || '',
      geminiApiKey: data.keys.gemini || '',
      openaiApiKey: data.keys.openai || '',
      anthropicApiKey: data.keys.anthropic || '',
      qwenApiKey: data.keys.qwen || '',
    });
  }
  return data;
};

export const saveRemoteApiKeys = async (keys: UserApiKeys): Promise<boolean> => {
  const apiBase = getApiUrl();
  setLocalApiKeys(keys);
  const res = await axios.post(`${apiBase}/api/user/api-keys`, {
    groqApiKey: keys.groqApiKey,
    geminiApiKey: keys.geminiApiKey,
    openaiApiKey: keys.openaiApiKey || '',
    anthropicApiKey: keys.anthropicApiKey || '',
    qwenApiKey: keys.qwenApiKey || '',
  });
  triggerTokenUsageRefresh();
  return res.data?.success || false;
};

export const fetchTokenUsage = async (): Promise<TokenUsageResponse> => {
  const apiBase = getApiUrl();
  const res = await axios.get(`${apiBase}/api/user/token-usage`, {
    params: { _t: Date.now() },
  });
  return res.data;
};

export const updateInitialTokens = async (
  provider: ApiProviderKey,
  initialTokens: number,
  resetUsed = false
): Promise<TokenUsageResponse> => {
  const apiBase = getApiUrl();
  const res = await axios.put(`${apiBase}/api/user/token-usage/initial`, {
    provider,
    initialTokens,
    resetUsed,
  });
  triggerTokenUsageRefresh();
  return res.data;
};

export const resetTokenUsage = async (provider?: ApiProviderKey): Promise<TokenUsageResponse> => {
  const apiBase = getApiUrl();
  const res = await axios.post(`${apiBase}/api/user/token-usage/reset`, { provider });
  triggerTokenUsageRefresh();
  return res.data;
};

export const syncLiveQuotas = async (): Promise<TokenUsageResponse> => {
  const apiBase = getApiUrl();
  const res = await axios.post(`${apiBase}/api/user/token-usage/sync`, {});
  triggerTokenUsageRefresh();
  return res.data;
};

export const triggerTokenUsageRefresh = () => {
  if (typeof window !== 'undefined') {
    window.dispatchEvent(new CustomEvent('token-usage-updated'));
  }
};

export const triggerTokenExhaustedModal = (provider: string, message?: string) => {
  if (typeof window !== 'undefined') {
    window.dispatchEvent(
      new CustomEvent('token-limit-exceeded', {
        detail: {
          provider: provider || 'LLM Provider',
          message: message || 'Your API token limit was exceeded.',
        },
      })
    );
  }
};
