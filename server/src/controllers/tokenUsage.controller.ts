import { Request, Response } from 'express';
import axios from 'axios';
import UserApiKey from '../models/UserApiKey.js';
import UserTokenQuota, {
  ApiProviderKey,
  DEFAULT_PROVIDER_QUOTAS,
  IProviderQuota,
  IUserTokenQuota,
} from '../models/UserTokenQuota.js';
import { getUserApiKeys } from '../utils/userKeys.js';

const AI_SERVICE_URL = process.env.AI_SERVICE_URL || 'http://localhost:8000';
const ALL_PROVIDERS: ApiProviderKey[] = ['groq', 'gemini', 'openai', 'anthropic', 'qwen'];
const LEGACY_PLACEHOLDER_INITIALS: Partial<Record<ApiProviderKey, number>> = {
  groq: 500000,
  gemini: 1000000,
  openai: 250000,
  anthropic: 250000,
};

const normalizeProviderName = (raw?: string): ApiProviderKey => {
  const lower = (raw || 'groq').toLowerCase();
  if (lower.includes('gemini')) return 'gemini';
  if (lower.includes('openai') || lower.includes('gpt')) return 'openai';
  if (lower.includes('anthropic') || lower.includes('claude')) return 'anthropic';
  if (lower.includes('qwen') || lower.includes('dashscope')) return 'qwen';
  return 'groq';
};

/**
 * Ensures the UserTokenQuota document exists and has entries for all 5 compulsory providers.
 */
export const ensureUserTokenQuotaDoc = async (userId: string): Promise<IUserTokenQuota> => {
  let doc = await UserTokenQuota.findOne({ userId });
  if (!doc) {
    doc = new UserTokenQuota({
      userId,
      providers: ALL_PROVIDERS.map((p) => ({
        provider: p,
        initialTokens: DEFAULT_PROVIDER_QUOTAS[p].initialTokens,
        usedTokens: 0,
        promptTokens: 0,
        completionTokens: 0,
        isCustomInitial: false,
        quotaSource: DEFAULT_PROVIDER_QUOTAS[p].quotaSource,
        quotaWindow: DEFAULT_PROVIDER_QUOTAS[p].quotaWindow,
        lastOperation: '',
        lastModel: DEFAULT_PROVIDER_QUOTAS[p].model,
        lastStatus: 'completed',
        updatedAt: new Date(),
      })),
      operationHistory: [],
    });
    await doc.save();
    return doc;
  }

  let dirty = false;
  for (const p of ALL_PROVIDERS) {
    const existing = doc.providers.find((entry) => entry.provider === p);
    if (!existing) {
      doc.providers.push({
        provider: p,
        initialTokens: DEFAULT_PROVIDER_QUOTAS[p].initialTokens,
        usedTokens: 0,
        promptTokens: 0,
        completionTokens: 0,
        isCustomInitial: false,
        quotaSource: DEFAULT_PROVIDER_QUOTAS[p].quotaSource,
        quotaWindow: DEFAULT_PROVIDER_QUOTAS[p].quotaWindow,
        lastOperation: '',
        lastModel: DEFAULT_PROVIDER_QUOTAS[p].model,
        lastStatus: 'completed',
        updatedAt: new Date(),
      });
      dirty = true;
    } else if (!existing.isCustomInitial) {
      const legacyVal = LEGACY_PLACEHOLDER_INITIALS[p];
      if ((legacyVal !== undefined && existing.initialTokens === legacyVal) || !existing.quotaSource) {
        existing.initialTokens = DEFAULT_PROVIDER_QUOTAS[p].initialTokens;
        existing.quotaSource = DEFAULT_PROVIDER_QUOTAS[p].quotaSource;
        existing.quotaWindow = DEFAULT_PROVIDER_QUOTAS[p].quotaWindow;
        dirty = true;
      }
    }
  }
  if (dirty) {
    await doc.save();
  }
  return doc;
};

/**
 * Atomically records token consumption for a completed/exhausted operation.
 */
