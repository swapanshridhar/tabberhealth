import { useState } from 'react';
import { Link, Navigate, useNavigate } from 'react-router-dom';
import { useMe } from '@/api/hooks';
import { Button, Icon, PageHeader } from '@/components/ui';
import { useDocumentTitle } from '@/lib/hooks';
import { useI18n } from '@/lib/i18n';
import { AddPersonDialog } from './settings/AddPersonDialog';
import './settings/settings.css';

/** For an account that can see no records yet, such as an admin who only runs the server. */
export default function NoPeople() {
  const { t } = useI18n();
  useDocumentTitle(t('Welcome'));
  const me = useMe();
  const nav = useNavigate();
  const [open, setOpen] = useState(false);
  const name = me.data?.name;
  if (me.data?.people.length) return <Navigate to="/" replace />; // say, a record they were just handed
  return (
    <div className="main-inner" style={{ maxWidth: 760 }}>
      <PageHeader title={name ? t('Welcome, {name}', { name }) : t('Welcome')} sub={t('No health records are shared with this account yet.')} />
      <section className="card card-pad stack">
        <span className="icon-tile" aria-hidden="true">
          <Icon name="shield" />
        </span>
        <h2>{t('Add the first person')}</h2>
        <p className="muted">
          {t(
            'A person is someone whose health you keep: yourself, a partner, a child or a parent. They never need to sign in. Once there is a record, you can upload reports, add medicines and prepare for visits.',
          )}
        </p>
        <div className="row-wrap">
          <Button variant="primary" icon="plus" onClick={() => setOpen(true)}>
            {t('Add a person')}
          </Button>
          <Link to="/settings" className="btn btn-ghost">
            {t('Settings')}
          </Link>
        </div>
      </section>
      {me.data?.is_admin && (
        <section className="banner banner-info">
          <Icon name="info" />
          <div className="banner-body stack-sm">
            <strong>{t('Being household admin is not the same as seeing health data.')}</strong>
            <span>
              {t(
                'As admin you manage accounts, AI and backups. You see someone’s record only when they, or their caregiver, give you access. This separation is in the app, not in encryption: whoever runs the server can read its database.',
              )}
            </span>
          </div>
        </section>
      )}
      <AddPersonDialog open={open} onClose={() => setOpen(false)} defaultRole="self" onAdded={(p) => nav(`/p/${p.id}/today`)} />
    </div>
  );
}
