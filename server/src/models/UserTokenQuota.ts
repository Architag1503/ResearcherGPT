import mongoose, { Schema, Document } from 'mongoose';

export type ApiProviderKey = 'groq' | 'gemini' | 'openai' | 'anthropic' | 'qwen';

export interface IProviderQuota {
  provider: ApiProviderKey;
  initialTokens: number;
  usedTokens: number;
  promptTokens: number;
  completionTokens: number;
  isCustomInitial?: boolean;
  quotaSource?: string;
  quotaWindow?: 'daily' | 'minute' | 'account_grant' | 'prepaid';
  liveLimitTokens?: number;
  liveRemainingTokens?: number;
  lastSyncedAt?: Date;
  lastOperation?: string;
  lastModel?: string;
  lastStatus?: 'completed' | 'exhausted' | 'error';
  updatedAt?: Date;
}

export interface ITokenOperationLog {
  operation: string;
  provider: ApiProviderKey;
  model: string;
  promptTokens: number;
  completionTokens: number;
  totalTokens: number;
  status: 'completed' | 'exhausted' | 'error';
  projectId?: string;
  timestamp: Date;
}

export interface IUserTokenQuota extends Document {
  userId: string;
  providers: IProviderQuota[];
  operationHistory: ITokenOperationLog[];
  createdAt: Date;
  updatedAt: Date;
}

export const DEFAULT_PROVIDER_QUOTAS: Record<
  ApiProviderKey,
  {
    initialTokens: number;
    label: string;
    model: string;
    quotaSource: string;
    quotaWindow: 'daily' | 'minute' | 'account_grant' | 'prepaid';
  }
> = {
  groq: {
    initialTokens: 200000,
    label: 'Groq',
    model: 'openai/gpt-oss-120b / llama-3.3-70b-versatile',
    quotaSource: 'Groq Free Tier baseline (200,000 TPD) · auto-syncs live x-ratelimit-limit-tokens',
    quotaWindow: 'daily',
  },
  gemini: {
    initialTokens: 250000,
    label: 'Google Gemini',
    model: 'gemini-2.5-flash',
    quotaSource: 'Google AI Studio Free Tier (250,000 TPM rate window)',
    quotaWindow: 'minute',
  },
  openai: {
    initialTokens: 0,
    label: 'OpenAI',
    model: 'gpt-4o / gpt-4o-mini',
    quotaSource: 'Prepaid Billing Account · auto-syncs live x-ratelimit-limit-tokens header or set budget',
    quotaWindow: 'prepaid',
  },
  anthropic: {
    initialTokens: 0,
    label: 'Anthropic Claude',
    model: 'claude-3-5-sonnet',
    quotaSource: 'Prepaid Billing Account · auto-syncs live anthropic-ratelimit-tokens-limit header or set budget',
    quotaWindow: 'prepaid',
  },
  qwen: {
    initialTokens: 1000000,
    label: 'Qwen (DashScope)',
    model: 'qwen-plus / qwen-image',
    quotaSource: 'Alibaba Cloud Model Studio Free Quota (1,000,000 / model)',
    quotaWindow: 'account_grant',
  },
};

const ProviderQuotaSchema = new Schema<IProviderQuota>(
  {
    provider: { type: String, enum: ['groq', 'gemini', 'openai', 'anthropic', 'qwen'], required: true },
    initialTokens: { type: Number, required: true, min: 0 },
    usedTokens: { type: Number, default: 0, min: 0 },
    promptTokens: { type: Number, default: 0, min: 0 },
    completionTokens: { type: Number, default: 0, min: 0 },
    isCustomInitial: { type: Boolean, default: false },
    quotaSource: { type: String, default: '' },
    quotaWindow: { type: String, enum: ['daily', 'minute', 'account_grant', 'prepaid'], default: 'account_grant' },
    liveLimitTokens: { type: Number, default: undefined },
    liveRemainingTokens: { type: Number, default: undefined },
    lastSyncedAt: { type: Date, default: undefined },
    lastOperation: { type: String, default: '' },
    lastModel: { type: String, default: '' },
    lastStatus: { type: String, enum: ['completed', 'exhausted', 'error'], default: 'completed' },
    updatedAt: { type: Date, default: Date.now },
  },
  { _id: false }
);

const TokenOperationLogSchema = new Schema<ITokenOperationLog>(
  {
    operation: { type: String, required: true },
    provider: { type: String, enum: ['groq', 'gemini', 'openai', 'anthropic', 'qwen'], required: true },
    model: { type: String, default: '' },
    promptTokens: { type: Number, default: 0, min: 0 },
    completionTokens: { type: Number, default: 0, min: 0 },
    totalTokens: { type: Number, default: 0, min: 0 },
    status: { type: String, enum: ['completed', 'exhausted', 'error'], default: 'completed' },
    projectId: { type: String, default: '' },
    timestamp: { type: Date, default: Date.now },
  },
  { _id: false }
);

const UserTokenQuotaSchema: Schema = new Schema(
  {
    userId: { type: String, required: true, unique: true, index: true },
    providers: { type: [ProviderQuotaSchema], default: [] },
    operationHistory: { type: [TokenOperationLogSchema], default: [] },
  },
  { timestamps: true }
);

export default mongoose.model<IUserTokenQuota>('UserTokenQuota', UserTokenQuotaSchema);
