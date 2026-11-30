import { useSupportLines } from '@/api/hooks';
import type { SupportCountry, SupportKind } from '@/api/types';
import { Button, Icon } from '@/components/ui';
import { useI18n } from '@/lib/i18n';

/** The household's choice of country; every line until one is set, or if the setting can't be read. */
function CrisisLines() {
  const { data } = useSupportLines();
  const only = data?.country;
  const show = (c: SupportCountry) => !only || only === c;
  const { t } = useI18n();
  return (
    <li>
      {t('To talk to someone now:')}{' '}
      {show('US') && (
        <>
          {t('in the US, call or text')} <strong>988</strong>.{' '}
        </>
      )}
      {show('IN') && (
        <>
          {t('In India, call Tele-MANAS on')} <strong>14416</strong>.{' '}
        </>
      )}
      {show('UK') && (
        <>
          {t('In the UK and Ireland, call Samaritans on')} <strong>116 123</strong>.{' '}
        </>
      )}
      {t('Elsewhere')},{' '}
      <a href="https://findahelpline.com" target="_blank" rel="noreferrer noopener">
        findahelpline.com
      </a>{' '}
      {t('lists free, confidential lines.')}
    </li>
  );
}

function PoisonLines() {
  const { data } = useSupportLines();
  const only = data?.country;
  const show = (c: SupportCountry) => !only || only === c;
  return (
    <span>
      Swallowed too much of something? Poison help:{' '}
      {show('US') && (
        <>
          <strong>1-800-222-1222</strong> in the US.{' '}
        </>
      )}
      {show('IN') && (
        <>
          <strong>1800 116 117</strong> in India.{' '}
        </>
      )}
      {show('UK') && (
        <>
          <strong>NHS 111</strong> in the UK.{' '}
        </>
      )}
    </span>
  );
}

/**
 * Goes beside a question in Ask, and doesn't wait for the AI, which may be off,
 * unreachable or slow. Written to make sense even when nobody needed it.
 */
export function HelpNote({ kind, self, name }: { kind: SupportKind; self: boolean; name: string }) {
  if (kind === 'crisis') return <SupportNote self={self} name={name} inAsk />;
  return (
    <div className="banner banner-warn" role="alert">
      <Icon name="warn" />
      <div className="banner-body stack-sm">
        {kind === 'emergency' ? (
          <>
            <strong>If this is happening now, call your local emergency number. Don’t wait for an answer here.</strong>
            <PoisonLines />
          </>
        ) : (
          <>
            <strong>Labs treat a value like this as urgent. Contact your doctor today.</strong>
            <span>If {self ? 'you feel' : `${name} feels`} unwell, call your local emergency number.</span>
          </>
        )}
      </div>
    </div>
  );
}

/**
 * Shown instead of analysis when check-ins suggest someone is struggling:
 * kind, short and practical. It must never suggest TabberHealth is watching or
 * will alert anyone, and it never claims to have detected anything.
 *
 * Numbers checked on the official sites on 2026-11-04: 988lifeline.org and
 * samhsa.gov/mental-health/988 (call or text 988), telemanas.mohfw.gov.in and
 * pib.gov.in (Tele-MANAS 14416), samaritans.org (116 123, UK and Ireland). Poison
 * help on 2026-11-06: poisonhelp.hrsa.gov, aiims.edu's National Poisons Information
 * Centre, nhs.uk. Re-check them before each release.
 */
export function SupportNote({ self, name, onClose, inAsk }: { self: boolean; name: string; onClose?: () => void; inAsk?: boolean }) {
  const { t } = useI18n();
  return (
    <section className="card card-pad stack support-note" role="alert" aria-labelledby="support-title">
      <div className="row" style={{ gap: 10, alignItems: 'flex-start' }}>
        <Icon name="heart" size={22} />
        <div className="stack-sm">
          <h2 id="support-title" className="section-title">
            {self ? t('That sounds really hard.') : t('It sounds like {name} is having a really hard time.', { name })}
          </h2>
          <p>
            {self
              ? t('You don’t have to go through it alone, and talking to someone can help, today if you like.')
              : t('You don’t have to handle this alone, and neither does {name}.', { name })}
          </p>
        </div>
      </div>
      <ul className="support-list">
        <li>
          <strong>{self ? t('If you might act on thoughts of harming yourself, call your local emergency number now.') : t('If {name} might be in danger, call your local emergency number now.', { name })}</strong>
        </li>
        <CrisisLines />
        <li>{self ? t('Tell someone you trust how you’re feeling.') : t('Let {name} know you’ve noticed, and that you’re there.', { name })}</li>
        <li>{self ? t('Your doctor can help too, and it’s fine to tell them exactly this.') : t('{name}’s doctor can help too.', { name })}</li>
      </ul>
      <p className="xs muted">
        {inAsk
          ? 'TabberHealth doesn’t send alerts about what’s asked here, and it isn’t an emergency service.'
          : t('TabberHealth doesn’t watch check-ins or send alerts about them, and it isn’t an emergency service. It won’t look for patterns in these check-ins while things are this hard.')}
      </p>
      {onClose && (
        <div>
          <Button size="sm" onClick={onClose}>
            {t('Thank you')}
          </Button>
        </div>
      )}
    </section>
  );
}
