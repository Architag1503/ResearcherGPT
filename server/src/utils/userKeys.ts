import { Request } from 'express';
import UserApiKey from '../models/UserApiKey.js';

export interface ExtractedUserKeys {
  groq?: string;
  gemini?: string;
  openai?: string;
  anthropic?: string;
  qwen?: string;
  napkin?: string;
  formatex?: string;
}

export const isPrimaryOwner = (_user?: { id?: string; email?: string }): boolean => {
  // Strictly enforce user-uploaded API keys for every user (never use personal .env keys)
  return false;
};

export const hasAnyUserKey = (keys?: ExtractedUserKeys | null): boolean => {
  if (!keys) return false;
  return Boolean(
    (keys.groq && keys.groq.trim().length > 3) ||
    (keys.gemini && keys.gemini.trim().length > 3) ||
    (keys.openai && keys.openai.trim().length > 3) ||
    (keys.anthropic && keys.anthropic.trim().length > 3) ||
    (keys.qwen && keys.qwen.trim().length > 3)
  );
};

export const hasAllRequiredUserKeys = (keys: ExtractedUserKeys): boolean => {
  return Boolean(
    keys.groq && keys.groq.trim().length > 5 &&
    keys.gemini && keys.gemini.trim().length > 5 &&
    keys.openai && keys.openai.trim().length > 5 &&
    keys.anthropic && keys.anthropic.trim().length > 5 &&
    keys.qwen && keys.qwen.trim().length > 5
  );
};

export const getUserApiKeys = async (
  userId: string,
  req: Request
): Promise<ExtractedUserKeys> => {
  const headerGroq = (req.headers['x-groq-api-key'] as string)?.trim();
  const headerGemini = (req.headers['x-gemini-api-key'] as string)?.trim();
  const headerOpenai = (req.headers['x-openai-api-key'] as string)?.trim();
  const headerAnthropic = (req.headers['x-anthropic-api-key'] as string)?.trim();
  const headerQwen = (req.headers['x-qwen-api-key'] as string)?.trim();
  const headerNapkin = (req.headers['x-napkin-api-key'] as string)?.trim();
  const headerFormatex = (req.headers['x-formatex-api-key'] as string)?.trim();

  // If provided in headers, prioritize them (never read personal .env keys)
  const keys: ExtractedUserKeys = {};
  if (headerGroq) keys.groq = headerGroq;
  if (headerGemini) keys.gemini = headerGemini;
  if (headerOpenai) keys.openai = headerOpenai;
  if (headerAnthropic) keys.anthropic = headerAnthropic;
  if (headerQwen) keys.qwen = headerQwen;
  if (headerNapkin) keys.napkin = headerNapkin;
  if (headerFormatex) keys.formatex = headerFormatex;

  // If any key is missing, check database for user
  if (userId && (!keys.groq || !keys.gemini || !keys.openai || !keys.anthropic || !keys.qwen)) {
    try {
      const dbRecord = await UserApiKey.findOne({ userId });
      if (dbRecord) {
        if (!keys.groq && dbRecord.groqApiKey) keys.groq = dbRecord.groqApiKey.trim();
        if (!keys.gemini && dbRecord.geminiApiKey) keys.gemini = dbRecord.geminiApiKey.trim();
        if (!keys.openai && dbRecord.openaiApiKey) keys.openai = dbRecord.openaiApiKey.trim();
        if (!keys.anthropic && dbRecord.anthropicApiKey) keys.anthropic = dbRecord.anthropicApiKey.trim();
        if (!keys.qwen && dbRecord.qwenApiKey) keys.qwen = dbRecord.qwenApiKey.trim();
      }
    } catch (err) {
      console.warn('[getUserApiKeys] DB lookup error:', err);
    }
  }

  return keys;
};