export const recordTokenUsageAtomic = async (params: {
  userId: string;
  provider: string;
  model?: string;
  operation: string;
  promptTokens?: number;
  completionTokens?: number;
  totalTokens?: number;
  quotaLimit?: number;
  quotaRemaining?: number;
  status?: 'completed' | 'exhausted' | 'error';
  projectId?: string;
}) => {
  const effectiveUserId = params.userId?.trim() || 'mock_user_id';
  const providerKey = normalizeProviderName(params.provider);
  const promptTok = Math.max(0, Math.round(Number(params.promptTokens) || 0));
  const compTok = Math.max(0, Math.round(Number(params.completionTokens) || 0));
  const totalTok = Math.max(promptTok + compTok, Math.round(Number(params.totalTokens) || 0));
  const status = params.status || 'completed';
  const model = params.model || DEFAULT_PROVIDER_QUOTAS[providerKey].model;

  const doc = await ensureUserTokenQuotaDoc(effectiveUserId);
  const existingEntry = doc.providers.find((e) => e.provider === providerKey);

  const now = new Date();
  const setFields: Record<string, any> = {
    'providers.$.lastOperation': params.operation || 'AI Operation',
    'providers.$.lastModel': model,
    'providers.$.lastStatus': status,
    'providers.$.updatedAt': now,
  };

  const liveLimit = Number(params.quotaLimit);
  const liveRemaining = Number(params.quotaRemaining);
  if (Number.isFinite(liveLimit) && liveLimit > 0) {
    setFields['providers.$.liveLimitTokens'] = Math.round(liveLimit);
    setFields['providers.$.lastSyncedAt'] = now;
    if (!existingEntry?.isCustomInitial) {
      setFields['providers.$.initialTokens'] = Math.round(liveLimit);
      setFields['providers.$.quotaSource'] = 'Live API Response Header';
    }
  }
  if (Number.isFinite(liveRemaining) && liveRemaining >= 0) {
    setFields['providers.$.liveRemainingTokens'] = Math.round(liveRemaining);
    setFields['providers.$.lastSyncedAt'] = now;
  }

  await UserTokenQuota.updateOne(
    { userId: effectiveUserId, 'providers.provider': providerKey },
    {
      $inc: {
        'providers.$.usedTokens': totalTok,
        'providers.$.promptTokens': promptTok,
        'providers.$.completionTokens': compTok,
      },
      $set: setFields,
      $push: {
        operationHistory: {
          $each: [
            {
              operation: params.operation || 'AI Operation',
              provider: providerKey,
              model,
              promptTokens: promptTok,
              completionTokens: compTok,
              totalTokens: totalTok,
              status,
              projectId: params.projectId || '',
              timestamp: now,
            },
          ],
          $position: 0,
          $slice: 60,
        },
      },
    }
  );
};

/**
 * GET /api/user/token-usage
 * Returns per-API initial, used, and remaining tokens plus executed operation history.
 */
