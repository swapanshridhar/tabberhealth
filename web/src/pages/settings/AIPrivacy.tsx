import { useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { api, errorMessage } from '@/api/client';
import { keys } from '@/api/hooks';
import type { AIPrivacy, LLMPublic, SupportCountry } from '@/api/types';
import { Button, Chip, Icon, Segmented, Switch } from '@/components/ui';
import { useI18n } from '@/lib/i18n';
import { useToast } from '@/lib/toast';
import { AIConnection } from './AIConnection';

/**
 * What an AI outside the house may see. Every choice is explicit, and says
 * plainly what goes out and what stays.
 */
export function PrivacyCard({ privacy, main }: { privacy: AIPrivacy; main: LLMPublic | undefined }) {
  const { t } = useI18n();
  const qc = useQueryClient();
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const cloud = !!main?.enabled && main.local !== true;
  const save = async (v: Partial<AIPrivacy>, said: string) => {
    setBusy(true);
    try {
      await api.put('/settings/ai-privacy', v);
      qc.invalidateQueries({ queryKey: keys.settings });
      qc.invalidateQueries({ queryKey: ['chat-ai'] });
      toast.show(said);
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  const hide = (on: boolean) => {
    if (!on && !window.confirm(t('Send names, birth date, labs and doctors to cloud AIs with every question?'))) return;
    void save({ hide_identity: on }, on ? t('Who it’s about stays here') : t('Names and details will be sent'));
  };
  return (
    <section className="card card-pad stack">
      <div className="stack-sm">
        <h3>{t('Privacy with a cloud AI')}</h3>
        <p className="small muted">
          {cloud
            ? t('Your AI ({name}) is outside your network. Choose what it may see.', { name: main?.provider_name || t('its server') })
            : t(
                'Your AI runs on your network, so nothing leaves the house. These choices apply whenever a cloud AI is used, including the one for one-off questions below.',
              )}
        </p>
      </div>
      <Switch
        checked={privacy.hide_identity}
        disabled={busy}
        onChange={hide}
        label={t('Hide who it’s about')}
        hint={t(
          'Sent: the question and the values it needs. Kept here: names, birth date (age is sent as “in their 40s”), labs and doctors (sent as “Lab 1”, “Doctor 1”), contact details, record numbers, journal notes and document text.',
        )}
      />
      <div className="stack-sm">
        <span className="label">{t('Reading reports')}</span>
        <Segmented
          label={t('Reading reports')}
          value={privacy.reports}
          onChange={(v) => void save({ reports: v }, v === 'local' ? t('Reports are read here') : t('Report text goes out without identity'))}
          options={[
            { value: 'local', label: t('Read them here') },
            { value: 'redacted', label: t('Send the text, without identity') },
          ]}
        />
        <span className="hint">
          {privacy.reports === 'local'
            ? t('A cloud AI never sees a report. TabberHealth’s built-in rules read them, which handles common tests on clear reports.')
            : t('Page text goes out with the name, birth date, record numbers, contact details and doctor taken out. Photos and scans are never sent.')}
        </span>
      </div>
      <Switch
        checked={privacy.confirm}
        disabled={busy}
        onChange={(on) => void save({ confirm: on }, on ? t('TabberHealth will ask before each question') : t('Questions go out without asking'))}
        label={t('Ask before each question goes out')}
        hint={t('Shows exactly what will be sent, and waits for you to say Send. Questions to the one-off cloud AI always ask.')}
      />
      <p className="xs muted">
        {t(
          'Hiding who it’s about makes what a cloud provider keeps far harder to connect to your family. It isn’t anonymity: the provider still knows the account the AI key belongs to and sees the values, and handles what it receives under its own terms. Only an AI on your own network keeps everything at home.',
        )}
      </p>
    </section>
  );
}

/** A cloud AI kept for single questions, while the household's own AI does everything else. */
export function HelperCard({ helper }: { helper: LLMPublic | undefined }) {
  const { t } = useI18n();
  const qc = useQueryClient();
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const on = !!helper?.enabled;
  const remove = async () => {
    if (!window.confirm(t('Remove the cloud AI for one-off questions? Its key is forgotten.'))) return;
    await api.del('/settings/llm?slot=helper');
    qc.invalidateQueries({ queryKey: keys.settings });
    qc.invalidateQueries({ queryKey: ['chat-ai'] });
    toast.show(t('Removed'));
  };
  return (
    <section className="card card-pad stack">
      <div className="spread">
        <div className="stack-sm" style={{ gap: 2 }}>
          <h3>{t('Cloud AI for one-off questions')}</h3>
          <span className="small muted">{t('Optional')}</span>
        </div>
        {on && <Chip tone="outline">{`${helper?.provider_name} · ${helper?.model}`}</Chip>}
      </div>
      <p className="small muted">
        {t(
          'Keep your own AI for reports and everyday questions. When you want a second opinion from a stronger model, pick it for a single question in Ask. TabberHealth always shows what will be sent and waits for you, hides who it’s about (if that’s on, above), and the next question goes back to your own AI.',
        )}
      </p>
      {on && !open && (
        <div className="row-wrap">
          <Button size="sm" onClick={() => setOpen(true)}>
            {t('Change')}
          </Button>
          <Button size="sm" variant="danger" onClick={remove}>
            {t('Remove')}
          </Button>
        </div>
      )}
      {!on && !open && (
        <div>
          <Button size="sm" icon="plus" onClick={() => setOpen(true)}>
            {t('Add a cloud AI')}
          </Button>
        </div>
      )}
      {open && (
        <AIConnection
          slot="helper"
          current={on ? helper : null}
          onSaved={() => {
            setOpen(false);
            qc.invalidateQueries({ queryKey: ['chat-ai'] });
            toast.show(t('Saved. Choose it in Ask for a single question.'));
          }}
          extraActions={
            <Button variant="ghost" onClick={() => setOpen(false)}>
              {t('Cancel')}
            </Button>
          }
        />
      )}
      {!on && (
        <p className="xs muted row" style={{ gap: 6 }}>
          <Icon name="info" size={12} /> {t('Needs the cloud service’s own API key; it’s stored encrypted and never shown again.')}
        </p>
      )}
    </section>
  );
}

/**
 * Which country's help lines Ask and the support note give. Everyone's until
 * it's set: a browser's language says little about where someone is.
 */
export function SupportLinesCard({ country }: { country: SupportCountry | null }) {
  const { t } = useI18n();
  const qc = useQueryClient();
  const toast = useToast();
  const save = async (v: SupportCountry | 'all') => {
    try {
      await api.put('/settings/support-lines', { country: v === 'all' ? null : v });
      qc.invalidateQueries({ queryKey: keys.settings });
      qc.invalidateQueries({ queryKey: keys.supportLines });
      toast.show(t('Help lines saved'));
    } catch (e) {
      toast.error(errorMessage(e));
    }
  };
  return (
    <section className="card card-pad stack">
      <div className="stack-sm">
        <h3>{t('Help lines')}</h3>
        <p className="small muted">{t('Which crisis and poison lines to give when someone may need them. A link for other countries is always included.')}</p>
      </div>
      <Segmented
        label={t('Help lines')}
        value={country ?? 'all'}
        onChange={(v) => void save(v)}
        options={[
          { value: 'all', label: t('All') },
          { value: 'US', label: t('United States') },
          { value: 'IN', label: t('India') },
          { value: 'UK', label: t('UK and Ireland') },
        ]}
      />
    </section>
  );
}
