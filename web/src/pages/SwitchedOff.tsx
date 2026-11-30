import { Link } from 'react-router-dom';
import type { Me, SectionKey } from '@/api/types';
import { EmptyState } from '@/components/ui';
import { useDocumentTitle } from '@/lib/hooks';
import { useI18n } from '@/lib/i18n';
import { OPTIONAL_SECTIONS } from '@/lib/sections';

/** An old link to a section the household has switched off. */
export function SwitchedOff({ me, name }: { me: Me; name: SectionKey }) {
  const { t } = useI18n();
  const s = OPTIONAL_SECTIONS.find((x) => x.key === name)!;
  useDocumentTitle(t(s.label));
  return (
    <div className="main-inner">
      <EmptyState
        title={t('{section} is switched off', { section: t(s.label) })}
        icon={s.icon}
        action={
          me.is_admin ? (
            <Link to="/settings/sections" className="btn btn-primary">
              {t('Go to Sections')}
            </Link>
          ) : (
            <Link to="/" className="btn">
              {t('Go to Today')}
            </Link>
          )
        }
      >
        {me.is_admin
          ? t('You can switch it on again in Settings, under Sections. Nothing in it was deleted.')
          : t('A household admin can switch it on again in Settings. Nothing in it was deleted.')}
      </EmptyState>
    </div>
  );
}
