import { Router } from 'express';
import {
  getUserApiKeysHandler,
  saveUserApiKeysHandler,
} from '../controllers/user.controller.js';
import {
  getTokenUsageHandler,
  updateInitialTokensHandler,
  recordTokenUsageHandler,
  resetTokenUsageHandler,
  syncLiveQuotasHandler,
} from '../controllers/tokenUsage.controller.js';

const router = Router();

router.get('/api-keys', getUserApiKeysHandler);
router.post('/api-keys', saveUserApiKeysHandler);
router.get('/token-usage', getTokenUsageHandler);
router.put('/token-usage/initial', updateInitialTokensHandler);
router.post('/token-usage/record', recordTokenUsageHandler);
router.post('/token-usage/reset', resetTokenUsageHandler);
router.post('/token-usage/sync', syncLiveQuotasHandler);

export default router;
