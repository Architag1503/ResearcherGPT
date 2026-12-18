import { Request, Response } from 'express';
import { Queue } from 'bullmq';
import fs from 'fs';
import path from 'path';
import crypto from 'crypto';
import { S3Client, PutObjectCommand } from '@aws-sdk/client-s3';
import Paper from '../models/Paper.js';
import PaperChunk from '../models/PaperChunk.js';
import { bullConfig } from '../config/redis.js';
import { getUserApiKeys } from '../utils/userKeys.js';

const s3Client = new S3Client({
  endpoint: process.env.R2_ENDPOINT || 'https://10daf3809212776719f5a55b3f6b0f6e.r2.cloudflarestorage.com',
  region: process.env.R2_REGION || 'auto',
  forcePathStyle: true,
  credentials: {
    accessKeyId: process.env.R2_ACCESS_KEY_ID || '',
    secretAccessKey: process.env.R2_SECRET_ACCESS_KEY || '',
  },
});

let pdfQueue: Queue | null = null;
if (process.env.DISABLE_QUEUE !== 'true') {
  try {
    pdfQueue = new Queue('pdf-processing', {
      ...bullConfig,
      defaultJobOptions: {
        attempts: 3,
        backoff: {
          type: 'exponential',
          delay: 5000,
        },
        removeOnComplete: true,
        removeOnFail: false,
      }
    });
    pdfQueue.on('error', (err) => {
      console.warn('[paper.controller] Queue error:', err.message);
    });
  } catch (err: any) {
    console.warn('[paper.controller] BullMQ Queue init failed:', err.message);
  }
}