export const getTokenUsageHandler = async (req: Request, res: Response) => {
  try {
    const userId = (req as any).user?.id || (req.query.userId as string) || 'mock_user_id';
    const [doc, userKeys, keyRecord] = await Promise.all([
      ensureUserTokenQuotaDoc(userId),
      getUserApiKeys(userId, req),
      UserApiKey.findOne({ userId }),
    ]);

    const keyConfiguredMap: Record<ApiProviderKey, boolean> = {
      groq: Boolean((userKeys.groq || keyRecord?.groqApiKey || '').trim().length > 5),
      gemini: Boolean((userKeys.gemini || keyRecord?.geminiApiKey || '').trim().length > 5),
      openai: Boolean((userKeys.openai || keyRecord?.openaiApiKey || '').trim().length > 5),
      anthropic: Boolean((userKeys.anthropic || keyRecord?.anthropicApiKey || '').trim().length > 5),
      qwen: Boolean((userKeys.qwen || keyRecord?.qwenApiKey || '').trim().length > 5),
    };

    const providers = ALL_PROVIDERS.map((p) => {
      const entry = doc.providers.find((item) => item.provider === p) as IProviderQuota;
      const meta = DEFAULT_PROVIDER_QUOTAS[p];
      const initialTokens = entry?.initialTokens ?? meta.initialTokens;
      const usedTokens = entry?.usedTokens ?? 0;
      const hasLiveRem = typeof entry?.liveRemainingTokens === 'number' && Number.isFinite(entry.liveRemainingTokens);
      const remainingTokens = initialTokens > 0
        ? Math.max(0, initialTokens - usedTokens)
        : (hasLiveRem ? Math.max(0, entry.liveRemainingTokens!) : 0);
      const percentUsed = initialTokens > 0 ? Math.min(100, Number(((usedTokens / initialTokens) * 100).toFixed(1))) : 0;
      const remainingPercent = initialTokens > 0 ? Math.max(0, Number((100 - percentUsed).toFixed(1))) : 100;

      let healthStatus: 'ready' | 'low' | 'exhausted' | 'unconfigured' = 'ready';
      if (!keyConfiguredMap[p]) {
        healthStatus = 'unconfigured';
      } else if (entry?.lastStatus === 'exhausted' || (initialTokens > 0 && remainingTokens <= 0)) {
        healthStatus = 'exhausted';
      } else if (initialTokens > 0 && remainingPercent <= 20) {
        healthStatus = 'low';
      }

      return {
        provider: p,
        label: meta.label,
        defaultModel: meta.model,
        configured: keyConfiguredMap[p],
        initialTokens,
        usedTokens,
        promptTokens: entry?.promptTokens ?? 0,
        completionTokens: entry?.completionTokens ?? 0,
        remainingTokens,
        percentUsed,
        remainingPercent,
        quotaSource: entry?.quotaSource || meta.quotaSource,
        quotaWindow: entry?.quotaWindow || meta.quotaWindow,
        liveLimitTokens: entry?.liveLimitTokens ?? null,
        liveRemainingTokens: entry?.liveRemainingTokens ?? null,
        lastSyncedAt: entry?.lastSyncedAt || null,
        healthStatus,
        lastOperation: entry?.lastOperation || 'No operations executed yet',
        lastModel: entry?.lastModel || meta.model,
        lastStatus: entry?.lastStatus || 'completed',
        updatedAt: entry?.updatedAt || doc.updatedAt,
      };
    });

    const totalInitial = providers.reduce((sum, p) => sum + p.initialTokens, 0);
    const totalUsed = providers.reduce((sum, p) => sum + p.usedTokens, 0);
    const totalRemaining = providers.reduce((sum, p) => sum + p.remainingTokens, 0);

    const anyExhausted = providers.some((p) => p.configured && p.healthStatus === 'exhausted');
    const anyMissing = providers.some((p) => !p.configured);
    const anyLow = providers.some((p) => p.healthStatus === 'low');

    let recommendation = 'All 5 compulsory APIs have healthy token balances. Safe to proceed with operations.';
    let canProceed = true;
    let overallStatus: 'ready' | 'warning' | 'blocked' = 'ready';

    if (anyMissing) {
      overallStatus = 'blocked';
      canProceed = false;
      recommendation = 'One or more compulsory API keys (including Qwen) are missing. Configure all 5 keys before running operations.';
    } else if (anyExhausted) {
      overallStatus = 'warning';
      canProceed = true;
      recommendation = 'At least one API reached 0 remaining tokens or quota exhaustion. Rotate its API key or reset/update its budget before heavy runs.';
    } else if (anyLow) {
      overallStatus = 'warning';
      canProceed = true;
      recommendation = 'At least one API is below 20% remaining tokens. Consider monitoring usage or replenishing keys before full manuscript generation.';
    }

    return res.status(200).json({
      success: true,
      providers,
      history: doc.operationHistory || [],
      summary: {
        totalInitial,
        totalUsed,
        totalRemaining,
        overallStatus,
        canProceed,
        recommendation,
      },
    });
  } catch (error: any) {
    return res.status(500).json({ success: false, error: error.message });
  }
};

/**
 * PUT /api/user/token-usage/initial
 * Sets initial tokens for a provider and optionally resets used counters when keys are refreshed.
 */
export const updateInitialTokensHandler = async (req: Request, res: Response) => {
  try {
    const userId = (req as any).user?.id || req.body?.userId || 'mock_user_id';
    const { provider, initialTokens, resetUsed } = req.body;

    if (!provider || !ALL_PROVIDERS.includes(provider)) {
      return res.status(400).json({ error: 'Valid provider (groq, gemini, openai, anthropic, qwen) is required.' });
    }

    await ensureUserTokenQuotaDoc(userId);

    const setFields: Record<string, any> = {
      'providers.$.updatedAt': new Date(),
    };

    if (typeof initialTokens === 'number' && !Number.isNaN(initialTokens) && initialTokens >= 0) {
      setFields['providers.$.initialTokens'] = Math.round(initialTokens);
      setFields['providers.$.isCustomInitial'] = true;
      setFields['providers.$.quotaSource'] = 'User Custom Billing Budget';
    }

    if (resetUsed === true) {
      setFields['providers.$.usedTokens'] = 0;
      setFields['providers.$.promptTokens'] = 0;
      setFields['providers.$.completionTokens'] = 0;
      setFields['providers.$.lastStatus'] = 'completed';
    }

    await UserTokenQuota.updateOne({ userId, 'providers.provider': provider }, { $set: setFields });

    return getTokenUsageHandler(req, res);
  } catch (error: any) {
    return res.status(500).json({ success: false, error: error.message });
  }
};

