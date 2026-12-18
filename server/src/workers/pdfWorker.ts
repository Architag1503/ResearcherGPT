import { Worker, Job } from 'bullmq';
import axios from 'axios';
import fs from 'fs';
import path from 'path';
import { S3Client, GetObjectCommand } from '@aws-sdk/client-s3';
import { bullConfig } from '../config/redis.js';
import Paper from '../models/Paper.js';
import PaperChunk from '../models/PaperChunk.js';
import { extractPdfFallback } from '../utils/pdfFallback.js';

const AI_SERVICE_URL = process.env.AI_SERVICE_URL || 'http://localhost:8000';

const s3Client = new S3Client({
  endpoint: process.env.R2_ENDPOINT || 'https://10daf3809212776719f5a55b3f6b0f6e.r2.cloudflarestorage.com',
  region: process.env.R2_REGION || 'auto',
  forcePathStyle: true,
  credentials: {
    accessKeyId: process.env.R2_ACCESS_KEY_ID || '',
    secretAccessKey: process.env.R2_SECRET_ACCESS_KEY || '',
  },
});

const streamToBuffer = async (stream: any): Promise<Buffer> => {
  return new Promise((resolve, reject) => {
    const chunks: any[] = [];
    stream.on('data', (chunk: any) => chunks.push(chunk));
    stream.on('error', reject);
    stream.on('end', () => resolve(Buffer.concat(chunks)));
  });
};

const updateProgress = async (paperId: string, stage: string, progress: number, completedStage?: string) => {
  const update: any = { currentStage: stage, progress };
  if (completedStage) {
    update.$addToSet = { completedStages: completedStage };
  }
  await Paper.findByIdAndUpdate(paperId, update);
};

let pdfWorker: Worker | null = null;

