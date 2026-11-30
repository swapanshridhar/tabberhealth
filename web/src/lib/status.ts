// Status is never colour alone: every flag has a shape, a word and a tone.

import type { Band, Flag } from '@/api/types';

export type Tone = 'ok' | 'warn' | 'out' | 'info';

export interface StatusInfo {
  tone: Tone;
  sym: string;
  word: string;
  /** "● In range" */
  label: string;
}

/** `worded`: a result printed as a word ("Negative"), judged by what the test usually shows rather than by a range. */
export function statusInfo(flag: Flag | null | undefined, value?: number | null, band?: Pick<Band, 'low' | 'high'> | null, worded?: boolean): StatusInfo {
  switch (flag) {
    case 'ok':
      return worded ? mk('ok', '●', 'Normal') : mk('ok', '●', 'In range');
    case 'abnormal':
      return mk('out', '▲', 'Abnormal');
    case 'border':
      return mk('warn', '◆', 'Borderline');
    case 'high':
      return mk('out', '▲', 'High');
    case 'low':
      return mk('out', '▼', 'Low');
    case 'critical': {
      const low = value != null && band?.low != null && value < band.low;
      return mk('out', low ? '▼' : '▲', low ? 'Very low' : 'Very high');
    }
    default:
      return mk('info', '○', 'No range');
  }
}

function mk(tone: Tone, sym: string, word: string): StatusInfo {
  return { tone, sym, word, label: `${sym} ${word}` };
}

export const toneClass = (t: Tone) => (t === 'info' ? '' : `chip-${t}`);

export function isOut(flag: Flag | null | undefined) {
  return flag === 'high' || flag === 'low' || flag === 'critical' || flag === 'abnormal';
}

/** Plain-language trust marks for a value's review status. */
export function trustMark(status: string): { sym: string; word: string } {
  if (status === 'confirmed') return { sym: '●', word: 'Confirmed by a person' };
  if (status === 'auto') return { sym: '◐', word: 'Auto-checked' };
  if (status === 'rejected') return { sym: '✕', word: 'Rejected' };
  return { sym: '○', word: 'Waiting for review' };
}