export const uploadPaper = async (req: Request, res: Response) => {
  try {
    const { projectId } = req.body;
    const file = req.file;
    // Extract user API keys (header or DB) so we can forward ONLY user keys to the AI service
    const userId = (req as any).user?.id || (req as any).auth?.userId || '';
    const userKeys = await getUserApiKeys(userId, req);
    const userGeminiKey = userKeys.gemini || undefined;

    if (!projectId) {
      return res.status(400).json({ error: 'projectId is required' });
    }
    if (!file) {
      return res.status(400).json({ error: 'PDF file is required' });
    }

    // Stage 1: Validate file size (50MB) and type
    const MAX_SIZE = 50 * 1024 * 1024;
    if (file.size > MAX_SIZE) {
      if (fs.existsSync(file.path)) fs.unlinkSync(file.path);
      return res.status(400).json({ error: 'File size exceeds 50MB limit.' });
    }
    if (file.mimetype !== 'application/pdf') {
      if (fs.existsSync(file.path)) fs.unlinkSync(file.path);
      return res.status(400).json({ error: 'Only PDF files are supported.' });
    }

    const buffer = fs.readFileSync(file.path);

    // Validate magic PDF signature (%PDF-)
    const signature = buffer.toString('utf8', 0, 5);
    if (signature !== '%PDF-') {
      if (fs.existsSync(file.path)) fs.unlinkSync(file.path);
      return res.status(400).json({ error: 'Invalid PDF signature. File may be corrupted.' });
    }

    // Check if PDF is encrypted / password protected
    const headerStr = buffer.toString('utf8', 0, Math.min(buffer.length, 16384));
    if (headerStr.includes('/Encrypt')) {
      if (fs.existsSync(file.path)) fs.unlinkSync(file.path);
      return res.status(400).json({ error: 'PDF is encrypted or password-protected.' });
    }

    // Calculate SHA-256 checksum
    const hash = crypto.createHash('sha256');
    hash.update(buffer);
    const checksum = hash.digest('hex');

    // Deduplication check: check if this file is already processed in MongoDB
    const existingPaper = await Paper.findOne({ checksum, status: 'processed' });

    let storageUrl = '';
    let paper: any;

    if (existingPaper) {
      console.log(`[uploadPaper] Duplicate paper detected (checksum: ${checksum}). Reusing existing processed data.`);
      
      // Reuse PDF from R2
      storageUrl = existingPaper.storageUrl || existingPaper.pdfUrl || '';

      // Create new Paper entry for the new project
      paper = new Paper({
        projectId,
        title: existingPaper.title,
        authors: existingPaper.authors,
        doi: existingPaper.doi,
        journal: existingPaper.journal,
        year: existingPaper.year,
        abstract: existingPaper.abstract,
        pdfUrl: storageUrl,
        storageUrl,
        checksum,
        status: 'processed',
        currentStage: 'Completed',
        progress: 100,
        metadata: existingPaper.metadata,
      });
      await paper.save();

      // Duplicate database chunks to save processing time
      const existingChunks = await PaperChunk.find({ paperId: existingPaper._id });
      if (existingChunks.length > 0) {
        const newChunks = existingChunks.map((c) => ({
          paperId: paper._id,
          projectId,
          chunkIndex: c.chunkIndex,
          textContent: c.textContent,
          pageNumber: c.pageNumber,
          qdrantId: c.qdrantId,
        }));
        await PaperChunk.insertMany(newChunks);
      }

      // Clean up temp file
      try {
        if (fs.existsSync(file.path)) {
          fs.unlinkSync(file.path);
        }
      } catch (err) {
        console.warn('[uploadPaper] Failed to delete duplicate temp local file:', err);
      }
    } else {
      const hasR2Creds = process.env.R2_ACCESS_KEY_ID && process.env.R2_SECRET_ACCESS_KEY;
      let isUploadedToR2 = false;

      if (hasR2Creds) {
        try {
          // Stage 1: Upload to Cloudflare R2
          const bucketName = process.env.R2_BUCKET_NAME || 'researcher-gpt';
          const key = `uploads/${Date.now()}-${file.filename || file.originalname}`;

          const uploadParams = {
            Bucket: bucketName,
            Key: key,
            Body: buffer,
            ContentType: 'application/pdf',
          };

          await s3Client.send(new PutObjectCommand(uploadParams));
          storageUrl = `${process.env.R2_ENDPOINT || 'https://10daf3809212776719f5a55b3f6b0f6e.r2.cloudflarestorage.com'}/${bucketName}/${key}`;
          isUploadedToR2 = true;
        } catch (err: any) {
          console.warn('[uploadPaper] R2 upload failed, falling back to local file storage:', err.message);
        }
      }

      if (isUploadedToR2) {
        // Create paper record with pending status (R2 path)
        paper = new Paper({
          projectId,
          title: file.originalname.replace(/\.[^/.]+$/, ''),
          authors: [],
          status: 'pending',
          pdfUrl: storageUrl,
          storageUrl,
          checksum,
          currentStage: 'Queued',
          progress: 10,
        });
      } else {
        // Fallback: Create paper record using local file path (do NOT delete local file)
        paper = new Paper({
          projectId,
          title: file.originalname.replace(/\.[^/.]+$/, ''),
          authors: [],
          status: 'pending',
          pdfUrl: file.path.replace(/\\/g, '/'),
          checksum,
          currentStage: 'Queued',
          progress: 10,
        });
      }
      await paper.save();

      // Immediately delete temporary local files ONLY if it was uploaded to R2
      if (isUploadedToR2) {
        try {
          if (fs.existsSync(file.path)) {
            fs.unlinkSync(file.path);
          }
        } catch (err) {
          console.warn('[uploadPaper] Failed to delete temp local file:', err);
        }
      }
    }

    // Queue the PDF processing background job (only if Redis is available)
    let jobId: string | undefined;
    if (pdfQueue) {
      const job = await pdfQueue.add('pdf-processing', {
        paperId: paper._id,
        projectId,
        storageUrl,
        checksum,
        reusePaperId: existingPaper ? existingPaper._id : undefined,
        processingVersion: '1.0.0',
        // Forward strictly the user's own API keys so OCR/embeddings/graph use per-user keys
        userId,
        userGeminiKey: userGeminiKey || null,
        userApiKeys: userKeys,
      });
      jobId = job.id;
      
      return res.status(201).json({
        message: 'Paper upload successful, processing queued.',
        paper,
        jobId,
      });
    } else {
      console.warn('[uploadPaper] PDF queue unavailable — processing failed.');
      paper.status = 'failed';
      paper.currentStage = 'Failed (Queue Unavailable)';
      await paper.save();
      
      try {
        if (fs.existsSync(file.path)) fs.unlinkSync(file.path);
      } catch (err) {}
      
      return res.status(503).json({ error: 'AI processing queue is unavailable. Please try again later.' });
    }
  } catch (error: any) {
    console.error('[uploadPaper] Error:', error.message);
    try {
      if (req.file && fs.existsSync(req.file.path)) {
        fs.unlinkSync(req.file.path);
      }
    } catch (e) {}
    return res.status(500).json({ error: error.message });
  }
};

