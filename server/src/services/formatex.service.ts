import axios from 'axios';
import FormaTexMetrics from '../models/FormaTexMetrics.js';

const AI_SERVICE_URL = process.env.AI_SERVICE_URL || 'http://localhost:8000';

export class FormaTeXService {
  /**
   * Helper to execute API actions, measure latency, and log telemetry metrics to MongoDB.
   */
  private static async executeAction<T>(
    action: 'format' | 'compile' | 'validate' | 'compliance',
    style: 'IEEE' | 'Springer' | 'ACM' | 'Elsevier' | 'Harvard' | 'APA',
    payload: any,
    endpoint: string
  ): Promise<T> {
    const startTime = Date.now();
    let success = true;
    let errorType: 'none' | 'compilation_failure' | 'formatting_failure' | 'template_validation_error' | 'network_error' = 'none';
    let errorMessage: string | undefined;

    try {
      const res = await axios.post(`${AI_SERVICE_URL}/api/formatex/${endpoint}`, payload, { timeout: 120000 });
      
      if (res.data && res.data.success) {
        return res.data as T;
      } else {
        success = false;
        errorMessage = res.data?.error || 'Action failed inside AI service';
        if (action === 'compile') errorType = 'compilation_failure';
        else if (action === 'format') errorType = 'formatting_failure';
        else errorType = 'template_validation_error';
        throw new Error(errorMessage);
      }
    } catch (err: any) {
      success = false;
      errorMessage = err.message || String(err);
      if (errorType === 'none') {
        errorType = err.code === 'ECONNREFUSED' || err.code === 'ETIMEDOUT' ? 'network_error' : 'formatting_failure';
      }
      console.error(`[FormaTeXService] Error in action ${action}:`, errorMessage);
      throw err;
    } finally {
      const apiLatency = Date.now() - startTime;
      try {
        // Save metrics to database
        const metrics = new FormaTexMetrics({
          apiLatency,
          success,
          errorType,
          targetStyle: style,
          action,
          errorMessage,
          timestamp: new Date()
        });
        await metrics.save();
      } catch (saveErr: any) {
        console.error('[FormaTeXService] Failed to save telemetry metrics:', saveErr.message);
      }
    }
  }

  // Formatting style endpoints
  public static async formatIEEE(
    manuscript: any,
    publicationType?: string,
    strict: boolean = false
  ): Promise<{ latex: string; bibtex?: string; profile?: string; validationReport?: any }> {
    return this.executeAction(
      'format',
      'IEEE',
      { manuscript, style: 'IEEE', publication_type: publicationType, strict },
      'format'
    );
  }

  public static async buildValidatedIEEE(
    manuscript: any,
    publicationType?: string,
    strict: boolean = false,
    compilePdf: boolean = true
  ): Promise<{
    success: boolean;
    profile?: string;
    latex?: string;
    bibtex?: string;
    filePath?: string;
    pdfBase64?: string;
    validationReport?: any;
    clarificationRequired?: boolean;
    options?: string[];
    error?: string;
  }> {
    const startTime = Date.now();
    let success = false;
    let errorMessage: string | undefined;
    try {
      let res: any;
      let lastErr: any;
      for (let attempt = 0; attempt < 2; attempt++) {
        try {
          res = await axios.post(
            `${AI_SERVICE_URL}/api/formatex/ieee/build`,
            {
              manuscript,
              publication_type: publicationType,
              strict,
              compile_pdf: compilePdf,
              max_retries: 3,
            },
            { timeout: 120000 }
          );
          lastErr = null;
          break;
        } catch (err: any) {
          lastErr = err;
          const status = err?.response?.status;
          const transient = status === 502 || status === 503 || status === 504 || err?.code === 'ECONNRESET' || err?.code === 'ETIMEDOUT';
          if (attempt === 0 && transient) {
            await new Promise((r) => setTimeout(r, 2500));
            continue;
          }
          throw err;
        }
      }
      if (lastErr) throw lastErr;
      success = Boolean(res.data?.success);
      if (!success) {
        errorMessage = res.data?.error || 'IEEE validation failed';
      }
      return res.data;
    } catch (err: any) {
      errorMessage = err.message || String(err);
      throw err;
    } finally {
      const apiLatency = Date.now() - startTime;
      try {
        await new FormaTexMetrics({
          apiLatency,
          success,
          errorType: success ? 'none' : 'template_validation_error',
          targetStyle: 'IEEE',
          action: 'compile',
          errorMessage,
          timestamp: new Date(),
        }).save();
      } catch {}
    }
  }

  public static async formatSpringer(manuscript: any): Promise<{ latex: string }> {
    return this.executeAction('format', 'Springer', { manuscript, style: 'Springer' }, 'format');
  }

  public static async formatACM(manuscript: any): Promise<{ latex: string }> {
    return this.executeAction('format', 'ACM', { manuscript, style: 'ACM' }, 'format');
  }

  public static async formatElsevier(manuscript: any): Promise<{ latex: string }> {
    return this.executeAction('format', 'Elsevier', { manuscript, style: 'Elsevier' }, 'format');
  }

  public static async formatHarvard(manuscript: any): Promise<{ latex: string }> {
    return this.executeAction('format', 'Harvard', { manuscript, style: 'Harvard' }, 'format');
  }

  public static async formatAPA(manuscript: any): Promise<{ latex: string }> {
    return this.executeAction('format', 'APA', { manuscript, style: 'APA' }, 'format');
  }

  // Compilation endpoints
  public static async compileLatex(
    latex: string,
    engine: string = 'pdflatex',
    style: any = 'IEEE',
    bibtex: string = '',
    publicationType?: string
  ): Promise<{ filePath: string; pdfBase64?: string; errors: string[]; validationReport?: any }> {
    try {
      return await this.executeAction('compile', style, { latex, engine, bibtex, publication_type: publicationType }, 'compile');
    } catch (err: any) {
      console.warn('[FormaTeXService] Compilation failed:', err.message);
      return {
        filePath: '',
        errors: [err.message || 'TeX compiler failed'],
      };
    }
  }

  public static async generatePDF(latex: string, style: any = 'IEEE'): Promise<{ filePath: string; errors: string[] }> {
    return this.compileLatex(latex, 'pdflatex', style);
  }

  // Verification and compliance endpoints
  public static async validateFormatting(latex: string, style: any = 'IEEE'): Promise<{ result: any }> {
    return this.executeAction('validate', style, { latex }, 'validate');
  }

  public static async generateComplianceReport(latex: string, style: 'IEEE' | 'Springer' | 'ACM' | 'Elsevier' | 'Harvard' | 'APA'): Promise<{ result: any }> {
    return this.executeAction('compliance', style, { latex, style }, 'compliance');
  }
}
