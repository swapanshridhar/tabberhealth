import type { ImagingStudy } from '@/api/types';
import { useI18n } from '@/lib/i18n';

/** The radiologist's words, as printed. Whitespace is kept: reports number their points by line. */
export function StudyText({ study }: { study: ImagingStudy }) {
  const { t } = useI18n();
  const parts: [string, string | null][] = [
    ['Impression', study.impression],
    ['Findings', study.findings],
    ['Follow-up', study.follow_up],
  ];
  return (
    <div className="stack study-text">
      {parts.map(([label, text]) =>
        text ? (
          <div key={label} className="stack" style={{ gap: 2 }}>
            <span className="eyebrow">{t(label)}</span>
            <p className="study-words">{text}</p>
          </div>
        ) : null,
      )}
    </div>
  );
}