export const getPapers = async (req: Request, res: Response) => {
  try {
    const { projectId } = req.query;
    if (!projectId) {
      return res.status(400).json({ error: 'projectId is required' });
    }
    const papers = await Paper.find({ projectId }).sort({ createdAt: -1 });
    return res.status(200).json(papers);
  } catch (error: any) {
    return res.status(500).json({ error: error.message });
  }
};

export const getPaperById = async (req: Request, res: Response) => {
  try {
    const { paperId } = req.params;
    const paper = await Paper.findById(paperId);
    if (!paper) {
      return res.status(404).json({ error: 'Paper not found' });
    }
    return res.status(200).json(paper);
  } catch (error: any) {
    return res.status(500).json({ error: error.message });
  }
};

export const deletePaper = async (req: Request, res: Response) => {
  try {
    const { paperId } = req.params;
    
    // Safety check: if it is a mock ID (e.g. random float from client fallback), return 200 to allow UI to remove it
    const mongoose = await import('mongoose');
    if (!mongoose.default.Types.ObjectId.isValid(paperId)) {
      console.log(`[deletePaper] Invalid paperId "${paperId}" (likely local mock). Returning 200 for clean UI removal.`);
      return res.status(200).json({ message: 'Paper deleted successfully (mock cleanup)' });
    }

    const paper = await Paper.findByIdAndDelete(paperId);
    if (!paper) {
      return res.status(404).json({ error: 'Paper not found' });
    }

    // If local storage was used, delete the file from the filesystem
    if (paper.pdfUrl && !paper.storageUrl) {
      try {
        if (fs.existsSync(paper.pdfUrl)) {
          fs.unlinkSync(paper.pdfUrl);
          console.log(`[deletePaper] Deleted local PDF file: ${paper.pdfUrl}`);
        }
      } catch (err: any) {
        console.warn(`[deletePaper] Failed to delete local file ${paper.pdfUrl}:`, err.message);
      }
    }

    return res.status(200).json({ message: 'Paper deleted successfully' });
  } catch (error: any) {
    return res.status(500).json({ error: error.message });
  }
};

