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
} from '../controllers/tokenUsage.controller.js';

const router = Router();

router.get('/api-keys', getUserApiKeysHandler);
router.post('/api-keys', saveUserApiKeysHandler);
router.get('/token-usage', getTokenUsageHandler);
router.put('/token-usage/initial', updateInitialTokensHandler);
router.post('/token-usage/record', recordTokenUsageHandler);
router.post('/token-usage/reset', resetTokenUsageHandler);

export default router;
