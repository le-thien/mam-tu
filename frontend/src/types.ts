// Mầm Từ — Đặc tả kiểu dữ liệu TypeScript cho tất cả thực thể & hợp đồng API (Mục 5)

export type AccentLocale = 'en-GB' | 'en-US';
export type ScoreType = 'pronunciation' | 'transcript_match';

export interface LearnerProfile {
  user_id: string;
  email: string;
  timezone: string;
  preferred_accent: AccentLocale;
  google_connected_email: string | null;
}

export interface PronunciationAttempt {
  mode: 'word' | 'sentence';
  locale: AccentLocale;
  example_text: string;
  score: number;
  score_type: ScoreType;
  feedback: {
    words?: Array<{
      word: string;
      score: number | null;
      status: 'good' | 'fair' | 'poor' | 'omitted' | 'unscored';
    }>;
    transcript?: string;
    note?: string;
  };
  created_at: string;
}

export interface LessonWordItem {
  id: string;
  lesson_id: string;
  parent_id: string | null;
  term: string;
  normalized_term: string;
  pos: string;
  ipa_gb: string;
  ipa_us: string;
  meaning_vi: string;
  meaning_en: string;
  examples: string[];
  audio_gb_url: string;
  audio_us_url: string;
  source_name: string;
  license_note: string;
  completed_round: 0 | 1 | 2 | 3;
  wrong_count: number;
  next_review_date: string | null;
  next_review_display: string | null;
  pronunciation_history: PronunciationAttempt[];
  word_forms?: LessonWordItem[];
}

export interface LessonDetail {
  id: string;
  local_date: string;      // YYYY-MM-DD
  display_date: string;    // dd/mm/yyyy
  created_at: string;
  updated_at: string;
  words: LessonWordItem[];
  total_items: number;
  completed_items: number;
}

export interface ShadowingSentence {
  id: string;
  position: number;
  text_en: string;
  chunked_en: string;
  translation_vi: string;
  context_note: string;
  review_terms: string[];
  typing_status: 'untested' | 'matched' | 'mismatch';
  answer_revealed: boolean;
  spoken_done: boolean;
  latest_attempt: PronunciationAttempt | null;
  best_pronunciation_score: number | null;
  best_transcript_match_score: number | null;
}

export interface ShadowingSet {
  id: string;
  local_date: string;
  display_date: string;
  title_en: string;
  topic: string;
  source: 'gemini' | 'curated';
  total_sentences: number;
  spoken_completed_count: number;
  sentences: ShadowingSentence[];
}

export interface QueuedOfflineOperation {
  operation_id: string;
  user_id: string;
  kind: 'save_words' | 'study_attempt' | 'shadowing_typing';
  endpoint: string;
  payload: Record<string, unknown>;
  created_at: string;
}