export const getPaperPdf = async (req: Request, res: Response) => {
  try {
    const { paperId } = req.params;
    const paper = await Paper.findById(paperId);
    if (!paper) {
      return res.status(404).json({ error: 'Paper not found' });
    }

    if (paper.storageUrl) {
      // Dynamic import to keep S3 pre-signer cleanly resolved
      const { getSignedUrl } = await import("@aws-sdk/s3-request-presigner");
      const { GetObjectCommand } = await import("@aws-sdk/client-s3");

      const bucketName = process.env.R2_BUCKET_NAME || 'researcher-gpt';
      const urlObj = new URL(paper.storageUrl);
      const key = urlObj.pathname.replace(`/${bucketName}/`, '').replace(/^\//, '');

      const command = new GetObjectCommand({ Bucket: bucketName, Key: key });
      const presignedUrl = await getSignedUrl(s3Client, command, { expiresIn: 3600 });

      return res.redirect(presignedUrl);
    } else if (paper.pdfUrl) {
      const filePath = path.resolve(paper.pdfUrl);
      if (fs.existsSync(filePath)) {
        return res.sendFile(filePath);
      }
      return res.status(404).json({ error: 'Local PDF file not found' });
    }

    return res.status(404).json({ error: 'PDF path not configured' });
  } catch (error: any) {
    console.error('[getPaperPdf] Error:', error.message);
    return res.status(500).json({ error: error.message });
  }
};

export const uploadVisualImage = async (req: Request, res: Response) => {
  try {
    const file = req.file;
    if (!file) {
      return res.status(400).json({ error: 'No image file uploaded' });
    }

    const host = req.get('host') || 'localhost:5000';
    const protocol = req.protocol || 'http';
    const relativeUrl = `uploads/${file.filename}`;
    let finalUrl = `${protocol}://${host}/${relativeUrl}`;

    // If R2 credentials exist, attempt upload to Cloudflare R2
    const hasR2Creds = !!(process.env.R2_ACCESS_KEY_ID && process.env.R2_SECRET_ACCESS_KEY);
    if (hasR2Creds) {
      try {
        const bucketName = process.env.R2_BUCKET_NAME || 'researcher-gpt';
        const key = `visuals/${Date.now()}-${file.filename}`;
        const fileContent = fs.readFileSync(file.path);

        const uploadParams = {
          Bucket: bucketName,
          Key: key,
          Body: fileContent,
          ContentType: file.mimetype || 'image/png',
        };

        await s3Client.send(new PutObjectCommand(uploadParams));
        if (process.env.R2_PUBLIC_URL) {
          finalUrl = `${process.env.R2_PUBLIC_URL.replace(/\/+$/, '')}/${key}`;
        }
      } catch (r2Err: any) {
        console.warn('[uploadVisualImage] R2 upload failed, using direct host URL:', r2Err.message);
      }
    }

    // Convert to base64 Data URL so the frontend can also use it losslessly
    let base64Url: string | undefined = undefined;
    try {
      const buffer = fs.readFileSync(file.path);
      base64Url = `data:${file.mimetype || 'image/png'};base64,${buffer.toString('base64')}`;
    } catch (b64Err) {}

    return res.status(200).json({
      success: true,
      url: finalUrl,
      relativeUrl: `/${relativeUrl}`,
      dataUrl: base64Url,
      filename: file.filename,
      size: file.size,
      mimetype: file.mimetype,
    });
  } catch (error: any) {
    console.error('[uploadVisualImage] Error:', error.message);
    return res.status(500).json({ error: error.message });
  }
};

export const retryPaperProcessing = async (req: Request, res: Response) => {
  try {
    const { paperId } = req.params;
    const paper = await Paper.findById(paperId);
    if (!paper) {
      return res.status(404).json({ error: 'Paper not found' });
    }

    const userId = (req as any).user?.id || (req as any).auth?.userId || '';
    const userKeys = await getUserApiKeys(userId, req);

    paper.status = 'pending';
    paper.currentStage = 'Queued';
    paper.progress = 10;
    paper.processingError = '';
    paper.completedStages = [];
    await paper.save();

    if (pdfQueue) {
      const job = await pdfQueue.add('pdf-processing', {
        paperId: paper._id,
        projectId: paper.projectId,
        storageUrl: paper.storageUrl,
        checksum: paper.checksum,
        processingVersion: '1.0.0',
        userId,
        userGeminiKey: userKeys.gemini || null,
        userApiKeys: userKeys,
      });

      return res.status(200).json({
        message: 'Paper processing re-queued successfully.',
        paper,
        jobId: job.id,
      });
    } else {
      return res.status(503).json({ error: 'Queue is unavailable. Cannot retry right now.' });
    }
  } catch (error: any) {
    console.error('[retryPaperProcessing] Error:', error.message);
    return res.status(500).json({ error: error.message });
  }
};

