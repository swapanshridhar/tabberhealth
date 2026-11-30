import { useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { api, errorMessage } from '@/api/client';
import { keys, useSettings } from '@/api/hooks';
import type { SectionKey } from '@/api/types';
import { Icon, SkeletonCard, Switch } from '@/components/ui';
import { useI18n } from '@/lib/i18n';
import { OPTIONAL_SECTIONS } from '@/lib/sections';
import { useToast } from '@/lib/toast';

/** Optional sections, switched on and off for the whole household. Off hides them; nothing is deleted. */
export function SectionsTab() {
  const { t } = useI18n();
  const settings = useSettings();
  const qc = useQueryClient();
  const toast = useToast();
  const [busy, setBusy] = useState<SectionKey | null>(null);
  const state = settings.data?.sections;
  const flip = async (key: SectionKey, on: boolean) => {
    setBusy(key);
    try {
      await api.put('/settings/sections', { [key]: on });
      await Promise.all([qc.invalidateQueries({ queryKey: keys.settings }), qc.invalidateQueries({ queryKey: keys.me })]);
      const label = OPTIONAL_SECTIONS.find((s) => s.key === key)?.label;
      const section = label ? t(label) : String(label);
      toast.show(on ? t('{section} is on for everyone', { section }) : t('{section} is off. Nothing in it was deleted.', { section }));
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(null);
    }
  };
  return (
    <div className="settings-section">
      <header>
        <h2>{t('Sections')}</h2>
        <p>{t('Parts of TabberHealth your household can use if it wants them. Each is off until you switch it on, and then it’s there for everyone.')}</p>
      </header>
      {!state ? (
        <SkeletonCard />
      ) : (
        <section className="card card-pad stack" aria-label={t('Optional sections')}>
          {OPTIONAL_SECTIONS.map((s) => (
            <div key={s.key} className="row section-switch" style={{ alignItems: 'flex-start' }}>
              <span className="section-switch-icon" aria-hidden="true">
                <Icon name={s.icon} />
              </span>
              <Switch checked={state[s.key]} disabled={busy === s.key} onChange={(on) => flip(s.key, on)} label={t(s.label)} hint={t(s.about)} />
            </div>
          ))}
          <p className="small muted">
            {t('Switching a section off hides it everywhere, for everyone, but deletes nothing: switch it on again and everything in it is back.')}
          </p>
        </section>
      )}
    </div>
  );
}
