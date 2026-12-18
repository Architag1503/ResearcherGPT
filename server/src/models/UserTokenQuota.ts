import mongoose, { Schema, Document } from 'mongoose';

export type ApiProviderKey = 'groq' | 'gemini' | 'openai' | 'anthropic' | 'qwen';

export interface IProviderQuota {
  provider: ApiProviderKey;
  initialTokens: number;
  usedTokens: number;
  promptTokens: number;
  completionTokens: number;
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

export const DEFAULT_PROVIDER_QUOTAS: Record<ApiProviderKey, { initialTokens: number; label: string; model: string }> = {
  groq: { initialTokens: 500000, label: 'Groq', model: 'llama-3.3-70b-versatile' },
  gemini: { initialTokens: 1000000, label: 'Google Gemini', model: 'gemini-2.5-flash' },
  openai: { initialTokens: 250000, label: 'OpenAI', model: 'gpt-4o / gpt-4o-mini' },
  anthropic: { initialTokens: 250000, label: 'Anthropic Claude', model: 'claude-3-5-sonnet' },
  qwen: { initialTokens: 1000000, label: 'Qwen (DashScope)', model: 'qwen-plus / qwen-image' },
};

const ProviderQuotaSchema = new Schema<IProviderQuota>(
  {
    provider: { type: String, enum: ['groq', 'gemini', 'openai', 'anthropic', 'qwen'], required: true },
    initialTokens: { type: Number, required: true, min: 0 },
    usedTokens: { type: Number, default: 0, min: 0 },
    promptTokens: { type: Number, default: 0, min: 0 },
    completionTokens: { type: Number, default: 0, min: 0 },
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
