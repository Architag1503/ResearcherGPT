import fs from 'fs';
import path from 'path';
import {
  parseDocument,
  detectAIContent,
  detectSemanticPlagiarism,
  runPlagiarismDetection,
} from '../utils/plagiarismEngine';

const DATA_DIR = path.resolve(__dirname, '../../../ai-service/benchmarks/data');

async function main() {
  // 1. Evaluate TS baseline AI detector on ai_detection_benchmark.json
  const aiBench = JSON.parse(
    fs.readFileSync(path.join(DATA_DIR, 'ai_detection_benchmark.json'), 'utf-8')
  ) as Array<{
    doc_id: string;
    group_id: string;
    dataset: string;
    domain: string;
    label: number;
    generator: string;
    attack: string;
    text: string;
  }>;

  const t0 = Date.now();
  const aiPreds = aiBench.map((item) => {
    const parsed = parseDocument('', [{ heading: 'Body', title: 'Body', content: item.text }], []);
    const res = detectAIContent(parsed.sentences);
    return {
      doc_id: item.doc_id,
      group_id: item.group_id,
      dataset: item.dataset,
      label: item.label,
      generator: item.generator,
      attack: item.attack,
      ai_prob: res.aiProbability / 100.0,
      raw_perplexity: res.perplexity,
      raw_burstiness: res.burstiness,
      raw_vocab_richness: res.vocabularyRichness,
    };
  });
  const aiElapsedMs = Date.now() - t0;

  // 2. Evaluate TS baseline "semantic" TF-IDF detector on PAWS test pairs
  const pawsPairs = JSON.parse(
    fs.readFileSync(path.join(DATA_DIR, 'paws_paraphrase_test.json'), 'utf-8')
  ) as Array<{ id: number; sentence1: string; sentence2: string; label: number }>;

  const pawsPreds = pawsPairs.map((pair) => {
    const matches = detectSemanticPlagiarism([pair.sentence2], [
      { sentence: pair.sentence1, title: `PAWS_${pair.id}` },
    ]);
    const sim = matches.length > 0 ? matches[0].similarity / 100.0 : 0.0;
    return {
      id: pair.id,
      label: pair.label,
      predicted_paraphrase: matches.length > 0 ? 1 : 0,
      score: sim,
    };
  });

  // 3. Evaluate full TS baseline pipeline on plagiarism_benchmark.json (offline corpus)
  const plagBench = JSON.parse(
    fs.readFileSync(path.join(DATA_DIR, 'plagiarism_benchmark.json'), 'utf-8')
  ) as {
    corpus_sources: Array<{
      source_id: string;
      title: string;
      authors: string[];
      year: number;
      doi: string;
      text: string;
    }>;
    test_cases: Array<{
      case_id: string;
      category: string;
      expected_plagiarism: boolean;
      expected_exact_min_pct: number;
      expected_source_id: string | null;
      query_text: string;
      references: string[];
    }>;
  };

  const localPapers = plagBench.corpus_sources.map((s) => ({
    title: s.title,
    content: s.text,
    doi: s.doi,
    references: [],
  }));

  const plagPreds = [];
  const t1 = Date.now();
  for (const tc of plagBench.test_cases) {
    const res = await runPlagiarismDetection(
      `Case ${tc.case_id}`,
      [{ heading: 'Body', title: 'Body', content: tc.query_text }],
      tc.references,
      localPapers,
      { skipExternalLookup: true }
    );
    plagPreds.push({
      case_id: tc.case_id,
      category: tc.category,
      expected_plagiarism: tc.expected_plagiarism,
      overall_score: res.overallScore,
      exact_match_score: res.exactMatchScore,
      semantic_score: res.semanticScore,
      citation_score: res.citationScore,
      structure_score: res.structureScore,
      exact_matches: res.exactMatches.length,
      semantic_matches: res.semanticMatches.length,
      top_source_title: res.topSources[0]?.title || null,
    });
  }
  const plagElapsedMs = Date.now() - t1;

  const outPath = path.join(DATA_DIR, 'baseline_ts_predictions.json');
  fs.writeFileSync(
    outPath,
    JSON.stringify(
      {
        ai_elapsed_ms: aiElapsedMs,
        plag_elapsed_ms: plagElapsedMs,
        ai_predictions: aiPreds,
        paws_predictions: pawsPreds,
        plagiarism_predictions: plagPreds,
      },
      null,
      2
    ),
    'utf-8'
  );
  console.log(`Baseline TS evaluation complete in ${aiElapsedMs}ms (AI) / ${plagElapsedMs}ms (Plag) -> ${outPath}`);
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