/**
 * POST /api/user/token-usage/record
 * Receives token telemetry after AI operations finish and updates balances.
 */
export const recordTokenUsageHandler = async (req: Request, res: Response) => {
  try {
    const userId = req.body?.userId || (req as any).user?.id || 'mock_user_id';
    const {
      provider,
      model,
      operation,
      promptTokens,
      completionTokens,
      totalTokens,
      quotaLimit,
      quotaRemaining,
      status,
      projectId,
    } = req.body;

    await recordTokenUsageAtomic({
      userId,
      provider: provider || 'groq',
      model,
      operation: operation || 'AI Synthesis Operation',
      promptTokens,
      completionTokens,
      totalTokens,
      quotaLimit,
      quotaRemaining,
      status: status || 'completed',
      projectId,
    });

    return res.status(200).json({ success: true });
  } catch (error: any) {
    return res.status(500).json({ success: false, error: error.message });
  }
};

/**
 * POST /api/user/token-usage/sync
 * Probes live rate-limit headers from the user's entered API keys without exposing personal keys.
 */
export const syncLiveQuotasHandler = async (req: Request, res: Response) => {
  try {
    const userId = (req as any).user?.id || req.body?.userId || 'mock_user_id';
    const userKeys = await getUserApiKeys(userId, req);
    await ensureUserTokenQuotaDoc(userId);

    const probeRes = await axios.post(
      `${AI_SERVICE_URL}/api/user/probe-quotas`,
      { user_api_keys: userKeys },
      { timeout: 15000 }
    );

    const probes = probeRes.data?.quotas || {};
    const now = new Date();
    for (const p of ALL_PROVIDERS) {
      const info = probes[p];
      if (!info || !info.ok) continue;
      const setFields: Record<string, any> = {
        'providers.$.lastSyncedAt': now,
        'providers.$.updatedAt': now,
      };
      if (typeof info.limit_tokens === 'number' && info.limit_tokens > 0) {
        setFields['providers.$.liveLimitTokens'] = Math.round(info.limit_tokens);
        setFields['providers.$.initialTokens'] = Math.round(info.limit_tokens);
        setFields['providers.$.isCustomInitial'] = false;
        setFields['providers.$.quotaSource'] = info.source || 'Live API Rate-Limit Header';
      }
      if (typeof info.remaining_tokens === 'number' && info.remaining_tokens >= 0) {
        setFields['providers.$.liveRemainingTokens'] = Math.round(info.remaining_tokens);
      }
      await UserTokenQuota.updateOne({ userId, 'providers.provider': p }, { $set: setFields });
    }

    return getTokenUsageHandler(req, res);
  } catch (error: any) {
    return res.status(500).json({ success: false, error: error.message });
  }
};

/**
 * POST /api/user/token-usage/reset
 * Resets used tokens for one or all providers (e.g. when switching to fresh API keys).
 */
export const resetTokenUsageHandler = async (req: Request, res: Response) => {
  try {
    const userId = (req as any).user?.id || req.body?.userId || 'mock_user_id';
    const { provider } = req.body || {};

    await ensureUserTokenQuotaDoc(userId);

    if (provider && ALL_PROVIDERS.includes(provider)) {
      await UserTokenQuota.updateOne(
        { userId, 'providers.provider': provider },
        {
          $set: {
            'providers.$.usedTokens': 0,
            'providers.$.promptTokens': 0,
            'providers.$.completionTokens': 0,
            'providers.$.lastStatus': 'completed',
            'providers.$.updatedAt': new Date(),
          },
        }
      );
    } else {
      const doc = await ensureUserTokenQuotaDoc(userId);
      doc.providers.forEach((p) => {
        p.usedTokens = 0;
        p.promptTokens = 0;
        p.completionTokens = 0;
        p.lastStatus = 'completed';
        p.updatedAt = new Date();
      });
      await doc.save();
    }

    return getTokenUsageHandler(req, res);
  } catch (error: any) {
    return res.status(500).json({ success: false, error: error.message });
  }
};