try {
  pdfWorker = new Worker(
    'pdf-processing',
    async (job: Job) => {
      const { paperId, projectId, storageUrl, checksum, reusePaperId, userId, userGeminiKey, userApiKeys } = job.data;
      console.log(`[pdfWorker] Processing paper ${paperId} (project: ${projectId})`);

      // Track retry count
      await Paper.findByIdAndUpdate(paperId, { $inc: { retryCount: 1 } });

      const paper = await Paper.findById(paperId);
      if (!paper) throw new Error('Paper not found in MongoDB');

      const completed = paper.completedStages || [];

      try {
        await Paper.findByIdAndUpdate(paperId, { status: 'processing', processingError: '' });

        let chunks = [];
        let metadata: any = {};

        // Stage 10: Error Recovery / Resumability
        let hasParsed = completed.includes('Parsing') && completed.includes('Chunking');
        if (hasParsed) {
          const existingChunks = await PaperChunk.countDocuments({ paperId });
          if (existingChunks === 0) {
            console.log(`[pdfWorker] hasParsed was true but 0 chunks found in DB for paper ${paperId}. Forcing re-parsing.`);
            hasParsed = false;
          }
        }

        if (reusePaperId) {
          // Stage 11: Deduplication — Reuse existing chunks and vectors
          await updateProgress(paperId, 'Vector Indexing', 80);
          console.log(`[pdfWorker] Reusing existing paper vectors (source: ${reusePaperId})`);
          
          const response = await axios.post(`${AI_SERVICE_URL}/api/pdf/process`, {
            paper_id: paperId,
            project_id: projectId,
            reuse_paper_id: reusePaperId,
            storage_url: storageUrl,
            file_path: '',
            user_id: userId || '',
            user_gemini_key: userGeminiKey || userApiKeys?.gemini || null,
            user_api_keys: userApiKeys || (userGeminiKey ? { gemini: userGeminiKey } : null),
          });

          if (!response.data.success) {
            throw new Error(response.data.error || 'Failed to reuse vectors on AI service');
          }

          metadata = response.data.metadata || {};
          await updateProgress(paperId, 'Vector Indexing', 90, 'Vector Indexing');
        } else {
          let fileBase64 = '';
          let aiServiceStorageUrl = storageUrl;
          let localFilePath = '';

          // Step 1: Downloading from R2 (or local file fallback)
          if (!hasParsed) {
            await updateProgress(paperId, 'Downloading', 20);
            
            if (storageUrl) {
              console.log(`[pdfWorker] Generating pre-signed URL for object storage: ${storageUrl}`);
              const bucketName = process.env.R2_BUCKET_NAME || 'researcher-gpt';
              const urlObj = new URL(storageUrl);
              const key = urlObj.pathname.replace(`/${bucketName}/`, '').replace(/^\//, '');

              const { getSignedUrl } = await import('@aws-sdk/s3-request-presigner');
              const command = new GetObjectCommand({ Bucket: bucketName, Key: key });
              // Generate a pre-signed URL valid for 15 minutes
              aiServiceStorageUrl = await getSignedUrl(s3Client, command, { expiresIn: 900 });
              console.log(`[pdfWorker] Pre-signed URL generated successfully.`);
            } else if (paper.pdfUrl) {
              console.log(`[pdfWorker] Validating local file storage: ${paper.pdfUrl}`);
              localFilePath = paper.pdfUrl;
              if (!fs.existsSync(localFilePath)) {
                localFilePath = path.join('uploads', path.basename(paper.pdfUrl));
                if (!fs.existsSync(localFilePath)) {
                  throw new Error(`Local file not found at path: ${paper.pdfUrl}`);
                }
              }
              // fileBase64 is left empty to avoid memory spikes
            } else {
              throw new Error('No storage URL or local path configured.');
            }
            
            await updateProgress(paperId, 'Downloading', 30, 'Downloading');
          }

          // Step 2: Parsing & Chunking on AI service
          if (!hasParsed) {
            await updateProgress(paperId, 'Parsing', 40);

            // Parsing & Chunking on AI service with automatic 429 backoff retry + local Node fallback
            let response: any = null;
            let lastAiErr: any = null;
            const maxAiRetries = 3;
            for (let aiAttempt = 0; aiAttempt < maxAiRetries; aiAttempt++) {
              try {
                response = await axios.post(`${AI_SERVICE_URL}/api/pdf/process`, {
                  paper_id: paperId,
                  project_id: projectId,
                  file_base64: fileBase64,
                  storage_url: aiServiceStorageUrl,
                  file_path: localFilePath,
                  // Forward strictly the user's own keys so OCR/embeddings use per-user keys
                  user_id: userId || '',
                  user_gemini_key: userGeminiKey || userApiKeys?.gemini || null,
                  user_api_keys: userApiKeys || (userGeminiKey ? { gemini: userGeminiKey } : null),
                }, {
                  timeout: 600000, // 10 minutes timeout to allow large papers to process fully
                  maxBodyLength: Infinity,
                  maxContentLength: Infinity
                });
                lastAiErr = null;
                break;
              } catch (aiErr: any) {
                lastAiErr = aiErr;
                const status = aiErr.response?.status;
                const is429 = status === 429 || String(aiErr.message).includes('429');
                const isTransient = is429 || (status >= 500 && status < 600) || ['ECONNREFUSED', 'ETIMEDOUT', 'ECONNRESET'].includes(aiErr.code);
                if (isTransient && aiAttempt < maxAiRetries - 1) {
                  const retryAfterHeader = parseInt(aiErr.response?.headers?.['retry-after'] || '', 10);
                  const baseMs = Number.isFinite(retryAfterHeader) && retryAfterHeader > 0
                    ? Math.min(retryAfterHeader * 1000, 20000)
                    : (aiAttempt + 1) * 5000;
                  const jitterMs = Math.floor(Math.random() * 1500);
                  const retryDelay = baseMs + jitterMs;
                  console.warn(`[pdfWorker] AI service transient/429 error (${status || aiErr.message}). Backing off ${(retryDelay / 1000).toFixed(1)}s (attempt ${aiAttempt + 1}/${maxAiRetries})...`);
                  await updateProgress(paperId, is429 ? `Rate Limited (Retrying in ${Math.round(retryDelay / 1000)}s)` : `Reconnecting to AI parser...`, 45);
                  await new Promise(r => setTimeout(r, retryDelay));
                  continue;
                }
                break;
              }
            }

            let processedChunks: any[] | undefined;
            let processedMeta: any | undefined;

            const aiReturnedError = lastAiErr || (response?.data && !response.data.success);
            if (aiReturnedError) {
              const aiErrMsg = lastAiErr
                ? (lastAiErr.response?.data?.error || lastAiErr.message)
                : (response?.data?.error || 'AI service processing failed');
              console.warn(`[pdfWorker] AI service PDF processing failed (${aiErrMsg}). Engaging local Node.js PDF fallback...`);
              await updateProgress(paperId, 'Parsing (Fallback Engine)', 50);

              let pdfBuffer: Buffer | null = null;
              if (storageUrl) {
                const bucketName = process.env.R2_BUCKET_NAME || 'researcher-gpt';
                const urlObj = new URL(storageUrl);
                const key = urlObj.pathname.replace(`/${bucketName}/`, '').replace(/^\//, '');
                const obj = await s3Client.send(new GetObjectCommand({ Bucket: bucketName, Key: key }));
                pdfBuffer = await streamToBuffer(obj.Body);
              } else if (localFilePath && fs.existsSync(localFilePath)) {
                pdfBuffer = fs.readFileSync(localFilePath);
              }

              if (!pdfBuffer) {
                throw lastAiErr || new Error(aiErrMsg);
              }

              const fallbackResult = await extractPdfFallback(pdfBuffer, paper.title);
              processedChunks = fallbackResult.chunks;
              processedMeta = fallbackResult.metadata;
            } else {
              processedChunks = response.data.chunks;
              processedMeta = response.data.metadata;
            }

            chunks = processedChunks || [];
            metadata = processedMeta || {};

            await updateProgress(paperId, 'Chunking', 60, 'Parsing');

            // Save chunks to MongoDB
            if (chunks.length > 0) {
              // Delete existing chunks if retrying
              await PaperChunk.deleteMany({ paperId });
              const chunkDocuments = chunks.map((c: any) => ({
                paperId,
                projectId,
                chunkIndex: c.chunk_index,
                textContent: c.text_content,
                pageNumber: c.page_number,
                qdrantId: c.qdrant_id,
              }));
              await PaperChunk.insertMany(chunkDocuments);
            } else {
              throw new Error('No extractable text or OCR content found in this PDF.');
            }
            await updateProgress(paperId, 'Embedding', 80, 'Chunking');
          } else {
            console.log('[pdfWorker] Skipping PDF download and parsing, chunks already generated.');
            // Fetch metadata and chunks from existing MongoDB state for indexing
            metadata = paper.metadata || {};
            const existingDbChunks = await PaperChunk.find({ paperId });
            chunks = existingDbChunks.map(c => ({
              chunk_index: c.chunkIndex,
              text_content: c.textContent,
              page_number: c.pageNumber,
              qdrant_id: c.qdrantId,
            }));
          }

          // Step 3: Vector Indexing
          if (!completed.includes('Vector Indexing')) {
            await updateProgress(paperId, 'Vector Indexing', 90, 'Vector Indexing');
          }
        }

        // Stage 6: Graph Construction (Trigger project graph update)
        await updateProgress(paperId, 'Graph Construction', 95);
        try {
          await axios.post(`${AI_SERVICE_URL}/api/graph/generate`, {
            project_id: projectId,
            user_api_keys: userApiKeys || (userGeminiKey ? { gemini: userGeminiKey } : null),
          }, { timeout: 30000 });
          await updateProgress(paperId, 'Graph Construction', 98, 'Graph Construction');
        } catch (err: any) {
          console.warn('[pdfWorker] Graph generation warning:', err.message);
          let warningMsg = err.response?.data?.error || err.message;
          metadata.extra_meta = metadata.extra_meta || {};
          metadata.extra_meta.warnings = metadata.extra_meta.warnings || [];
          metadata.extra_meta.warnings.push(`Graph Generation: ${warningMsg}`);
        }

        // Stage 8: Validation
        await updateProgress(paperId, 'Validation', 99);
        const dbChunksCount = await PaperChunk.countDocuments({ paperId });
        if (dbChunksCount === 0) {
          throw new Error('Validation failed: No text chunks found in database.');
        }

        // Save metadata and update status to processed
        await Paper.findByIdAndUpdate(paperId, {
          status: 'processed',
          title: metadata.title || paper.title || 'Untitled',
          authors: metadata.authors || [],
          doi: metadata.doi || '',
          year: metadata.year || new Date().getFullYear(),
          abstract: metadata.abstract || '',
          journal: metadata.journal || '',
          metadata: metadata.extra_meta || {},
          progress: 100,
          currentStage: 'Completed',
          completedStages: ['Downloading', 'Parsing', 'Chunking', 'Vector Indexing', 'Graph Construction', 'Validation', 'Completed']
        });

        console.log(`[pdfWorker] Successfully processed paper: ${paperId}`);
      } catch (error: any) {
        let errorDetail = error.response?.data?.error || error.message || 'Unknown processing error';
        if (String(errorDetail).includes('429') || String(errorDetail).toLowerCase().includes('rate limit')) {
          errorDetail = 'External AI provider quota limit reached (Status 429). The system will automatically use fallback models or you can click Retry.';
        }
        console.error(`[pdfWorker] Error processing paper ${paperId}:`, errorDetail);
        await Paper.findByIdAndUpdate(paperId, {
          status: 'failed',
          processingError: errorDetail,
        });
        throw error;
      }
    },
    bullConfig
  );

  pdfWorker.on('completed', (job) => {
    console.log(`[pdfWorker] Job ${job.id} completed successfully`);
  });

  pdfWorker.on('failed', (job, err) => {
    console.error(`[pdfWorker] Job ${job?.id} failed with error:`, err);
  });

  pdfWorker.on('error', (err) => {
    console.error('[pdfWorker] Worker error:', err);
  });

  console.log('[pdfWorker] Worker initialized.');
} catch (err: any) {
  console.warn('[pdfWorker] Could not initialize — Redis unavailable. PDF processing disabled.', err.message);
}

export { pdfWorker };
